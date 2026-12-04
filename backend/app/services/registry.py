"""Connected models: Nebius AI Factory and other OpenAI-compatible endpoints, discovery and checks, reference baselines, encrypted keys."""
from __future__ import annotations

import asyncio
import json
import re

from sqlalchemy import select

from ..core.config import get_settings
from ..core.security import decrypt, encrypt
from ..engine import catalog as C
from ..engine import render as RR
from ..engine.scene import build_scene
from ..engine.scoring import parse
import ipaddress
import socket
from urllib.parse import urlparse

from ..models import Endpoint, ModelEntry, Secret, now
from ..providers import BASELINES, PRESETS, VISION_HINTS, NebiusClient, OpenAICompatClient, ProviderError, TEXT_PREFS, friendly_name, price_hint, with_retries

KEY_NAME = "nebius"


def get_key(db, workspace_id: str) -> str | None:
    s = db.execute(select(Secret).where(Secret.workspace_id == workspace_id, Secret.name == KEY_NAME)).scalar_one_or_none()
    if s:
        return decrypt(s.value_enc)
    return get_settings().nebius_api_key or None


def key_status(db, workspace_id: str) -> dict:
    s = db.execute(select(Secret).where(Secret.workspace_id == workspace_id, Secret.name == KEY_NAME)).scalar_one_or_none()
    if s:
        return {"connected": True, "hint": s.hint, "source": "workspace", "updated_at": s.updated_at.isoformat()}
    if get_settings().nebius_api_key:
        return {"connected": True, "hint": "…" + get_settings().nebius_api_key[-4:], "source": "server", "updated_at": None}
    return {"connected": False, "hint": None, "source": None, "updated_at": None}


def set_key(db, workspace_id: str, user_id: str, value: str) -> None:
    s = db.execute(select(Secret).where(Secret.workspace_id == workspace_id, Secret.name == KEY_NAME)).scalar_one_or_none()
    hint = "…" + value[-4:]
    if s:
        s.value_enc = encrypt(value)
        s.hint = hint
        s.updated_by = user_id
        s.updated_at = now()
    else:
        db.add(Secret(workspace_id=workspace_id, name=KEY_NAME, value_enc=encrypt(value), hint=hint, updated_by=user_id))


def remove_key(db, workspace_id: str) -> None:
    s = db.execute(select(Secret).where(Secret.workspace_id == workspace_id, Secret.name == KEY_NAME)).scalar_one_or_none()
    if s:
        db.delete(s)


# --------------------------------------------------------------------------------------
# Other endpoints
# --------------------------------------------------------------------------------------
def is_remote(provider: str) -> bool:
    """A model reached over the network (Nebius or another endpoint), as opposed to a reference model or a person."""
    return provider == "nebius" or provider.startswith("ep:")


def check_url(url: str) -> str:
    """Only http(s), never link-local or metadata addresses; private networks only when the server allows it."""
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Enter a full web address starting with https:// (or http:// for your own server).")
    if u.username or u.password:
        raise ValueError("Put the key in the key field, not in the address.")
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))}
    except socket.gaierror:
        raise ValueError("That address could not be found. Check it and try again.")
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise ValueError("That address cannot be used.")
        if (ip.is_private or ip.is_loopback) and not get_settings().allow_private_endpoints:
            raise ValueError("Addresses on a private network are turned off on this server.")
    base = url.strip()
    return base if base.endswith("/") else base + "/"


def endpoint_client(ep: Endpoint, timeout: float | None = None) -> OpenAICompatClient:
    return OpenAICompatClient(decrypt(ep.key_enc) if ep.key_enc else "", ep.base_url, timeout=timeout, auth=ep.auth, quirks=dict(ep.quirks or {}))


def client_for(db, workspace_id: str, provider: str, timeout: float | None = None) -> OpenAICompatClient | None:
    if provider == "nebius":
        key = get_key(db, workspace_id)
        return NebiusClient(key, timeout=timeout) if key else None
    if provider.startswith("ep:"):
        ep = db.get(Endpoint, provider[3:])
        return endpoint_client(ep, timeout) if ep and ep.workspace_id == workspace_id else None
    return None


