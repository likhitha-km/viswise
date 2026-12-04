"""Models, evaluations, inspector mode and failure exploration."""
from __future__ import annotations

import csv
import io
import json
import random

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel, Field
from sqlalchemy import Integer as S_INT
from sqlalchemy import cast, func, select

from ..engine import catalog as C
from ..engine import stats as S
from ..models import Evaluation, Job, ModelEntry, Response, Suite, Task, now
from ..services import suites as SS
from ..services import audit, jobs, registry
from ..services.analytics import compute
from ..services.evaluations import estimate_cost, record_human
from .deps import ApiError, Ctx, ctx, need

router = APIRouter(prefix="/api", tags=["runs"])


# --------------------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------------------
def _model_out(m: ModelEntry, sources: dict | None = None) -> dict:
    return {"id": m.id, "provider": m.provider, "source": (sources or {}).get(m.provider, "Nebius AI Factory" if m.provider == "nebius" else m.provider), "remote": registry.is_remote(m.provider), "model_id": m.model_id, "name": m.display_name, "kind": m.kind, "enabled": m.enabled,
            "status": m.status, "detail": m.status_detail, "last_checked": m.last_checked, "price_in": m.price_in, "price_out": m.price_out}


def _model(c: Ctx, mid: str) -> ModelEntry:
    m = c.db.get(ModelEntry, mid)
    if m is None or m.workspace_id != c.workspace.id or m.provider == "human":
        raise ApiError(404, "Model not found.", "not_found")
    return m


@router.get("/models")
def list_models(c: Ctx = Depends(ctx)):
    registry.ensure_baselines(c.db, c.workspace.id)
    c.db.commit()
    rows = c.db.execute(select(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id, ModelEntry.provider != "human")
                        .order_by(ModelEntry.provider.desc(), ModelEntry.kind.desc(), ModelEntry.display_name)).scalars().all()
    src = registry.source_names(c.db, c.workspace.id)
    return {"connection": registry.key_status(c.db, c.workspace.id), "models": [_model_out(m, src) for m in rows]}


@router.post("/models/discover")
def discover(c: Ctx = Depends(need("models"))):
    res = registry.discover(c.db, c.workspace.id)
    if not res["ok"]:
        raise ApiError(400, res["message"], "discover_failed")
    audit.record(c.db, c.workspace.id, c.user.id, "models.discovered", res["message"], ip=c.ip)
    c.db.commit()
    return {**list_models(c), "message": res["message"]}


class ModelIn(BaseModel):
    model_id: str = Field(min_length=2, max_length=160)
    name: str | None = Field(default=None, max_length=160)
    kind: str = "vision"


@router.post("/models")
def add_model(body: ModelIn, c: Ctx = Depends(need("models"))):
    from ..providers import friendly_name, price_hint

    if body.kind not in ("vision", "text"):
        raise ApiError(400, "Choose vision or text.", "bad_kind")
    if c.db.execute(select(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id, ModelEntry.provider == "nebius", ModelEntry.model_id == body.model_id.strip())).scalar_one_or_none():
        raise ApiError(409, "This model is already in your list.", "exists", "model_id")
    pin, pout = price_hint(body.model_id)
    m = ModelEntry(workspace_id=c.workspace.id, provider="nebius", model_id=body.model_id.strip(), display_name=(body.name or friendly_name(body.model_id)).strip(),
                   kind=body.kind, price_in=pin, price_out=pout)
    c.db.add(m)
    c.db.commit()
    return _model_out(m)


@router.post("/models/{mid}/check")
def check_model(mid: str, c: Ctx = Depends(need("models"))):
    m = _model(c, mid)
    res = registry.check(c.db, m)
    c.db.commit()
    return {**_model_out(m), "ok": res["ok"], "message": res["message"]}


class ModelPatch(BaseModel):
    enabled: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=160)
    price_in: float | None = Field(default=None, ge=0, le=1000)
    price_out: float | None = Field(default=None, ge=0, le=1000)


