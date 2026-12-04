"""Rulebooks, test suites, tasks, review and images."""
from __future__ import annotations

import base64
import random
import secrets

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core import storage
from ..core.config import get_settings
from ..engine import catalog as C
from ..engine import questions as Q
from ..engine import render as RR
from ..engine.scene import SceneBuildError, build_scene
from ..models import Blob, Evaluation, Job, Review, Rulebook, Scene, Suite, Task, now
from ..services import audit, jobs
from ..services import suites as SS
from .deps import ApiError, Ctx, ctx, need

router = APIRouter(prefix="/api", tags=["library"])


# --------------------------------------------------------------------------------------
# Rulebooks
# --------------------------------------------------------------------------------------
class RuleCfg(BaseModel):
    enabled: bool
    severity: str
    params: dict[str, float] = {}


class RulebookIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=600)
    template: str = "warehouse"
    copy_from: str | None = None
    rules: dict[str, RuleCfg] | None = None
    policy: dict[str, float] | None = None


def _validate_rules(rules: dict) -> dict:
    out = {}
    for code in C.RULE_ORDER:
        base = C.default_rule_config(code, False)
        cfg = rules.get(code)
        if cfg is None:
            out[code] = base
            continue
        cfg = cfg if isinstance(cfg, dict) else cfg.model_dump()
        if cfg["severity"] not in C.SEVERITY_RANK:
            raise ApiError(400, f"Choose a valid severity for {C.RULES[code]['name']}.", "bad_rule")
        params = {}
        for p, spec in C.RULES[code]["params"].items():
            v = float(cfg.get("params", {}).get(p, spec["default"]))
            if not spec["min"] <= v <= spec["max"]:
                raise ApiError(400, f"{spec['label']} for {C.RULES[code]['name']} must be between {spec['min']:g} and {spec['max']:g} {spec['unit']}.", "bad_rule")
            params[p] = v
        out[code] = {"enabled": bool(cfg["enabled"]), "severity": cfg["severity"], "params": params}
    if not any(v["enabled"] for v in out.values()):
        raise ApiError(400, "Turn on at least one rule.", "no_rules")
    return out


def _validate_policy(policy: dict) -> dict:
    out = dict(C.DEFAULT_POLICY)
    for k, v in (policy or {}).items():
        if k not in out:
            continue
        v = float(v)
        if not 0 <= v <= 1:
            raise ApiError(400, f"{C.POLICY_FIELDS[k]['label']} must be between 0% and 100%.", "bad_policy")
        out[k] = v
    return out


def _rb_out(rb: Rulebook, usage: int = 0) -> dict:
    enabled = [k for k, v in rb.rules.items() if v.get("enabled")]
    return {"id": rb.id, "name": rb.name, "description": rb.description, "template": rb.template, "rules": rb.rules, "policy": rb.policy,
            "version": rb.version, "archived": rb.archived, "updated_at": rb.updated_at, "created_at": rb.created_at, "enabled": len(enabled),
            "critical": sum(1 for k in enabled if rb.rules[k]["severity"] == "critical"), "suites": usage,
            "statements": {k: C.rule_statement(k, v["params"]) for k, v in rb.rules.items()}}


def _rb(c: Ctx, rid: str) -> Rulebook:
    rb = c.db.get(Rulebook, rid)
    if rb is None or rb.workspace_id != c.workspace.id:
        raise ApiError(404, "Rulebook not found.", "not_found")
    return rb


@router.get("/rulebooks")
def list_rulebooks(archived: bool = False, c: Ctx = Depends(ctx)):
    rows = c.db.execute(select(Rulebook).where(Rulebook.workspace_id == c.workspace.id, Rulebook.archived == archived).order_by(Rulebook.updated_at.desc())).scalars().all()
    usage = dict(c.db.execute(select(Suite.rulebook_id, func.count()).where(Suite.workspace_id == c.workspace.id).group_by(Suite.rulebook_id)).all())
    return [_rb_out(r, usage.get(r.id, 0)) for r in rows]


