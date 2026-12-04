"""Other model services: any OpenAI-compatible endpoint (OpenAI, Anthropic, Gemini, Together, Groq, self-hosted and more)."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core.security import encrypt
from ..models import Endpoint, ModelEntry, Response
from ..providers import PRESETS, ProviderError, friendly_name, price_hint
from ..services import audit
from ..services import registry as R
from .deps import ApiError, Ctx, ctx, need

router = APIRouter(prefix="/api", tags=["endpoints"])
AUTH = ("bearer", "api-key", "none")


def _out(c: Ctx, ep: Endpoint) -> dict:
    n = c.db.execute(select(func.count()).select_from(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id, ModelEntry.provider == f"ep:{ep.id}")).scalar()
    return {"id": ep.id, "provider": f"ep:{ep.id}", "name": ep.name, "preset": ep.preset, "base_url": ep.base_url, "auth": ep.auth,
            "hint": ep.hint, "status": ep.status, "detail": ep.status_detail, "models": n, "created_at": ep.created_at}


def _ep(c: Ctx, eid: str) -> Endpoint:
    ep = c.db.get(Endpoint, eid)
    if ep is None or ep.workspace_id != c.workspace.id:
        raise ApiError(404, "Connection not found.", "not_found")
    return ep


def _probe(ep: Endpoint) -> tuple[str, str, list[dict]]:
    """Try to list the service's models. Some services have no listing; that is fine, models can be added by name."""
    try:
        items = asyncio.run(R.endpoint_models(ep))
        v = sum(1 for m in items if m["kind"] == "vision")
        return "ready", f"Connected. {len(items)} models available, {v} of them can likely read images.", items
    except ProviderError as e:
        if e.status in (404, 405):
            return "ready", "Connected. This service does not list its models, so add them by name.", []
        return "failed", str(e), []
    except Exception:  # noqa: BLE001
        return "failed", "Could not reach this address. Check it and that the service is running.", []


@router.get("/endpoints")
def list_endpoints(c: Ctx = Depends(ctx)):
    rows = c.db.execute(select(Endpoint).where(Endpoint.workspace_id == c.workspace.id).order_by(Endpoint.created_at)).scalars().all()
    return {"presets": [{"id": k, **v} for k, v in PRESETS.items()], "endpoints": [_out(c, e) for e in rows]}


class EndpointIn(BaseModel):
    preset: str = "custom"
    name: str = Field(default="", max_length=80)
    base_url: str = Field(min_length=8, max_length=300)
    auth: str = "bearer"
    key: str = Field(default="", max_length=2000)


class EndpointPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: str | None = Field(default=None, min_length=8, max_length=300)
    auth: str | None = None
    key: str | None = Field(default=None, max_length=2000)


def _apply(ep: Endpoint, base_url: str | None, auth: str | None, key: str | None) -> None:
    if base_url is not None:
        try:
            ep.base_url = R.check_url(base_url)
        except ValueError as e:
            raise ApiError(400, str(e), "bad_url", "base_url")
        ep.quirks = {}
    if auth is not None:
        if auth not in AUTH:
            raise ApiError(400, "Choose how the key is sent.", "bad_auth", "auth")
        ep.auth = auth
    if key:
        ep.key_enc = encrypt(key.strip())
        ep.hint = "…" + key.strip()[-4:]
    if ep.auth != "none" and not ep.key_enc:
        raise ApiError(400, "Enter the key for this service, or choose No key.", "key_required", "key")


@router.post("/endpoints")
def add_endpoint(body: EndpointIn, c: Ctx = Depends(need("models"))):
    if body.preset not in PRESETS:
        raise ApiError(400, "Choose a service.", "bad_preset", "preset")
    if c.db.execute(select(func.count()).select_from(Endpoint).where(Endpoint.workspace_id == c.workspace.id)).scalar() >= 20:
        raise ApiError(400, "A workspace can have up to 20 connections.", "too_many")
    url = body.base_url.strip().rstrip("/") + "/"
    if c.db.execute(select(Endpoint).where(Endpoint.workspace_id == c.workspace.id, Endpoint.base_url == url)).scalars().first():
        raise ApiError(409, "This address is already connected. Edit that connection to change its key.", "exists", "base_url")
    ep = Endpoint(workspace_id=c.workspace.id, preset=body.preset, name=(body.name.strip() or PRESETS[body.preset]["name"])[:80], base_url="", created_by=c.user.id)
    _apply(ep, body.base_url, body.auth, body.key)
    ep.status, ep.status_detail, items = _probe(ep)
    if ep.status == "failed":
        raise ApiError(400, ep.status_detail, "connection_failed", "base_url")
    c.db.add(ep)
    c.db.flush()
    audit.record(c.db, c.workspace.id, c.user.id, "endpoint.added", f"Connected {ep.name}", "endpoint", ep.id, c.ip)
    c.db.commit()
    return {**_out(c, ep), "available": items, "message": ep.status_detail}