@router.patch("/models/{mid}")
def patch_model(mid: str, body: ModelPatch, c: Ctx = Depends(need("models"))):
    m = _model(c, mid)
    if body.enabled is not None:
        m.enabled = body.enabled
    if body.name is not None:
        m.display_name = body.name.strip()
    if body.price_in is not None:
        m.price_in = body.price_in
    if body.price_out is not None:
        m.price_out = body.price_out
    c.db.commit()
    return _model_out(m)


@router.delete("/models/{mid}")
def delete_model(mid: str, c: Ctx = Depends(need("models"))):
    m = _model(c, mid)
    if m.provider == "baseline":
        raise ApiError(400, "Reference models cannot be removed. Turn them off instead.", "baseline")
    if c.db.execute(select(func.count()).select_from(Response).where(Response.model_entry_id == m.id)).scalar():
        m.enabled = False
        c.db.commit()
        return {"ok": True, "message": "This model has results, so it was turned off instead of removed."}
    c.db.delete(m)
    c.db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------------------
# Evaluations
# --------------------------------------------------------------------------------------
class EvalIn(BaseModel):
    suite_id: str
    name: str = Field(default="", max_length=120)
    model_ids: list[str] = Field(min_length=1, max_length=12)
    temperature: float = Field(default=0.0, ge=0, le=1.5)
    concurrency: int = Field(default=6, ge=1, le=16)
    thinking: bool = True


def _suite(c: Ctx, sid: str) -> Suite:
    s = c.db.get(Suite, sid)
    if s is None or s.workspace_id != c.workspace.id:
        raise ApiError(404, "Test not found.", "not_found")
    return s


def _eval(c: Ctx, eid: str) -> Evaluation:
    e = c.db.get(Evaluation, eid)
    if e is None or e.workspace_id != c.workspace.id:
        raise ApiError(404, "Evaluation not found.", "not_found")
    return e


def _eval_out(e: Evaluation, suite: Suite | None = None, names: dict | None = None) -> dict:
    return {"id": e.id, "name": e.name, "kind": e.kind, "suite_id": e.suite_id, "suite_name": suite.name if suite else None, "model_ids": e.model_ids,
            "models": [names.get(m, "Removed model") for m in e.model_ids] if names else None, "settings": {k: v for k, v in (e.settings or {}).items() if k != "task_ids"},
            "status": e.status, "total": e.total, "done": e.done, "cost_usd": e.cost_usd, "estimate_usd": e.estimate_usd, "message": e.message,
            "prompt_version": e.prompt_version, "created_at": e.created_at, "started_at": e.started_at, "finished_at": e.finished_at,
            "verdicts": [{"name": m["name"], "verdict": m["readiness"]["verdict"], "acc": m["acc"], "provider": m["provider"]} for m in (e.summary or {}).get("models", [])]}


def _selected(c: Ctx, ids: list[str]) -> list[ModelEntry]:
    out = []
    for mid in dict.fromkeys(ids):
        m = _model(c, mid)
        if m.status == "failed":
            raise ApiError(400, f"{m.display_name} did not pass its connection check. Check it again or remove it.", "model_failed")
        if registry.is_remote(m.provider) and m.kind != "vision":
            raise ApiError(400, f"{m.display_name} cannot read images.", "not_vision")
        out.append(m)
    return out


@router.get("/evaluations/estimate")
def estimate(suite_id: str, model_ids: str, thinking: bool = True, c: Ctx = Depends(ctx)):
    s = _suite(c, suite_id)
    ms = _selected(c, [x for x in model_ids.split(",") if x])
    n = (s.counts or {}).get("valid", 0)
    est = estimate_cost(ms, n, thinking)
    remaining = max(0.0, c.workspace.spend_limit_usd - c.workspace.spent_usd)
    calls = n * sum(1 for m in ms if registry.is_remote(m.provider) or m.model_id == "text_only")
    return {"tasks": n, "answers": n * len(ms), "calls": calls, "estimate_usd": est, "remaining_usd": round(remaining, 4), "within_budget": est <= remaining,
            "minutes": round(calls * (9.0 if thinking else 3.0) / 6 / 60, 1)}


