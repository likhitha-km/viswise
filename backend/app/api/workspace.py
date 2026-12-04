from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select

from ..core.config import get_settings
from ..core.security import new_token, token_hash
from ..engine import catalog as C
from ..engine import validate as V
from ..models import ROLES, AuditLog, Evaluation, Invite, Job, Membership, ModelEntry, Report, Rulebook, Suite, User, now
from ..services import audit
from ..services import registry
from .deps import ApiError, Ctx, _aware, ctx, need

router = APIRouter(prefix="/api", tags=["workspace"])

ROLE_INFO = {
    "owner": {"name": "Owner", "description": "Full control, including members, the model connection and spending."},
    "engineer": {"name": "Engineer", "description": "Builds rulebooks and tests, runs evaluations and shares reports."},
    "reviewer": {"name": "Reviewer", "description": "Checks generated tasks and takes the inspector test. Cannot spend."},
    "viewer": {"name": "Viewer", "description": "Reads results and reports."},
}


@router.get("/catalog")
def catalog():
    return {
        "rules": {k: {kk: vv for kk, vv in v.items()} for k, v in C.RULES.items()},
        "rule_order": C.RULE_ORDER,
        "templates": {k: {"key": k, "name": v["name"], "description": v["description"], "environments": v["environments"]} for k, v in C.TEMPLATES.items()},
        "policy_fields": C.POLICY_FIELDS, "default_policy": C.DEFAULT_POLICY,
        "environments": C.ENVIRONMENTS, "views": C.VIEWS, "conditions": C.CONDITIONS, "bands": C.BANDS, "band_names": C.BAND_NAMES,
        "categories": C.CATEGORIES, "capabilities": C.CAPABILITIES, "twin_kinds": C.TWIN_KINDS, "failures": C.FAILURES,
        "gates": V.GATES, "default_suite": C.DEFAULT_SUITE_CONFIG, "roles": ROLE_INFO,
        "limits": {"max_scenes": get_settings().max_suite_scenes},
    }


# --------------------------------------------------------------------------------------
# Workspace
# --------------------------------------------------------------------------------------
class WorkspaceIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    spend_limit_usd: float | None = Field(default=None, ge=0, le=100000)


@router.get("/workspace")
def get_workspace(c: Ctx = Depends(ctx)):
    ws = c.workspace
    return {"id": ws.id, "name": ws.name, "spend_limit_usd": ws.spend_limit_usd, "spent_usd": round(ws.spent_usd, 4),
            "connection": registry.key_status(c.db, ws.id), "role": c.role}


@router.patch("/workspace")
def update_workspace(body: WorkspaceIn, c: Ctx = Depends(need("admin"))):
    ws = c.workspace
    if body.name is not None:
        ws.name = body.name.strip()
    if body.spend_limit_usd is not None:
        audit.record(c.db, ws.id, c.user.id, "workspace.spend_limit", f"Spending limit set to ${body.spend_limit_usd:,.2f}", ip=c.ip)
        ws.spend_limit_usd = body.spend_limit_usd
    c.db.commit()
    return get_workspace(c)


class KeyIn(BaseModel):
    key: str = Field(min_length=8, max_length=500)


@router.put("/workspace/connection")
def set_connection(body: KeyIn, c: Ctx = Depends(need("models"))):
    registry.set_key(c.db, c.workspace.id, c.user.id, body.key.strip())
    c.db.flush()
    res = registry.discover(c.db, c.workspace.id)
    if not res["ok"]:
        c.db.rollback()
        raise ApiError(400, res["message"], "connection_failed", "key")
    audit.record(c.db, c.workspace.id, c.user.id, "connection.updated", "Connected Nebius AI Factory", ip=c.ip)
    c.db.commit()
    return {"connection": registry.key_status(c.db, c.workspace.id), "message": res["message"]}


@router.delete("/workspace/connection")
def remove_connection(c: Ctx = Depends(need("models"))):
    registry.remove_key(c.db, c.workspace.id)
    audit.record(c.db, c.workspace.id, c.user.id, "connection.removed", "Disconnected Nebius AI Factory", ip=c.ip)
    c.db.commit()
    return {"connection": registry.key_status(c.db, c.workspace.id)}