def source_names(db, workspace_id: str) -> dict:
    names = {"nebius": "Nebius AI Factory", "baseline": "Reference", "human": "Inspector"}
    for ep in db.execute(select(Endpoint).where(Endpoint.workspace_id == workspace_id)).scalars():
        names[f"ep:{ep.id}"] = ep.name
    return names


def classify(it) -> tuple[str | None, str]:
    """(model id, vision|text|skip) for one entry of a /models listing."""
    mid = it.get("id") if isinstance(it, dict) else str(it)
    if not mid:
        return None, "skip"
    a = (it.get("architecture") or {}) if isinstance(it, dict) else {}
    modality = str(a.get("modality") or "").lower()
    inputs = [str(x).lower() for x in (a.get("input_modalities") or [])]
    if "embedding" in modality.split("->")[-1] or re.search(r"embed|whisper|tts|dall-e|moderation|rerank|audio|image-gen|flux|sdxl|stable-diffusion", mid, re.I):
        return mid, "skip"
    if VISION_HINTS.search(mid) or "image" in modality.split("->")[0] or "image" in inputs or re.search(r"gpt-4o|gpt-4\.1|gpt-5|claude|gemini|o3|o4", mid, re.I):
        return mid, "vision"
    return mid, "text"


async def endpoint_models(ep: Endpoint) -> list[dict]:
    items = await endpoint_client(ep).list_models()
    out = []
    for it in items:
        mid, kind = classify(it)
        if mid and kind != "skip":
            out.append({"model_id": mid, "kind": kind})
    return sorted(out, key=lambda x: (x["kind"] != "vision", x["model_id"].lower()))[:500]


def ensure_baselines(db, workspace_id: str) -> None:
    have = {m.model_id for m in db.execute(select(ModelEntry).where(ModelEntry.workspace_id == workspace_id, ModelEntry.provider == "baseline")).scalars()}
    for key, spec in BASELINES.items():
        if key in have:
            continue
        db.add(ModelEntry(workspace_id=workspace_id, provider="baseline", model_id=key, display_name=spec["name"],
                          kind="text" if key == "text_only" else "vision", status="ready" if key != "text_only" else "unchecked",
                          status_detail=spec["description"], enabled=True))


async def _discover(key: str) -> list[dict]:
    return await NebiusClient(key).list_models()


def discover(db, workspace_id: str) -> dict:
    key = get_key(db, workspace_id)
    if not key:
        return {"ok": False, "message": "Connect your Nebius AI Factory key first."}
    try:
        items = asyncio.run(_discover(key))
    except ProviderError as e:
        return {"ok": False, "message": str(e)}
    except Exception:
        return {"ok": False, "message": "Could not reach Nebius AI Factory. Check the network and try again."}
    existing = {m.model_id: m for m in db.execute(select(ModelEntry).where(ModelEntry.workspace_id == workspace_id, ModelEntry.provider == "nebius")).scalars()}
    added = 0
    vision = 0
    for it in items:
        mid = it.get("id") if isinstance(it, dict) else str(it)
        if not mid:
            continue
        is_vision = bool(VISION_HINTS.search(mid))
        a = (it.get("architecture") or {}) if isinstance(it, dict) else {}
        modality = str(a.get("modality") or "").lower()
        inputs = [str(x).lower() for x in (a.get("input_modalities") or [])]
        if "embedding" in modality.split("->")[-1] or "embedding" in mid.lower():
            continue
        if "image" in modality.split("->")[0] or "image" in inputs:
            is_vision = True
        kind = "vision" if is_vision else "text"
        if kind == "text" and not any(mid == p for p in TEXT_PREFS) and "instruct" not in mid.lower():
            continue
        vision += kind == "vision"
        if mid in existing:
            existing[mid].kind = kind
            continue
        pin, pout = price_hint(mid)
        pricing = it.get("pricing") if isinstance(it, dict) else None
        if isinstance(pricing, dict):
            try:
                pin = float(pricing.get("prompt", pin)) * (1e6 if float(pricing.get("prompt", 1)) < 0.01 else 1)
                pout = float(pricing.get("completion", pout)) * (1e6 if float(pricing.get("completion", 1)) < 0.01 else 1)
            except (TypeError, ValueError):
                pass
        db.add(ModelEntry(workspace_id=workspace_id, provider="nebius", model_id=mid, display_name=friendly_name(mid), kind=kind,
                          enabled=kind == "vision", status="unchecked", price_in=pin, price_out=pout))
        added += 1
    return {"ok": True, "message": f"Found {vision} vision models. {added} new models added.", "added": added, "vision": vision}


