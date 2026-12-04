"""Evaluation runner: bounded concurrency, retries, idempotent responses, spending guard, pause and cancel."""
from __future__ import annotations

import asyncio
import hashlib

import httpx
from sqlalchemy import select

from ..core import storage
from ..core.config import get_settings
from ..core.db import session_scope
from ..engine import prompts
from ..engine.scoring import parse, score
from ..models import Evaluation, ModelEntry, Response, Suite, Task, Workspace, now
from ..providers import CallResult, NebiusClient, baseline_answer, with_retries
from . import jobs
from .registry import client_for, get_key, is_remote, pick_text_model

BATCH = 12


def idem_key(eval_id: str, model_id: str, task_id: str, prompt_version: str, temperature: float) -> str:
    return hashlib.sha256(f"{eval_id}|{model_id}|{task_id}|{prompt_version}|{temperature}".encode()).hexdigest()


THINK_TOKENS = 12000  # room for reasoning models to think and still answer
QUICK_TOKENS = 600
THINK_OUT_EST = 3200  # typical output when thinking, measured on Nebius AI Factory reasoning models


def estimate_cost(entries: list[ModelEntry], n_tasks: int, thinking: bool = True) -> float:
    # ~1,450 input tokens per image task (image tiles plus prompt); output depends on thinking
    out = THINK_OUT_EST if thinking else 90
    total = 0.0
    for m in entries:
        if is_remote(m.provider):
            total += n_tasks * (1450 * m.price_in + out * m.price_out) / 1e6
        elif m.provider == "baseline" and m.model_id == "text_only":
            total += n_tasks * (400 * 0.13 + 90 * 0.40) / 1e6
    return round(total, 4)


def _task_payload(t: Task) -> dict:
    return {"id": t.id, "category": t.category, "question": t.question, "answer_type": t.answer_type, "answer": t.answer, "meta": t.meta,
            "rules": t.rules, "view": t.view, "condition": t.condition, "tags": t.tags, "image_sha": t.image_sha}


@jobs.handler("evaluate")
def run_evaluation(job_id: str, eval_id: str, payload: dict) -> None:
    with session_scope() as db:
        ev = db.get(Evaluation, eval_id)
        if ev is None or ev.status in ("completed", "cancelled"):
            return
        ev.status = "running"
        ev.started_at = ev.started_at or now()
        ev.message = ""
        suite = db.get(Suite, ev.suite_id)
        rb = suite.rulebook_snapshot
        ws_id = ev.workspace_id
        key = get_key(db, ws_id)
        text_model = pick_text_model(db, ws_id)
        entries = [db.get(ModelEntry, mid) for mid in ev.model_ids]
        entries = [m for m in entries if m is not None]
        tasks = [_task_payload(t) for t in db.execute(select(Task).where(Task.suite_id == suite.id, Task.status == "valid").order_by(Task.idx)).scalars()]
        temperature = float(ev.settings.get("temperature", 0.0))
        thinking = bool(ev.settings.get("thinking", True))
        pv = ev.prompt_version
        done_keys = set(db.execute(select(Response.idempotency_key).where(Response.evaluation_id == eval_id)).scalars())
        ev.total = len(tasks) * len(entries)
        ev.done = len(done_keys)
        models = [{"id": m.id, "provider": m.provider, "model_id": m.model_id, "kind": m.kind, "pin": m.price_in, "pout": m.price_out} for m in entries]
        clients = {p: client_for(db, ws_id, p) for p in {m["provider"] for m in models if is_remote(m["provider"])}}
        concurrency = max(1, min(16, int(ev.settings.get("concurrency", get_settings().worker_concurrency))))
    # task by task across all models, so every model progresses together and a paused run stays comparable
    pending = [(m, t) for t in tasks for m in models if idem_key(eval_id, m["id"], t["id"], pv, temperature) not in done_keys]

    async def call(client: httpx.AsyncClient, nb: NebiusClient | None, m: dict, t: dict) -> CallResult:
        if m["provider"] == "baseline" and m["model_id"] != "text_only":
            return CallResult(raw=baseline_answer(m["model_id"], t, 0), latency_ms=0)
        if is_remote(m["provider"]):
            nb = clients.get(m["provider"])
            if nb is None:
                return CallResult(error="This model's connection is not set up.")
        elif nb is None:
            return CallResult(error="Nebius AI Factory is not connected.")
        if m["provider"] == "baseline":
            if not text_model:
                return CallResult(error="No language model is available for the text-only check.")
            pr = prompts.build_blind(t, rb)
            return await with_retries(lambda: nb.chat(text_model, pr["system"], pr["user"], max_tokens=300, temperature=temperature, client=client,
                                                      thinking=False))
        pr = prompts.build(t, rb)
        img = storage.get(t["image_sha"])
        mime = "image/png" if img and img[:4] == b"\x89PNG" else "image/jpeg"
        return await with_retries(lambda: nb.chat(m["model_id"], pr["system"], pr["user"], image=img, mime=mime,
                                                  max_tokens=THINK_TOKENS if thinking else QUICK_TOKENS, temperature=temperature,
                                                  client=client, thinking=thinking))

    async def run_all():
        nb = NebiusClient(key) if key else None
        sem = asyncio.Semaphore(concurrency)
        async with httpx.AsyncClient(timeout=get_settings().request_timeout_s, limits=httpx.Limits(max_connections=concurrency * 2)) as client:
            for i in range(0, len(pending), BATCH):
                state = _state(eval_id)
                if state in ("paused", "cancelled") or jobs.is_cancelled(job_id):
                    return state
                if not _budget_ok(ws_id):
                    _set(eval_id, status="paused", message="Spending limit reached. Raise the limit in Settings to continue.")
                    return "paused"
                chunk = pending[i:i + BATCH]

                async def one(m, t):
                    async with sem:
                        return m, t, await call(client, nb, m, t)

                results = await asyncio.gather(*(one(m, t) for m, t in chunk))
                _persist(eval_id, ws_id, results, pv, temperature)
                jobs.heartbeat(job_id)
        return "completed"

    outcome = asyncio.run(run_all())
    auto_report = False
    if outcome == "completed":
        from .analytics import compute

        # results and the finished state are written together, so a finished run never shows without its results
        with session_scope() as db:
            ev = db.get(Evaluation, eval_id)
            if ev.status == "running":
                ev.summary = compute(db, ev)
                ev.status = "completed"
                ev.finished_at = now()
                ev.message = ""
                auto_report = bool((ev.settings or {}).get("auto_report"))
        if auto_report:
            from ..seed import make_report

            make_report(eval_id)