@router.post("/rulebooks")
def create_rulebook(body: RulebookIn, c: Ctx = Depends(need("build"))):
    if body.copy_from:
        src = _rb(c, body.copy_from)
        rules, policy, template = dict(src.rules), dict(src.policy), src.template
    else:
        if body.template not in C.TEMPLATES:
            raise ApiError(400, "Choose a starting template.", "bad_template")
        t = C.template_copy(body.template)
        rules, policy, template = t["rules"], dict(C.DEFAULT_POLICY), body.template
    if body.rules:
        rules = _validate_rules({k: v.model_dump() for k, v in body.rules.items()})
    if body.policy:
        policy = _validate_policy(body.policy)
    rb = Rulebook(workspace_id=c.workspace.id, name=body.name.strip(), description=body.description.strip(), template=template, rules=rules,
                  policy=policy, created_by=c.user.id)
    c.db.add(rb)
    c.db.flush()
    audit.record(c.db, c.workspace.id, c.user.id, "rulebook.created", f"Created rulebook {rb.name}", "rulebook", rb.id, c.ip)
    c.db.commit()
    return _rb_out(rb)


@router.get("/rulebooks/{rid}")
def get_rulebook(rid: str, c: Ctx = Depends(ctx)):
    rb = _rb(c, rid)
    usage = c.db.execute(select(func.count()).select_from(Suite).where(Suite.rulebook_id == rb.id)).scalar()
    return _rb_out(rb, usage)


class RulebookPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=600)
    rules: dict[str, RuleCfg] | None = None
    policy: dict[str, float] | None = None
    archived: bool | None = None


@router.patch("/rulebooks/{rid}")
def update_rulebook(rid: str, body: RulebookPatch, c: Ctx = Depends(need("build"))):
    rb = _rb(c, rid)
    changed = False
    if body.name is not None:
        rb.name = body.name.strip()
    if body.description is not None:
        rb.description = body.description.strip()
    if body.rules is not None:
        new = _validate_rules({k: v.model_dump() for k, v in body.rules.items()})
        changed = changed or new != rb.rules
        rb.rules = new
    if body.policy is not None:
        new = _validate_policy(body.policy)
        changed = changed or new != rb.policy
        rb.policy = new
    if body.archived is not None:
        rb.archived = body.archived
    if changed:
        rb.version += 1
    audit.record(c.db, c.workspace.id, c.user.id, "rulebook.updated", f"Updated rulebook {rb.name}" + (f" (version {rb.version})" if changed else ""), "rulebook", rb.id, c.ip)
    c.db.commit()
    return get_rulebook(rid, c)


@router.delete("/rulebooks/{rid}")
def delete_rulebook(rid: str, c: Ctx = Depends(need("build"))):
    rb = _rb(c, rid)
    if c.db.execute(select(func.count()).select_from(Suite).where(Suite.rulebook_id == rb.id)).scalar():
        raise ApiError(400, "This rulebook is used by tests. Archive it instead.", "in_use")
    audit.record(c.db, c.workspace.id, c.user.id, "rulebook.deleted", f"Deleted rulebook {rb.name}", "rulebook", rb.id, c.ip)
    c.db.delete(rb)
    c.db.commit()
    return {"ok": True}


class PreviewIn(BaseModel):
    rulebook_id: str | None = None
    rules: dict[str, RuleCfg] | None = None
    environment: str = "warehouse"
    view: str = "camera"
    condition: str = "clear"
    band: str = "medium"
    seed: int | None = None