@router.get("/evaluations")
def list_evals(suite_id: str | None = None, c: Ctx = Depends(ctx)):
    q = select(Evaluation).where(Evaluation.workspace_id == c.workspace.id)
    if suite_id:
        q = q.where(Evaluation.suite_id == suite_id)
    rows = c.db.execute(q.order_by(Evaluation.created_at.desc())).scalars().all()
    suites = {s.id: s for s in c.db.execute(select(Suite).where(Suite.workspace_id == c.workspace.id)).scalars()}
    names = {m.id: m.display_name for m in c.db.execute(select(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id)).scalars()}
    return [_eval_out(e, suites.get(e.suite_id), names) for e in rows]


@router.post("/evaluations")
def create_eval(body: EvalIn, c: Ctx = Depends(need("build"))):
    s = _suite(c, body.suite_id)
    if s.status != "ready":
        raise ApiError(400, "This test is not ready yet.", "not_ready")
    n = (s.counts or {}).get("valid", 0)
    if n == 0:
        raise ApiError(400, "This test has no usable tasks.", "empty")
    ms = _selected(c, body.model_ids)
    est = estimate_cost(ms, n, body.thinking)
    remaining = c.workspace.spend_limit_usd - c.workspace.spent_usd
    if est > remaining + 1e-9:
        raise ApiError(400, f"This run is estimated at ${est:.2f}, more than the ${max(0, remaining):.2f} left in your spending limit.", "over_budget")
    if not registry.get_key(c.db, c.workspace.id) and any(m.provider == "nebius" or m.model_id == "text_only" for m in ms):
        raise ApiError(400, "Connect Nebius AI Factory on the Models page first.", "no_connection")
    lost = [m.display_name for m in ms if m.provider.startswith("ep:") and registry.client_for(c.db, c.workspace.id, m.provider) is None]
    if lost:
        raise ApiError(400, f"The connection for {lost[0]} was removed.", "no_connection")
    if not s.locked_at:
        s.locked_at = now()
        SS.seal(c.db, s)
        s.locked_by = c.user.id
    real = [m.display_name for m in ms if m.provider not in ("baseline", "human")] or [m.display_name for m in ms]
    who = real[0] if len(real) == 1 else (" and ".join(real) if len(real) == 2 else f"{len(real)} models")
    name = body.name.strip() or f"{s.name} · {who}"
    e = Evaluation(workspace_id=c.workspace.id, suite_id=s.id, name=name[:120], model_ids=[m.id for m in ms],
                   settings={"temperature": body.temperature, "concurrency": body.concurrency, "thinking": body.thinking}, total=n * len(ms), estimate_usd=est,
                   prompt_version=C.PROMPT_VERSION, created_by=c.user.id)
    c.db.add(e)
    c.db.flush()
    jobs.enqueue(c.db, c.workspace.id, "evaluate", e.id)
    audit.record(c.db, c.workspace.id, c.user.id, "evaluation.started", f"Started {e.name}", "evaluation", e.id, c.ip)
    c.db.commit()
    return _eval_out(e, s)