def _check_scene():
    rb = C.template_copy("warehouse")
    for seed in range(11, 40):
        s = build_scene(seed, "warehouse", "easy", rb)
        if 2 <= len(s["workers"]) <= 4:
            return s
    return build_scene(11, "warehouse", "easy", rb)


async def _check(client: OpenAICompatClient, model: str, kind: str) -> tuple[bool, str, int]:
    if kind == "text":
        res = await with_retries(lambda: client.chat(model, "Reply with JSON only.", 'Return {"answer": 4} for 2+2.', max_tokens=60, thinking=False), attempts=2)
        if res.error:
            return False, res.error, 0
        ok = parse(res.raw)["answer"] in (4, "4")
        return ok, "Answers correctly." if ok else "Replied, but not in the expected form.", res.latency_ms
    scene = _check_scene()
    data, mime, _info, _ = RR.render(scene, "camera", "clear")
    n = len(scene["workers"])
    ask = lambda quick: client.chat(model, "You look at images and reply with JSON only.",
                                    'How many people are visible in this overhead image? Return {"answer": <whole number>}.',
                                    image=data, mime=mime, max_tokens=80 if quick else 6000, thinking=not quick)
    res = await with_retries(lambda: ask(True), attempts=2)
    if res.error and "thinking" in res.error:
        res = await with_retries(lambda: ask(False), attempts=2)  # some models always think first
    if res.error:
        return False, res.error, 0
    p = parse(res.raw)
    if p["status"] in ("ok", "recovered"):
        return True, f"Reads images and replies in the right form ({p['answer']} people seen, {n} present).", res.latency_ms
    return False, "Replied, but not in a form we can read.", res.latency_ms


def check(db, entry: ModelEntry) -> dict:
    if entry.provider == "baseline":
        if entry.model_id == "text_only":
            text = pick_text_model(db, entry.workspace_id)
            if not text:
                entry.status = "failed"
                entry.status_detail = "Needs a connected language model on Nebius AI Factory."
            else:
                entry.status = "ready"
                entry.status_detail = f"Uses {friendly_name(text)} without the image."
        entry.last_checked = now()
        return {"ok": entry.status == "ready", "message": entry.status_detail}
    client = client_for(db, entry.workspace_id, entry.provider, timeout=60)
    if client is None:
        return {"ok": False, "message": "Connect Nebius AI Factory first." if entry.provider == "nebius" else "This model's connection was removed."}
    try:
        ok, msg, latency = asyncio.run(_check(client, entry.model_id, entry.kind))
    except ProviderError as e:
        ok, msg, latency = False, str(e), 0
    except Exception:
        ok, msg, latency = False, "Could not reach the model.", 0
    if entry.provider.startswith("ep:") and client.quirks:
        ep = db.get(Endpoint, entry.provider[3:])
        ep.quirks = {**(ep.quirks or {}), **client.quirks}  # remember what this service needs
    entry.status = "ready" if ok else "failed"
    entry.status_detail = msg + ((f" Replied in {latency / 1000:.1f} s." if latency >= 100 else " Replied in under a second.") if ok else "")
    entry.last_checked = now()
    return {"ok": ok, "message": entry.status_detail}


def pick_text_model(db, workspace_id: str) -> str | None:
    texts = [m.model_id for m in db.execute(select(ModelEntry).where(ModelEntry.workspace_id == workspace_id, ModelEntry.provider == "nebius", ModelEntry.kind == "text")).scalars()]
    for p in TEXT_PREFS:
        if p in texts:
            return p
    return texts[0] if texts else None