@router.post("/preview")
def preview(body: PreviewIn, c: Ctx = Depends(ctx)):
    """Draw one sample scene for a rulebook, with a few of the questions it would produce."""
    if body.rules:
        rules = _validate_rules({k: v.model_dump() for k, v in body.rules.items()})
    elif body.rulebook_id:
        rules = _rb(c, body.rulebook_id).rules
    else:
        rules = C.template_copy("warehouse")["rules"]
    rb = {"rules": rules}
    if body.environment not in C.ENVIRONMENTS or body.view not in C.VIEWS or body.condition not in C.CONDITIONS or body.band not in C.BANDS:
        raise ApiError(400, "Choose valid preview options.", "bad_preview")
    seed = body.seed if body.seed is not None else secrets.randbelow(10 ** 9)
    scene = None
    for attempt in range(5):
        try:
            scene = build_scene(seed + attempt, body.environment, body.band, rb)
            break
        except SceneBuildError:
            continue
    if scene is None:
        raise ApiError(400, "Could not draw a scene with these settings. Try another.", "preview_failed")
    data, mime, info, _ = RR.render(scene, body.view, body.condition if body.view in ("camera", "angled") else "clear")
    ctx_ = Q.Context(scene, rb)
    rng = random.Random(seed)
    qs = []
    for cat in rng.sample(list(Q.BUILDERS), k=len(Q.BUILDERS)):
        if body.view == "angled" and cat == "measurement":
            continue
        t = Q.BUILDERS[cat](ctx_, rng)
        if t:
            qs.append({"category": cat, "question": t["question"], "answer": t["answer"], "answer_type": t["answer_type"], "evidence": t.get("evidence", [])})
        if len(qs) >= 4:
            break
    viol = [{"rule": v["rule"], "id": v["id"], "severity": v["severity"], "name": C.RULES[v["rule"]]["name"]} for v in ctx_.violations]
    return {"seed": seed, "image": f"data:{mime};base64,{base64.b64encode(data).decode()}", "frame": info["frame"], "tags": info["tags"],
            "questions": qs, "violations": viol, "counts": {"workers": len(scene["workers"]), "forklifts": len(scene["forklifts"])}}


# --------------------------------------------------------------------------------------
# Suites
# --------------------------------------------------------------------------------------
class SuiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    rulebook_id: str
    scenes: int = Field(default=24, ge=4)
    questions_per_scene: int = Field(default=4, ge=1, le=6)
    environments: list[str] = ["warehouse"]
    views: list[str] = list(C.DEFAULT_SUITE_CONFIG["views"])
    conditions: list[str] = list(C.CONDITIONS)
    difficulty_mix: dict[str, int] = dict(C.DEFAULT_SUITE_CONFIG["difficulty_mix"])
    categories: list[str] = list(C.CATEGORIES)
    twins: list[str] = list(C.TWIN_KINDS)
    twin_rate: float = Field(default=0.35, ge=0, le=1)
    seed: int | None = Field(default=None, ge=0, le=2 ** 31 - 1)


def _suite_out(s: Suite, rb_name: str | None = None) -> dict:
    return {"id": s.id, "name": s.name, "rulebook_id": s.rulebook_id, "rulebook_name": rb_name or s.rulebook_snapshot.get("name"),
            "rulebook_version": s.rulebook_snapshot.get("version"), "config": s.config, "seed": s.seed, "status": s.status, "progress": s.progress,
            "message": s.message, "fingerprint": s.fingerprint, "counts": s.counts or {}, "quality": s.quality or {}, "integrity": _integrity_out(s.integrity),
            "eyes": s.eyes or {}, "generator_version": s.generator_version, "parent_id": s.parent_id, "created_at": s.created_at,
            "locked_at": s.locked_at, "locked": s.locked_at is not None}


def _integrity_out(ic: dict | None) -> dict:
    if not ic:
        return {}
    return {k: v for k, v in ic.items() if k != "results"} | {"examples": (ic.get("results") or [])[:12]}


def _suite(c: Ctx, sid: str) -> Suite:
    s = c.db.get(Suite, sid)
    if s is None or s.workspace_id != c.workspace.id:
        raise ApiError(404, "Test not found.", "not_found")
    return s


def _check_config(body: SuiteIn) -> dict:
    lim = get_settings().max_suite_scenes
    if body.scenes > lim:
        raise ApiError(400, f"A test can have at most {lim} scenes.", "too_many", "scenes")
    for name, values, allowed in (("environments", body.environments, C.ENVIRONMENTS), ("views", body.views, C.VIEWS),
                                  ("conditions", body.conditions, C.CONDITIONS), ("categories", body.categories, C.CATEGORIES),
                                  ("twins", body.twins, C.TWIN_KINDS)):
        if any(v not in allowed for v in values):
            raise ApiError(400, "Some options are not recognised.", "bad_option", name)
        if name != "twins" and not values:
            raise ApiError(400, {"environments": "Choose at least one site.", "views": "Choose at least one view.", "conditions": "Choose at least one camera condition.",
                                 "categories": "Choose at least one question type."}[name], "empty", name)
    mix = {b: max(0, int(body.difficulty_mix.get(b, 0))) for b in C.BANDS}
    if sum(mix.values()) <= 0:
        raise ApiError(400, "Set a difficulty mix.", "bad_mix", "difficulty_mix")
    cfg = body.model_dump(exclude={"name", "rulebook_id", "seed"})
    cfg["difficulty_mix"] = mix
    return cfg