@jobs.handler("evaluate:failed")
def on_eval_failed(job_id: str, eval_id: str, payload: dict, error: str) -> None:
    _set(eval_id, status="failed", message="The run stopped unexpectedly. You can resume it; finished answers are kept.")


def _state(eval_id: str) -> str:
    with session_scope() as db:
        ev = db.get(Evaluation, eval_id)
        return ev.status if ev else "cancelled"


def _set(eval_id: str, **kw) -> None:
    with session_scope() as db:
        ev = db.get(Evaluation, eval_id)
        if ev is None:  # deleted while running
            return
        for k, v in kw.items():
            setattr(ev, k, v)


def _budget_ok(ws_id: str) -> bool:
    with session_scope() as db:
        ws = db.get(Workspace, ws_id)
        return ws.spent_usd < ws.spend_limit_usd


def _persist(eval_id: str, ws_id: str, results, pv: str, temperature: float) -> None:
    with session_scope() as db:
        ev = db.get(Evaluation, eval_id)
        ws = db.get(Workspace, ws_id)
        if ev is None:  # deleted while a batch was in flight: count what it cost, keep nothing else
            ws.spent_usd = round(ws.spent_usd + sum((r.tokens_in * m["pin"] + r.tokens_out * m["pout"]) / 1e6 for m, _t, r in results if is_remote(m["provider"])), 6)
            return
        added_cost = 0.0
        for m, t, res in results:
            k = idem_key(eval_id, m["id"], t["id"], pv, temperature)
            if db.execute(select(Response.id).where(Response.idempotency_key == k)).scalar_one_or_none():
                continue
            if res.error:
                parsed = {"status": "empty", "answer": None, "ids": [], "reason": ""}
                sc = {"correct": False, "score": 0.0, "failure": "no_response", "prediction": None, "hazards": []}
            else:
                parsed = parse(res.raw)
                sc = score(t, parsed, {x["id"] for x in t["tags"]})
            cost = (res.tokens_in * m["pin"] + res.tokens_out * m["pout"]) / 1e6 if is_remote(m["provider"]) else (
                (res.tokens_in * 0.13 + res.tokens_out * 0.40) / 1e6 if m["model_id"] == "text_only" else 0.0)
            added_cost += cost
            db.add(Response(evaluation_id=eval_id, model_entry_id=m["id"], task_id=t["id"], idempotency_key=k, raw=(res.raw or "")[:4000],
                            parsed=parsed, prediction=sc.get("prediction"), correct=bool(sc["correct"]), score=float(sc["score"]),
                            failure=sc.get("failure"), detail={k2: v for k2, v in sc.items() if k2 in ("hazards", "false_pairs", "error")},
                            latency_ms=res.latency_ms, tokens_in=res.tokens_in, tokens_out=res.tokens_out, cost_usd=round(cost, 6),
                            attempts=res.attempts, error=res.error[:255]))
            ev.done += 1
        ev.cost_usd = round(ev.cost_usd + added_cost, 6)
        ws.spent_usd = round(ws.spent_usd + added_cost, 6)


# --------------------------------------------------------------------------------------
# Human inspector mode
# --------------------------------------------------------------------------------------
def record_human(db, ev: Evaluation, entry: ModelEntry, task: Task, answer: dict, latency_ms: int) -> Response:
    import json

    k = idem_key(ev.id, entry.id, task.id, ev.prompt_version, 0.0)
    existing = db.execute(select(Response).where(Response.idempotency_key == k)).scalar_one_or_none()
    if existing:
        return existing
    raw = json.dumps(answer)
    parsed = parse(raw)
    sc = score(_task_payload(task), parsed, {x["id"] for x in task.tags})
    r = Response(evaluation_id=ev.id, model_entry_id=entry.id, task_id=task.id, idempotency_key=k, raw=raw, parsed=parsed,
                 prediction=sc.get("prediction"), correct=bool(sc["correct"]), score=float(sc["score"]), failure=sc.get("failure"),
                 detail={k2: v for k2, v in sc.items() if k2 in ("hazards", "false_pairs", "error")}, latency_ms=latency_ms)
    db.add(r)
    ev.done += 1
    return r