@router.get("/evaluations/{eid}")
def get_eval(eid: str, c: Ctx = Depends(ctx)):
    e = _eval(c, eid)
    s = c.db.get(Suite, e.suite_id)
    names = {m.id: m.display_name for m in c.db.execute(select(ModelEntry).where(ModelEntry.id.in_(e.model_ids))).scalars()}
    d = _eval_out(e, s, names)
    if e.status in ("running", "paused", "queued", "failed"):
        rows = c.db.execute(select(Response.model_entry_id, func.count(), func.sum(cast(Response.correct, S_INT))).where(Response.evaluation_id == e.id)
                            .group_by(Response.model_entry_id)).all()
        d["live"] = {mid: {"done": n, "correct": int(k or 0)} for mid, n, k in rows}
        d["per_model_total"] = (s.counts or {}).get("valid", 0) if e.kind == "models" else len((e.settings or {}).get("task_ids", []))
    d["summary"] = e.summary or None
    d["suite"] = {"id": s.id, "name": s.name, "kind": (s.config or {}).get("kind", "generated"), "rulebook": s.rulebook_snapshot.get("name"), "rulebook_version": s.rulebook_snapshot.get("version"),
                  "fingerprint": s.fingerprint, "tasks": (s.counts or {}).get("valid", 0), "policy": s.rulebook_snapshot.get("policy"),
                  "rules": s.rulebook_snapshot.get("rules")}
    if e.status == "completed" and e.kind == "models":
        d["inspectors"] = _inspector_compare(c, e)
    return d


def _kind(suite: Suite | None) -> str:
    return "photos" if suite and (suite.config or {}).get("kind") == "photos" else "generated"


@router.get("/evaluations/{eid}/realism")
def realism(eid: str, other: str | None = None, c: Ctx = Depends(ctx)):
    """Compare this evaluation with one of the other kind (generated scenes against the site's own photos)."""
    from ..services import realism as RL
    e = _eval(c, eid)
    me = c.db.get(Suite, e.suite_id)
    mine = _kind(me)
    rows = c.db.execute(select(Evaluation).where(Evaluation.workspace_id == c.workspace.id, Evaluation.status.in_(["completed", "cancelled"]),
                                                 Evaluation.id != e.id).order_by(Evaluation.created_at.desc()).limit(200)).scalars().all()
    suites = {s.id: s for s in c.db.execute(select(Suite).where(Suite.id.in_({r.suite_id for r in rows}))).scalars()} if rows else {}
    tmpl = (me.rulebook_snapshot or {}).get("template") if me else None
    cands = []
    for r in rows:
        su = suites.get(r.suite_id)
        if _kind(su) == mine or not r.summary:
            continue
        n = len(RL.shared_models(e.summary or {}, r.summary))
        if n:
            cands.append({"id": r.id, "name": r.name, "suite": su.name if su else "", "shared": n, "finished_at": r.finished_at,
                          "same_site": bool(tmpl and su and (su.rulebook_snapshot or {}).get("template") == tmpl)})
    cands.sort(key=lambda x: (-int(x["shared"] >= 2), -int(x["same_site"]), -x["shared"]))
    out = {"kind": mine, "candidates": cands, "result": None, "other": None}
    if not e.summary:
        return out
    pick = next((x for x in cands if x["id"] == other), None) if other else (cands[0] if cands else None)
    if pick is None:
        return out
    oe = c.db.get(Evaluation, pick["id"])
    gen, ph = (e, oe) if mine == "generated" else (oe, e)
    ph_suite = c.db.get(Suite, ph.suite_id)
    out["other"] = pick
    out["result"] = RL.compare(gen.summary, ph.summary, (ph_suite.counts or {}).get("valid", 0) if ph_suite else 0)
    out["generated_id"], out["photos_id"] = gen.id, ph.id
    return out