@router.patch("/endpoints/{eid}")
def update_endpoint(eid: str, body: EndpointPatch, c: Ctx = Depends(need("models"))):
    ep = _ep(c, eid)
    if body.name is not None:
        ep.name = body.name.strip()
    _apply(ep, body.base_url, body.auth, body.key)
    if body.base_url is not None or body.key or body.auth is not None:
        ep.status, ep.status_detail, _ = _probe(ep)
    audit.record(c.db, c.workspace.id, c.user.id, "endpoint.updated", f"Updated the connection {ep.name}", "endpoint", ep.id, c.ip)
    c.db.commit()
    return {**_out(c, ep), "message": ep.status_detail}


@router.delete("/endpoints/{eid}")
def remove_endpoint(eid: str, c: Ctx = Depends(need("models"))):
    ep = _ep(c, eid)
    for m in c.db.execute(select(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id, ModelEntry.provider == f"ep:{ep.id}")).scalars().all():
        if c.db.execute(select(func.count()).select_from(Response).where(Response.model_entry_id == m.id)).scalar():
            m.enabled = False  # keep models that have results, so past evaluations still show their names
            m.status, m.status_detail = "failed", "Its connection was removed."
        else:
            c.db.delete(m)
    audit.record(c.db, c.workspace.id, c.user.id, "endpoint.removed", f"Removed the connection {ep.name}", "endpoint", ep.id, c.ip)
    c.db.delete(ep)
    c.db.commit()
    return {"ok": True}


@router.get("/endpoints/{eid}/available")
def available(eid: str, c: Ctx = Depends(need("models"))):
    ep = _ep(c, eid)
    status, detail, items = _probe(ep)
    have = {m.model_id for m in c.db.execute(select(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id, ModelEntry.provider == f"ep:{ep.id}")).scalars()}
    return {"message": detail, "ok": status == "ready", "models": [{**m, "added": m["model_id"] in have} for m in items]}


class PickIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=160)
    kind: str = "vision"
    name: str | None = Field(default=None, max_length=160)


class AddModelsIn(BaseModel):
    models: list[PickIn] = Field(min_length=1, max_length=50)
    price_in: float | None = Field(default=None, ge=0, le=1000)
    price_out: float | None = Field(default=None, ge=0, le=1000)


@router.post("/endpoints/{eid}/models")
def add_models(eid: str, body: AddModelsIn, c: Ctx = Depends(need("models"))):
    ep = _ep(c, eid)
    prov = f"ep:{ep.id}"
    have = {m.model_id for m in c.db.execute(select(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id, ModelEntry.provider == prov)).scalars()}
    added = 0
    for p in body.models:
        mid = p.model_id.strip()
        if mid in have or p.kind not in ("vision", "text"):
            continue
        pin, pout = price_hint(mid)
        c.db.add(ModelEntry(workspace_id=c.workspace.id, provider=prov, model_id=mid, display_name=(p.name or friendly_name(mid)).strip()[:160], kind=p.kind,
                            enabled=True, status="unchecked", price_in=body.price_in if body.price_in is not None else pin,
                            price_out=body.price_out if body.price_out is not None else pout))
        have.add(mid)
        added += 1
    audit.record(c.db, c.workspace.id, c.user.id, "models.added", f"Added {added} model{'s' if added != 1 else ''} from {ep.name}", "endpoint", ep.id, c.ip)
    c.db.commit()
    return {"added": added, "message": f"{added} model{'s' if added != 1 else ''} added. Check each one to make sure it works." if added else "Those models are already in your list."}