# --------------------------------------------------------------------------------------
# Members and invitations
# --------------------------------------------------------------------------------------
@router.get("/members")
def members(c: Ctx = Depends(ctx)):
    rows = c.db.execute(select(Membership, User).join(User, User.id == Membership.user_id).where(Membership.workspace_id == c.workspace.id)
                        .order_by(Membership.created_at)).all()
    out = {"members": [{"id": m.id, "user_id": u.id, "name": u.name, "email": u.email, "role": m.role, "joined": m.created_at, "you": u.id == c.user.id}
                       for m, u in rows]}
    if c.can("admin"):
        invs = c.db.execute(select(Invite).where(Invite.workspace_id == c.workspace.id, Invite.used_at.is_(None), Invite.revoked == False)  # noqa: E712
                            .order_by(Invite.created_at.desc())).scalars().all()
        out["invites"] = [{"id": i.id, "email": i.email, "role": i.role, "expires_at": i.expires_at} for i in invs if _aware(i.expires_at) > now()]
    return out


class RoleIn(BaseModel):
    role: str


def _owners(c: Ctx) -> int:
    return c.db.execute(select(func.count()).select_from(Membership).where(Membership.workspace_id == c.workspace.id, Membership.role == "owner")).scalar()


@router.patch("/members/{mid}")
def change_role(mid: str, body: RoleIn, c: Ctx = Depends(need("admin"))):
    if body.role not in ROLES:
        raise ApiError(400, "Choose a valid role.", "bad_role", "role")
    m = c.db.get(Membership, mid)
    if m is None or m.workspace_id != c.workspace.id:
        raise ApiError(404, "Member not found.", "not_found")
    if m.role == "owner" and body.role != "owner" and _owners(c) <= 1:
        raise ApiError(400, "A workspace needs at least one owner.", "last_owner")
    u = c.db.get(User, m.user_id)
    audit.record(c.db, c.workspace.id, c.user.id, "member.role", f"{u.name} is now {ROLE_INFO[body.role]['name']}", "member", m.id, c.ip)
    m.role = body.role
    c.db.commit()
    return {"ok": True}


@router.delete("/members/{mid}")
def remove_member(mid: str, c: Ctx = Depends(need("admin"))):
    m = c.db.get(Membership, mid)
    if m is None or m.workspace_id != c.workspace.id:
        raise ApiError(404, "Member not found.", "not_found")
    if m.role == "owner" and _owners(c) <= 1:
        raise ApiError(400, "A workspace needs at least one owner.", "last_owner")
    u = c.db.get(User, m.user_id)
    audit.record(c.db, c.workspace.id, c.user.id, "member.removed", f"{u.name} was removed", "member", m.id, c.ip)
    c.db.delete(m)
    c.db.commit()
    return {"ok": True}


class InviteIn(BaseModel):
    email: EmailStr | None = None
    role: str = "engineer"


@router.post("/invites")
def create_invite(body: InviteIn, c: Ctx = Depends(need("admin"))):
    if body.role not in ROLES:
        raise ApiError(400, "Choose a valid role.", "bad_role", "role")
    tok = new_token(24)
    inv = Invite(workspace_id=c.workspace.id, role=body.role, email=(body.email or None) and body.email.lower(), token_hash=token_hash(tok),
                 created_by=c.user.id, expires_at=now() + timedelta(days=7))
    c.db.add(inv)
    audit.record(c.db, c.workspace.id, c.user.id, "member.invited", f"Invited {body.email or 'a new member'} as {ROLE_INFO[body.role]['name']}", ip=c.ip)
    c.db.commit()
    return {"id": inv.id, "link": f"{get_settings().public_base_url.rstrip('/')}/invite/{tok}", "path": f"/invite/{tok}", "expires_at": inv.expires_at}