class EvalPatch(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.patch("/evaluations/{eid}")
def rename_eval(eid: str, body: EvalPatch, c: Ctx = Depends(need("build"))):
    e = _eval(c, eid)
    e.name = body.name.strip()
    audit.record(c.db, c.workspace.id, c.user.id, "evaluation.renamed", f"Renamed an evaluation to {e.name}", "evaluation", e.id, c.ip)
    c.db.commit()
    return {"ok": True, "name": e.name}


def _inspector_compare(c: Ctx, e: Evaluation) -> list[dict]:
    out = []
    insp = c.db.execute(select(Evaluation).where(Evaluation.suite_id == e.suite_id, Evaluation.kind == "inspector", Evaluation.status == "completed")).scalars().all()
    for ie in insp:
        hr = {r.task_id: r.correct for r in c.db.execute(select(Response).where(Response.evaluation_id == ie.id)).scalars()}
        if not hr:
            continue
        hk = sum(hr.values())
        lo, hi = S.wilson(hk, len(hr))
        row = {"evaluation_id": ie.id, "name": ie.name, "n": len(hr), "acc": round(hk / len(hr), 4), "ci": [round(lo, 4), round(hi, 4)], "models": []}
        for mid in e.model_ids:
            mr = {r.task_id: r.correct for r in c.db.execute(select(Response).where(Response.evaluation_id == e.id, Response.model_entry_id == mid,
                                                                                    Response.task_id.in_(list(hr)))).scalars()}
            if not mr:
                continue
            k = sum(mr.values())
            m = c.db.get(ModelEntry, mid)
            row["models"].append({"id": mid, "name": m.display_name if m else "Removed model", "n": len(mr), "acc": round(k / len(mr), 4)})
        out.append(row)
    return out


def _control(c: Ctx, eid: str, action: str) -> dict:
    e = _eval(c, eid)
    if action == "pause":
        if e.status not in ("running", "queued"):
            raise ApiError(400, "This run is not in progress.", "bad_state")
        e.status = "paused"
        e.message = "Paused by a team member."
    elif action == "resume":
        if e.status not in ("paused", "failed"):
            raise ApiError(400, "This run is not paused.", "bad_state")
        if c.workspace.spent_usd >= c.workspace.spend_limit_usd:
            raise ApiError(400, "The spending limit has been reached. Raise it in Settings first.", "over_budget")
        e.status = "queued"
        e.message = ""
        jobs.cancel_for(c.db, e.id)
        jobs.enqueue(c.db, c.workspace.id, "evaluate", e.id)
    elif action == "cancel":
        if e.status in ("completed", "cancelled"):
            raise ApiError(400, "This run has already finished.", "bad_state")
        e.status = "cancelled"
        e.finished_at = now()
        e.message = "Stopped by a team member. Answers so far are kept."
        jobs.cancel_for(c.db, e.id)
        e.summary = compute(c.db, e)
    audit.record(c.db, c.workspace.id, c.user.id, f"evaluation.{action}", f"{ {'pause': 'Paused', 'resume': 'Resumed', 'cancel': 'Stopped'}[action]} {e.name}", "evaluation", e.id, c.ip)
    c.db.commit()
    return get_eval(eid, c)


@router.post("/evaluations/{eid}/pause")
def pause(eid: str, c: Ctx = Depends(need("build"))):
    return _control(c, eid, "pause")


@router.post("/evaluations/{eid}/resume")
def resume(eid: str, c: Ctx = Depends(need("build"))):
    return _control(c, eid, "resume")


@router.post("/evaluations/{eid}/cancel")
def cancel(eid: str, c: Ctx = Depends(need("build"))):
    return _control(c, eid, "cancel")


@router.post("/evaluations/{eid}/refresh")
def refresh(eid: str, c: Ctx = Depends(need("build"))):
    e = _eval(c, eid)
    if e.status not in ("completed", "cancelled"):
        raise ApiError(400, "Results are calculated when the run finishes.", "bad_state")
    e.summary = compute(c.db, e)
    c.db.commit()
    return get_eval(eid, c)


@router.delete("/evaluations/{eid}")
def delete_eval(eid: str, c: Ctx = Depends(need("build"))):
    from ..models import Report

    e = _eval(c, eid)
    if e.status in ("running", "queued"):
        raise ApiError(400, "Stop the run before deleting it.", "running")
    if c.db.execute(select(func.count()).select_from(Report).where(Report.evaluation_id == e.id)).scalar():
        raise ApiError(400, "Reports were made from this run. Delete them first.", "in_use")
    jobs.cancel_for(c.db, e.id)
    audit.record(c.db, c.workspace.id, c.user.id, "evaluation.deleted", f"Deleted {e.name}", "evaluation", e.id, c.ip)
    c.db.delete(e)
    c.db.commit()
    return {"ok": True}


def _resp_out(r: Response, t: Task, names: dict) -> dict:
    return {"id": r.id, "model_id": r.model_entry_id, "model": names.get(r.model_entry_id), "task_id": t.id, "code": t.code, "category": t.category,
            "question": t.question, "answer_type": t.answer_type, "expected": t.answer, "prediction": r.prediction, "correct": r.correct, "score": r.score,
            "failure": r.failure, "reason": (r.parsed or {}).get("reason", ""), "latency_ms": r.latency_ms, "cost_usd": r.cost_usd, "view": t.view,
            "condition": t.condition, "band": t.band, "twin_kind": t.twin_kind, "image": f"/api/images/{t.image_sha}", "detail": r.detail}


@router.get("/evaluations/{eid}/responses")
def responses(eid: str, model: str | None = None, failure: str | None = None, category: str | None = None, band: str | None = None,
              condition: str | None = None, view: str | None = None, correct: bool | None = None, task_id: str | None = None,
              offset: int = Query(0, ge=0), limit: int = Query(40, ge=1, le=200), c: Ctx = Depends(ctx)):
    e = _eval(c, eid)
    q = select(Response, Task).join(Task, Task.id == Response.task_id).where(Response.evaluation_id == e.id)
    for col, val in ((Response.model_entry_id, model), (Response.failure, failure), (Task.category, category), (Task.band, band),
                     (Task.condition, condition), (Task.view, view), (Task.id, task_id)):
        if val:
            q = q.where(col == val)
    if correct is not None:
        q = q.where(Response.correct == correct)
    total = c.db.execute(select(func.count()).select_from(q.subquery())).scalar()
    rows = c.db.execute(q.order_by(Task.idx, Response.model_entry_id).offset(offset).limit(limit)).all()
    names = {m.id: m.display_name for m in c.db.execute(select(ModelEntry).where(ModelEntry.id.in_(e.model_ids))).scalars()}
    return {"total": total, "items": [_resp_out(r, t, names) for r, t in rows]}


@router.get("/responses/{rid}")
def response_detail(rid: str, c: Ctx = Depends(ctx)):
    r = c.db.get(Response, rid)
    if r is None:
        raise ApiError(404, "Answer not found.", "not_found")
    e = _eval(c, r.evaluation_id)
    t = c.db.get(Task, r.task_id)
    names = {m.id: m.display_name for m in c.db.execute(select(ModelEntry).where(ModelEntry.id.in_(e.model_ids))).scalars()}
    d = _resp_out(r, t, names)
    d.update({"raw": r.raw, "evidence": t.evidence, "frame": t.frame, "tags": t.tags, "meta": t.meta, "attempts": r.attempts, "error": r.error,
              "others": [{"model": names.get(o.model_entry_id), "prediction": o.prediction, "correct": o.correct, "failure": o.failure}
                         for o in c.db.execute(select(Response).where(Response.evaluation_id == e.id, Response.task_id == t.id, Response.id != r.id)).scalars()]})
    tw = None
    if t.twin_of:
        base = c.db.execute(select(Task).where(Task.suite_id == t.suite_id, Task.local == t.twin_of)).scalar_one_or_none()
        if base:
            br = c.db.execute(select(Response).where(Response.evaluation_id == e.id, Response.task_id == base.id, Response.model_entry_id == r.model_entry_id)).scalar_one_or_none()
            tw = {"code": base.code, "image": f"/api/images/{base.image_sha}", "view": base.view, "condition": base.condition, "expected": base.answer,
                  "prediction": br.prediction if br else None, "correct": br.correct if br else None, "relation": t.twin_kind, "response_id": br.id if br else None}
    d["twin"] = tw
    return d


@router.get("/evaluations/{eid}/export")
def export(eid: str, fmt: str = "csv", c: Ctx = Depends(ctx)):
    e = _eval(c, eid)
    rows = c.db.execute(select(Response, Task).join(Task, Task.id == Response.task_id).where(Response.evaluation_id == e.id).order_by(Task.idx)).all()
    names = {m.id: m for m in c.db.execute(select(ModelEntry).where(ModelEntry.id.in_(e.model_ids))).scalars()}
    fname = "".join(ch if ch.isalnum() else "-" for ch in e.name.lower()).strip("-")[:60] or "evaluation"
    if fmt == "json":
        payload = {"evaluation": _eval_out(e), "summary": e.summary, "responses": [
            {"task": t.code, "model": names[r.model_entry_id].model_id if r.model_entry_id in names else None, "category": t.category, "question": t.question,
             "expected": t.answer, "prediction": r.prediction, "correct": r.correct, "score": r.score, "failure": r.failure, "raw": r.raw,
             "latency_ms": r.latency_ms, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out, "cost_usd": r.cost_usd} for r, t in rows]}
        return RawResponse(json.dumps(payload, default=str, indent=1), media_type="application/json",
                           headers={"Content-Disposition": f'attachment; filename="{fname}.json"'})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["task", "model", "category", "view", "condition", "difficulty", "question", "expected", "prediction", "correct", "score", "failure", "latency_ms", "cost_usd"])
    for r, t in rows:
        m = names.get(r.model_entry_id)
        w.writerow([t.code, m.display_name if m else "", C.CATEGORIES[t.category]["name"], t.view, t.condition, t.band, t.question,
                    json.dumps(t.answer.get("value")), json.dumps(r.prediction), r.correct, round(r.score, 3),
                    C.FAILURES.get(r.failure, {}).get("name", "") if r.failure else "", r.latency_ms, r.cost_usd])
    return RawResponse(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})