@router.get("/suites")
def list_suites(c: Ctx = Depends(ctx)):
    rows = c.db.execute(select(Suite).where(Suite.workspace_id == c.workspace.id).order_by(Suite.created_at.desc())).scalars().all()
    names = {r.id: r.name for r in c.db.execute(select(Rulebook).where(Rulebook.workspace_id == c.workspace.id)).scalars()}
    out = []
    for s in rows:
        d = _suite_out(s, names.get(s.rulebook_id))
        d.pop("quality")
        d["integrity"] = {k: d["integrity"].get(k) for k in ("total", "caught", "rate")} if d["integrity"] else {}
        out.append(d)
    return out


def _create_suite(c: Ctx, name: str, rb: Rulebook | None, snapshot: dict, cfg: dict, seed: int, parent: str | None = None) -> Suite:
    s = Suite(workspace_id=c.workspace.id, name=name, rulebook_id=rb.id if rb else None, rulebook_snapshot=snapshot, config=cfg, seed=seed,
              generator_version=C.GENERATOR_VERSION, created_by=c.user.id, parent_id=parent, message="Waiting to start")
    c.db.add(s)
    c.db.flush()
    jobs.enqueue(c.db, c.workspace.id, "generate_suite", s.id)
    return s


@router.post("/suites")
def create_suite(body: SuiteIn, c: Ctx = Depends(need("build"))):
    rb = _rb(c, body.rulebook_id)
    cfg = _check_config(body)
    snap = {"id": rb.id, "name": rb.name, "version": rb.version, "rules": rb.rules, "policy": rb.policy, "template": rb.template}
    s = _create_suite(c, body.name.strip(), rb, snap, cfg, body.seed if body.seed is not None else secrets.randbelow(2 ** 31 - 1))
    audit.record(c.db, c.workspace.id, c.user.id, "suite.created", f"Started building test {s.name}", "suite", s.id, c.ip)
    c.db.commit()
    return _suite_out(s, rb.name)


@router.get("/suites/{sid}")
def get_suite(sid: str, c: Ctx = Depends(ctx)):
    s = _suite(c, sid)
    d = _suite_out(s)
    d["evaluations"] = [{"id": e.id, "name": e.name, "status": e.status, "kind": e.kind, "created_at": e.created_at}
                        for e in c.db.execute(select(Evaluation).where(Evaluation.suite_id == s.id).order_by(Evaluation.created_at.desc())).scalars()]
    return d