@router.delete("/invites/{iid}")
def revoke_invite(iid: str, c: Ctx = Depends(need("admin"))):
    inv = c.db.get(Invite, iid)
    if inv is None or inv.workspace_id != c.workspace.id:
        raise ApiError(404, "Invitation not found.", "not_found")
    inv.revoked = True
    c.db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------------------
# Activity and overview
# --------------------------------------------------------------------------------------
@router.get("/activity")
def activity(limit: int = 50, before: str | None = None, c: Ctx = Depends(ctx)):
    limit = max(1, min(200, limit))
    q = select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id).where(AuditLog.workspace_id == c.workspace.id)
    if before:
        ref = c.db.get(AuditLog, before)
        if ref:
            q = q.where(AuditLog.created_at < ref.created_at)
    rows = c.db.execute(q.order_by(AuditLog.created_at.desc()).limit(limit + 1)).all()
    items = [{"id": a.id, "action": a.action, "summary": a.summary, "user": n, "target_type": a.target_type, "target_id": a.target_id,
              "at": a.created_at} for a, n in rows[:limit]]
    return {"items": items, "next": items[-1]["id"] if len(rows) > limit else None}


@router.get("/overview")
def overview(c: Ctx = Depends(ctx)):
    ws = c.workspace.id
    db = c.db
    suites = db.execute(select(Suite).where(Suite.workspace_id == ws).order_by(Suite.created_at.desc()).limit(5)).scalars().all()
    evals = db.execute(select(Evaluation).where(Evaluation.workspace_id == ws).order_by(Evaluation.created_at.desc()).limit(6)).scalars().all()
    n_models = db.execute(select(func.count()).select_from(ModelEntry).where(ModelEntry.workspace_id == ws, ModelEntry.provider.notin_(["baseline", "human"]),
                                                                               ModelEntry.status == "ready")).scalar()
    # latest verdict per model, preferring a run where it answered enough tasks to judge (10 or more)
    picks: dict = {}
    for ev in db.execute(select(Evaluation).where(Evaluation.workspace_id == ws, Evaluation.status == "completed", Evaluation.kind != "inspector")
                         .order_by(Evaluation.finished_at.desc()).limit(30)).scalars():
        for m in (ev.summary or {}).get("models", []):
            if m["provider"] in ("baseline", "human"):
                continue
            row = {"model": m["name"], "provider": m["provider"], "verdict": m["readiness"]["verdict"], "acc": m["acc"], "recall": m["recall"],
                   "false_alarm_rate": m.get("false_alarm_rate"), "n": m.get("n", 0), "evaluation_id": ev.id, "evaluation": ev.name}
            have = picks.get(m["model_id"])
            if have is None or (have["n"] < 10 <= row["n"]):
                picks[m["model_id"]] = row
    verdicts = list(picks.values())
    running = db.execute(select(func.count()).select_from(Job).where(Job.workspace_id == ws, Job.status.in_(["queued", "running"]))).scalar()
    return {
        "counts": {
            "rulebooks": db.execute(select(func.count()).select_from(Rulebook).where(Rulebook.workspace_id == ws, Rulebook.archived == False)).scalar(),  # noqa: E712
            "suites": db.execute(select(func.count()).select_from(Suite).where(Suite.workspace_id == ws)).scalar(),
            "evaluations": db.execute(select(func.count()).select_from(Evaluation).where(Evaluation.workspace_id == ws)).scalar(),
            "reports": db.execute(select(func.count()).select_from(Report).where(Report.workspace_id == ws)).scalar(),
            "models": n_models, "running": running,
        },
        "connection": registry.key_status(db, ws),
        "spend": {"spent": round(c.workspace.spent_usd, 4), "limit": c.workspace.spend_limit_usd},
        "suites": [{"id": s.id, "name": s.name, "status": s.status, "progress": s.progress, "valid": (s.counts or {}).get("valid", 0), "created_at": s.created_at} for s in suites],
        "evaluations": [{"id": e.id, "name": e.name, "status": e.status, "done": e.done, "total": e.total, "kind": e.kind, "created_at": e.created_at} for e in evals],
        "verdicts": verdicts[:6],
    }