# --------------------------------------------------------------------------------------
# Inspector mode: a person takes the same test
# --------------------------------------------------------------------------------------
class InspectorIn(BaseModel):
    suite_id: str
    size: int = Field(default=20, ge=5, le=100)


def _human_entry(c: Ctx) -> ModelEntry:
    m = c.db.execute(select(ModelEntry).where(ModelEntry.workspace_id == c.workspace.id, ModelEntry.provider == "human", ModelEntry.model_id == c.user.id)).scalar_one_or_none()
    if m is None:
        m = ModelEntry(workspace_id=c.workspace.id, provider="human", model_id=c.user.id, display_name=f"{c.user.name} (inspector)", kind="human", status="ready")
        c.db.add(m)
        c.db.flush()
    return m


@router.post("/inspector")
def start_inspector(body: InspectorIn, c: Ctx = Depends(need("review"))):
    s = _suite(c, body.suite_id)
    if s.status != "ready":
        raise ApiError(400, "This test is not ready yet.", "not_ready")
    ids = list(c.db.execute(select(Task.id).where(Task.suite_id == s.id, Task.status == "valid").order_by(Task.idx)).scalars())
    if not ids:
        raise ApiError(400, "This test has no usable tasks.", "empty")
    m = _human_entry(c)
    existing = c.db.execute(select(Evaluation).where(Evaluation.suite_id == s.id, Evaluation.kind == "inspector", Evaluation.created_by == c.user.id,
                                                     Evaluation.status == "running")).scalars().first()
    if existing:
        return {"id": existing.id, "resumed": True}
    rng = random.Random(f"{s.id}:{c.user.id}:{now().isoformat()}")
    pick = rng.sample(ids, k=min(body.size, len(ids)))
    e = Evaluation(workspace_id=c.workspace.id, suite_id=s.id, name=f"Inspector test · {c.user.name}", kind="inspector", model_ids=[m.id],
                   settings={"task_ids": pick}, total=len(pick), status="running", started_at=now(), prompt_version=C.PROMPT_VERSION, created_by=c.user.id)
    c.db.add(e)
    audit.record(c.db, c.workspace.id, c.user.id, "inspector.started", f"{c.user.name} started an inspector test on {s.name}", "evaluation", e.id, c.ip)
    c.db.commit()
    return {"id": e.id, "resumed": False}