class SuitePatch(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.patch("/suites/{sid}")
def rename_suite(sid: str, body: SuitePatch, c: Ctx = Depends(need("build"))):
    s = _suite(c, sid)
    s.name = body.name.strip()
    c.db.commit()
    return get_suite(sid, c)


@router.post("/suites/{sid}/lock")
def lock_suite(sid: str, c: Ctx = Depends(need("build"))):
    s = _suite(c, sid)
    if s.status != "ready":
        raise ApiError(400, "The test can be locked once it is ready.", "not_ready")
    if s.locked_at:
        return get_suite(sid, c)
    if (s.config or {}).get("kind") == "photos" and not (s.counts or {}).get("valid"):
        raise ApiError(400, "Confirm at least one answer before locking this test.", "empty")
    s.locked_at = now()
    s.locked_by = c.user.id
    SS.seal(c.db, s)
    audit.record(c.db, c.workspace.id, c.user.id, "suite.locked", f"Locked test {s.name}", "suite", s.id, c.ip)
    c.db.commit()
    return get_suite(sid, c)


@router.post("/suites/{sid}/rerun")
def rerun_suite(sid: str, c: Ctx = Depends(need("build"))):
    """Same recipe, fresh seed: a brand new set of scenes that measures the same things."""
    s = _suite(c, sid)
    if (s.config or {}).get("kind") == "photos":
        raise ApiError(400, "Photo tests are made from your own photos, so there are no scenes to draw again.", "photo_test")
    base = s.name.split(" · fresh")[0]
    n = c.db.execute(select(func.count()).select_from(Suite).where(Suite.parent_id == (s.parent_id or s.id))).scalar() + 1
    new = _create_suite(c, f"{base} · fresh {n}", c.db.get(Rulebook, s.rulebook_id) if s.rulebook_id else None, s.rulebook_snapshot, dict(s.config),
                        secrets.randbelow(2 ** 31 - 1), parent=s.parent_id or s.id)
    audit.record(c.db, c.workspace.id, c.user.id, "suite.rerun", f"Built fresh scenes for {base}", "suite", new.id, c.ip)
    c.db.commit()
    return _suite_out(new)


@router.post("/suites/{sid}/rebuild")
def rebuild_suite(sid: str, c: Ctx = Depends(need("build"))):
    s = _suite(c, sid)
    if (s.config or {}).get("kind") == "photos":
        raise ApiError(400, "Photo tests are made from your own photos, so there are no scenes to draw again.", "photo_test")
    if s.status not in ("failed",):
        raise ApiError(400, "Only a test that stopped can be rebuilt.", "bad_state")
    s.status = "queued"
    s.progress = 0
    s.message = "Waiting to start"
    jobs.enqueue(c.db, c.workspace.id, "generate_suite", s.id)
    c.db.commit()
    return get_suite(sid, c)


@router.post("/suites/{sid}/cancel")
def cancel_suite(sid: str, c: Ctx = Depends(need("build"))):
    s = _suite(c, sid)
    if s.status not in ("queued", "generating", "checking"):
        raise ApiError(400, "This test is not being built.", "bad_state")
    jobs.cancel_for(c.db, s.id)
    s.status = "failed"
    s.message = "Stopped by a team member."
    c.db.commit()
    return get_suite(sid, c)


@router.delete("/suites/{sid}")
def delete_suite(sid: str, c: Ctx = Depends(need("build"))):
    s = _suite(c, sid)
    if s.locked_at:
        raise ApiError(400, "Locked tests keep their evidence and cannot be deleted.", "locked")
    if c.db.execute(select(func.count()).select_from(Evaluation).where(Evaluation.suite_id == s.id)).scalar():
        raise ApiError(400, "This test has evaluations. Delete those first.", "in_use")
    jobs.cancel_for(c.db, s.id)
    audit.record(c.db, c.workspace.id, c.user.id, "suite.deleted", f"Deleted test {s.name}", "suite", s.id, c.ip)
    c.db.delete(s)
    c.db.commit()
    return {"ok": True}


@router.post("/suites/{sid}/eyes")
def eyes_check(sid: str, c: Ctx = Depends(need("build"))):
    s = _suite(c, sid)
    if (s.config or {}).get("kind") == "photos":
        raise ApiError(400, "Photo tests are made from your own photos, so there are no scenes to draw again.", "photo_test")
    if s.status != "ready":
        raise ApiError(400, "Wait until the test is ready.", "not_ready")
    if s.locked_at:
        raise ApiError(400, "This test is locked.", "locked")
    from ..services.registry import get_key, pick_text_model

    if not get_key(c.db, c.workspace.id) or not pick_text_model(c.db, c.workspace.id):
        raise ApiError(400, "Connect Nebius AI Factory in Settings to run this check.", "no_connection")
    if c.db.execute(select(Job).where(Job.target_id == s.id, Job.kind == "eyes_check", Job.status.in_(["queued", "running"]))).scalars().first():
        raise ApiError(409, "This check is already running.", "running")
    s.eyes = {"status": "queued"}
    jobs.enqueue(c.db, c.workspace.id, "eyes_check", s.id, max_attempts=2)
    audit.record(c.db, c.workspace.id, c.user.id, "suite.eyes", f"Checked which tasks need the image in {s.name}", "suite", s.id, c.ip)
    c.db.commit()
    return get_suite(sid, c)


@router.get("/suites/{sid}/export")
def export_suite(sid: str, c: Ctx = Depends(ctx)):
    s = _suite(c, sid)
    if s.status != "ready":
        raise ApiError(400, "Wait until the test is ready.", "not_ready")
    data = SS.export_zip(c.db, s)
    fname = "".join(ch if ch.isalnum() else "-" for ch in s.name.lower()).strip("-")[:60] or "test"
    return RawResponse(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{fname}.zip"'})


# --------------------------------------------------------------------------------------
# Tasks
# --------------------------------------------------------------------------------------
def _task_out(t: Task, full: bool = False) -> dict:
    d = {"id": t.id, "code": t.code, "category": t.category, "question": t.question, "answer_type": t.answer_type, "answer": t.answer,
         "view": t.view, "condition": t.condition, "band": t.band, "difficulty": t.difficulty, "twin_kind": t.twin_kind, "twin_of": t.twin_of,
         "status": t.status, "review": t.review, "eyes": t.eyes, "image": f"/api/images/{t.image_sha}", "rules": t.rules,
         "failed_gates": [g for g, v in (t.gates or {}).items() if not v.get("ok", True)]}
    if t.view == "photo":
        d["labeled_by"] = (t.meta or {}).get("labeled_by")
    if full:
        d.update({"meta": t.meta, "evidence": t.evidence, "frame": t.frame, "tags": t.tags, "gates": t.gates, "difficulty_factors": t.difficulty_factors,
                  "local": t.local})
    return d


@router.get("/suites/{sid}/tasks")
def list_tasks(sid: str, status: str | None = None, category: str | None = None, band: str | None = None, view: str | None = None,
               condition: str | None = None, review: str | None = None, twin: str | None = None, q: str | None = None,
               offset: int = Query(0, ge=0), limit: int = Query(48, ge=1, le=200), c: Ctx = Depends(ctx)):
    s = _suite(c, sid)
    qy = select(Task).where(Task.suite_id == s.id)
    for col, val in ((Task.status, status), (Task.category, category), (Task.band, band), (Task.view, view), (Task.condition, condition), (Task.review, review)):
        if val:
            qy = qy.where(col == val)
    if twin == "any":
        qy = qy.where(Task.twin_kind.is_not(None))
    elif twin:
        qy = qy.where(Task.twin_kind == twin)
    if q:
        qy = qy.where((Task.question.ilike(f"%{q}%")) | (Task.code.ilike(f"%{q}%")))
    total = c.db.execute(select(func.count()).select_from(qy.subquery())).scalar()
    rows = c.db.execute(qy.order_by(Task.idx).offset(offset).limit(limit)).scalars().all()
    return {"total": total, "items": [_task_out(t) for t in rows]}


@router.get("/tasks/{tid}")
def get_task(tid: str, c: Ctx = Depends(ctx)):
    t = c.db.get(Task, tid)
    if t is None:
        raise ApiError(404, "Task not found.", "not_found")
    s = _suite(c, t.suite_id)
    d = _task_out(t, full=True)
    by_local = {x.local: x for x in c.db.execute(select(Task).where(Task.suite_id == s.id, Task.local == (t.twin_of or ""))).scalars()}
    partners = []
    if t.twin_of and t.twin_of in by_local:
        p = by_local[t.twin_of]
        partners.append({"id": p.id, "code": p.code, "relation": "original", "answer": p.answer, "view": p.view, "condition": p.condition})
    for p in c.db.execute(select(Task).where(Task.suite_id == s.id, Task.twin_of == t.local)).scalars():
        partners.append({"id": p.id, "code": p.code, "relation": p.twin_kind, "answer": p.answer, "view": p.view, "condition": p.condition})
    d["twins"] = partners
    d["reviews"] = [{"verdict": r.verdict, "note": r.note, "at": r.created_at, "user": r.user_id}
                    for r in c.db.execute(select(Review).where(Review.task_id == t.id).order_by(Review.created_at.desc())).scalars()]
    d["suite"] = {"id": s.id, "name": s.name, "locked": s.locked_at is not None}
    nav = c.db.execute(select(Task.id, Task.idx).where(Task.suite_id == s.id, Task.status == t.status).order_by(Task.idx)).all()
    ids = [n.id for n in nav]
    if t.id in ids:
        i = ids.index(t.id)
        d["prev"] = ids[i - 1] if i > 0 else None
        d["next"] = ids[i + 1] if i < len(ids) - 1 else None
    return d


class ReviewIn(BaseModel):
    verdict: str
    note: str = Field(default="", max_length=1000)


@router.post("/tasks/{tid}/review")
def review_task(tid: str, body: ReviewIn, c: Ctx = Depends(need("review"))):
    if body.verdict not in ("confirm", "flag"):
        raise ApiError(400, "Choose confirm or flag.", "bad_verdict")
    t = c.db.get(Task, tid)
    if t is None:
        raise ApiError(404, "Task not found.", "not_found")
    s = _suite(c, t.suite_id)
    if s.locked_at:
        raise ApiError(400, "This test is locked, so reviews are closed.", "locked")
    if body.verdict == "flag" and not body.note.strip():
        raise ApiError(400, "Say briefly what is wrong so others can check it.", "note_required", "note")
    if body.verdict == "confirm" and t.view == "photo":
        from .photos import confirm_photo_task

        confirm_photo_task(c, t)
    c.db.add(Review(task_id=t.id, user_id=c.user.id, verdict=body.verdict, note=body.note.strip()))
    t.review = "confirmed" if body.verdict == "confirm" else "flagged"
    if body.verdict == "flag":
        t.status = "quarantined"
        g = dict(t.gates)
        g["review"] = {"ok": False, "detail": "Flagged by a reviewer: " + body.note.strip()[:200]}
        t.gates = g
        audit.record(c.db, c.workspace.id, c.user.id, "task.flagged", f"Flagged {t.code} in {s.name}", "task", t.id, c.ip)
    c.db.flush()
    SS._refresh_counts(c.db, s)
    c.db.commit()
    return _task_out(t, full=True)


@router.post("/tasks/{tid}/restore")
def restore_task(tid: str, c: Ctx = Depends(need("review"))):
    t = c.db.get(Task, tid)
    if t is None:
        raise ApiError(404, "Task not found.", "not_found")
    s = _suite(c, t.suite_id)
    if s.locked_at:
        raise ApiError(400, "This test is locked.", "locked")
    g = dict(t.gates)
    g.pop("review", None)
    t.gates = g
    t.review = "unreviewed"
    if t.view == "photo":
        t.status = "pending"  # a restored photo answer needs a fresh confirmation
    else:
        t.status = "valid" if all(v.get("ok", True) for v in g.values()) else "quarantined"
    c.db.flush()
    SS._refresh_counts(c.db, s)
    c.db.commit()
    return _task_out(t, full=True)


# --------------------------------------------------------------------------------------
# Images
# --------------------------------------------------------------------------------------
@router.get("/images/{sha}")
def image(sha: str, w: int | None = None, c: Ctx = Depends(ctx)):
    b = c.db.execute(select(Blob).where(Blob.workspace_id == c.workspace.id, Blob.sha256 == sha)).scalars().first()
    if b is None:
        raise ApiError(404, "Image not found.", "not_found")
    return _serve(b, w)


def _serve(b: Blob, w: int | None):
    if w and w < b.width:
        data = storage.thumbnail(b.sha256, max(120, min(960, w)))
        mime = "image/jpeg"
    else:
        data = storage.get(b.sha256)
        mime = b.mime
    if data is None:
        raise ApiError(404, "Image not found.", "not_found")
    return RawResponse(data, media_type=mime, headers={"Cache-Control": "private, max-age=31536000, immutable", "ETag": f'"{b.sha256[:32]}"'})


@router.get("/scenes/{scene_id}")
def scene_graph(scene_id: str, c: Ctx = Depends(ctx)):
    sc = c.db.get(Scene, scene_id)
    if sc is None:
        raise ApiError(404, "Scene not found.", "not_found")
    _suite(c, sc.suite_id)
    return {"id": sc.id, "env": sc.env, "graph": sc.graph}