@router.get("/inspector/{eid}")
def inspector_next(eid: str, c: Ctx = Depends(ctx)):
    e = _eval(c, eid)
    if e.kind != "inspector" or e.created_by != c.user.id:
        raise ApiError(404, "Inspector test not found.", "not_found")
    done = set(c.db.execute(select(Response.task_id).where(Response.evaluation_id == e.id)).scalars())
    order = e.settings.get("task_ids", [])
    nxt = next((tid for tid in order if tid not in done), None)
    out = {"id": e.id, "name": e.name, "status": e.status, "done": len(done), "total": len(order)}
    if nxt and e.status == "running":
        t = c.db.get(Task, nxt)
        out["task"] = {"id": t.id, "code": t.code, "category": t.category, "question": t.question, "answer_type": t.answer_type, "view": t.view,
                       "condition": t.condition, "image": f"/api/images/{t.image_sha}", "tags": [tg["id"] for tg in t.tags], "rules": t.rules,
                       "rule_text": {r: C.rule_statement(r, c.db.get(Suite, t.suite_id).rulebook_snapshot["rules"][r]["params"]) for r in t.rules}}
    if e.status == "completed":
        out["summary"] = (e.summary or {}).get("models", [None])[0]
    return out


class InspectorAnswer(BaseModel):
    task_id: str
    answer: bool | int | float | str | list | None = None
    ids: list[str] = []
    latency_ms: int = Field(default=0, ge=0, le=3_600_000)


@router.post("/inspector/{eid}/answer")
def inspector_answer(eid: str, body: InspectorAnswer, c: Ctx = Depends(need("review"))):
    e = _eval(c, eid)
    if e.kind != "inspector" or e.created_by != c.user.id:
        raise ApiError(404, "Inspector test not found.", "not_found")
    if e.status != "running":
        raise ApiError(400, "This inspector test has finished.", "finished")
    if body.task_id not in e.settings.get("task_ids", []):
        raise ApiError(400, "That task is not part of this test.", "bad_task")
    t = c.db.get(Task, body.task_id)
    entry = c.db.get(ModelEntry, e.model_ids[0])
    payload = {"answer": body.answer}
    if t.answer_type == "verdict_ids":
        payload["ids"] = body.ids
    r = record_human(c.db, e, entry, t, payload, body.latency_ms)
    c.db.flush()
    done = c.db.execute(select(func.count()).select_from(Response).where(Response.evaluation_id == e.id)).scalar()
    e.done = done
    if done >= len(e.settings.get("task_ids", [])):
        e.status = "completed"
        e.finished_at = now()
        e.summary = compute(c.db, e)
        audit.record(c.db, c.workspace.id, c.user.id, "inspector.completed", f"{c.user.name} finished an inspector test", "evaluation", e.id, c.ip)
    c.db.commit()
    return {"correct": r.correct, "expected": t.answer, "failure": r.failure, "evidence": t.evidence, "frame": t.frame, "tags": t.tags, "done": done,
            "finished": e.status == "completed"}


@router.post("/inspector/{eid}/finish")
def inspector_finish(eid: str, c: Ctx = Depends(need("review"))):
    e = _eval(c, eid)
    if e.kind != "inspector" or e.created_by != c.user.id:
        raise ApiError(404, "Inspector test not found.", "not_found")
    if e.status == "running":
        e.status = "completed" if e.done else "cancelled"
        e.finished_at = now()
        e.summary = compute(c.db, e)
        c.db.commit()
    return inspector_next(eid, c)


@router.get("/jobs/active")
def active_jobs(c: Ctx = Depends(ctx)):
    rows = c.db.execute(select(Job).where(Job.workspace_id == c.workspace.id, Job.status.in_(["queued", "running"]))).scalars().all()
    return [{"id": j.id, "kind": j.kind, "target_id": j.target_id, "status": j.status} for j in rows]
