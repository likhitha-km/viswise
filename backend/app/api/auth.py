from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import get_db
from ..core.security import PASSWORD_RULES, hash_password, new_token, password_ok, token_hash, verify_password
from ..models import Invite, Membership, SessionToken, User, Workspace, now
from ..services import audit
from ..services.registry import ensure_baselines
from .deps import current_session, COOKIE, ApiError, Ctx, _aware, client_ip, ctx, rate_limit

router = APIRouter(prefix="/api/auth", tags=["auth"])

LOCK_AFTER = 6
LOCK_MINUTES = 10


class SignupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    workspace: str = Field(default="", max_length=120)
    invite: str | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class PasswordIn(BaseModel):
    current: str
    new: str


class SwitchIn(BaseModel):
    workspace_id: str


def _start_session(db: Session, request: Request, response: Response, user: User, workspace_id: str | None) -> None:
    tok = new_token()
    s = get_settings()
    db.add(SessionToken(user_id=user.id, workspace_id=workspace_id, token_hash=token_hash(tok), expires_at=now() + timedelta(days=s.session_days),
                        ip=client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:255]))
    response.set_cookie(COOKIE, tok, max_age=s.session_days * 86400, httponly=True, samesite="lax", secure=s.cookie_secure, path="/")


def _invite(db: Session, token: str | None) -> Invite | None:
    if not token:
        return None
    inv = db.execute(select(Invite).where(Invite.token_hash == token_hash(token))).scalar_one_or_none()
    if inv is None or inv.revoked or inv.used_at or _aware(inv.expires_at) < now():
        return None
    return inv


def me_payload(db: Session, user: User, active_ws: str | None) -> dict:
    mems = db.execute(select(Membership).where(Membership.user_id == user.id)).scalars().all()
    workspaces = []
    role = None
    for m in mems:
        ws = db.get(Workspace, m.workspace_id)
        workspaces.append({"id": ws.id, "name": ws.name, "role": m.role})
        if ws.id == active_ws:
            role = m.role
    if role is None and workspaces:
        active_ws, role = workspaces[0]["id"], workspaces[0]["role"]
    from .deps import PERMISSIONS

    return {"user": {"id": user.id, "name": user.name, "email": user.email}, "workspace_id": active_ws, "role": role,
            "permissions": sorted(p for p, roles in PERMISSIONS.items() if role in roles), "workspaces": workspaces,
            "demo": bool(get_settings().demo_seed)}


@router.post("/signup", dependencies=[Depends(rate_limit("signup", 8, 600))])
def signup(body: SignupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower().strip()
    if not password_ok(body.password):
        raise ApiError(400, PASSWORD_RULES, "weak_password", "password")
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise ApiError(409, "An account with this email already exists. Sign in instead.", "exists", "email")
    inv = _invite(db, body.invite)
    if body.invite and inv is None:
        raise ApiError(400, "This invitation link has expired or was already used.", "invite_invalid")
    if inv and inv.email and inv.email.lower() != email:
        raise ApiError(400, "This invitation was sent to a different email address.", "invite_email", "email")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    if inv:
        ws_id, role = inv.workspace_id, inv.role
        inv.used_at = now()
    else:
        ws = Workspace(name=(body.workspace.strip() or f"{body.name.split()[0]}'s workspace")[:120])
        db.add(ws)
        db.flush()
        ensure_baselines(db, ws.id)
        _seed_rulebooks(db, ws.id, user.id)
        ws_id, role = ws.id, "owner"
    db.add(Membership(user_id=user.id, workspace_id=ws_id, role=role))
    audit.record(db, ws_id, user.id, "member.joined" if inv else "workspace.created", f"{user.name} joined as {role}" if inv else f"{user.name} created the workspace", ip=client_ip(request))
    _start_session(db, request, response, user, ws_id)
    db.commit()
    return me_payload(db, user, ws_id)


def _seed_rulebooks(db: Session, ws_id: str, user_id: str | None) -> None:
    from ..engine import catalog as C
    from ..models import Rulebook

    for key in ("warehouse", "dock", "production"):
        t = C.template_copy(key)
        db.add(Rulebook(workspace_id=ws_id, name=t["name"], description=t["description"], template=key, rules=t["rules"],
                        policy=dict(C.DEFAULT_POLICY), created_by=user_id))


@router.post("/login", dependencies=[Depends(rate_limit("login", 20, 300))])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower().strip()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    generic = ApiError(401, "That email and password do not match.", "bad_credentials")
    if user is None:
        verify_password(body.password, "scrypt$16384$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
        raise generic
    if user.locked_until and _aware(user.locked_until) > now():
        raise ApiError(423, "Too many failed attempts. Try again in a few minutes.", "locked")
    if not verify_password(body.password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= LOCK_AFTER:
            user.locked_until = now() + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
        db.commit()
        raise generic
    user.failed_logins = 0
    user.locked_until = None
    mem = db.execute(select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at)).scalars().first()
    ws_id = mem.workspace_id if mem else None
    audit.record(db, ws_id, user.id, "auth.signin", f"{user.name} signed in", ip=client_ip(request))
    _start_session(db, request, response, user, ws_id)
    db.commit()
    return me_payload(db, user, ws_id)


class DemoIn(BaseModel):
    role: str = "owner"


@router.post("/demo", dependencies=[Depends(rate_limit("demo", 30, 300))])
def demo(body: DemoIn, request: Request, response: Response, db: Session = Depends(get_db)):
    from ..seed import DEMO_USERS

    if not get_settings().demo_seed or body.role not in DEMO_USERS:
        raise ApiError(404, "The demo workspace is not available.", "no_demo")
    user = db.execute(select(User).where(User.email == DEMO_USERS[body.role]["email"])).scalar_one_or_none()
    if user is None:
        raise ApiError(503, "The demo workspace is still being prepared. Try again in a moment.", "demo_pending")
    mem = db.execute(select(Membership).where(Membership.user_id == user.id)).scalars().first()
    _start_session(db, request, response, user, mem.workspace_id if mem else None)
    db.commit()
    return me_payload(db, user, mem.workspace_id if mem else None)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    tok = request.cookies.get(COOKIE)
    if tok:
        s = db.execute(select(SessionToken).where(SessionToken.token_hash == token_hash(tok))).scalar_one_or_none()
        if s:
            s.revoked = True
            db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(c: Ctx = Depends(ctx)):
    return me_payload(c.db, c.user, c.workspace.id)


@router.get("/state")
def state(request: Request, db: Session = Depends(get_db), sess=Depends(current_session)):
    """Like /me, but answers 200 with signed_in false instead of 401 for visitors."""
    st = get_settings()
    site = {"live_demo": bool(st.nebius_api_key and st.demo_seed)}
    if sess is None:
        return {"signed_in": False, **site}
    try:
        c = ctx(request, db, sess)
    except ApiError:
        return {"signed_in": False, **site}
    return {"signed_in": True, **site, **me_payload(db, c.user, c.workspace.id)}


@router.post("/switch")
def switch(body: SwitchIn, c: Ctx = Depends(ctx)):
    mem = c.db.execute(select(Membership).where(Membership.user_id == c.user.id, Membership.workspace_id == body.workspace_id)).scalar_one_or_none()
    if mem is None:
        raise ApiError(404, "Workspace not found.", "not_found")
    c.session.workspace_id = body.workspace_id
    c.db.commit()
    return me_payload(c.db, c.user, body.workspace_id)


@router.post("/password")
def change_password(body: PasswordIn, c: Ctx = Depends(ctx)):
    if not verify_password(body.current, c.user.password_hash):
        raise ApiError(400, "Your current password is not correct.", "bad_password", "current")
    if not password_ok(body.new):
        raise ApiError(400, PASSWORD_RULES, "weak_password", "new")
    c.user.password_hash = hash_password(body.new)
    for s in c.db.execute(select(SessionToken).where(SessionToken.user_id == c.user.id, SessionToken.id != c.session.id)).scalars():
        s.revoked = True
    audit.record(c.db, c.workspace.id, c.user.id, "auth.password", f"{c.user.name} changed their password", ip=c.ip)
    c.db.commit()
    return {"ok": True}


@router.get("/sessions")
def sessions(c: Ctx = Depends(ctx)):
    rows = c.db.execute(select(SessionToken).where(SessionToken.user_id == c.user.id, SessionToken.revoked == False)  # noqa: E712
                        .order_by(SessionToken.last_seen.desc())).scalars().all()
    return [{"id": s.id, "current": s.id == c.session.id, "created_at": s.created_at, "last_seen": s.last_seen, "ip": s.ip,
             "device": _device(s.user_agent or "")} for s in rows if _aware(s.expires_at) > now()]


@router.delete("/sessions/{sid}")
def revoke_session(sid: str, c: Ctx = Depends(ctx)):
    s = c.db.get(SessionToken, sid)
    if s is None or s.user_id != c.user.id:
        raise ApiError(404, "Session not found.", "not_found")
    s.revoked = True
    c.db.commit()
    return {"ok": True}


def _device(ua: str) -> str:
    browser = next((b for b in ("Edg", "Chrome", "Firefox", "Safari") if b in ua), "Browser")
    os_ = next((o for o, k in (("Mac", "Macintosh"), ("Windows", "Windows"), ("Linux", "Linux"), ("iPhone", "iPhone"), ("Android", "Android")) if k in ua), "")
    return f"{'Edge' if browser == 'Edg' else browser}{' on ' + os_ if os_ else ''}"


@router.get("/invite/{token}")
def invite_info(token: str, db: Session = Depends(get_db)):
    inv = _invite(db, token)
    if inv is None:
        raise ApiError(404, "This invitation link has expired or was already used.", "invite_invalid")
    ws = db.get(Workspace, inv.workspace_id)
    return {"workspace": ws.name, "role": inv.role, "email": inv.email}


@router.post("/invite/{token}/accept")
def invite_accept(token: str, c: Ctx = Depends(ctx)):
    inv = _invite(c.db, token)
    if inv is None:
        raise ApiError(404, "This invitation link has expired or was already used.", "invite_invalid")
    if inv.email and inv.email.lower() != c.user.email:
        raise ApiError(400, "This invitation was sent to a different email address.", "invite_email")
    existing = c.db.execute(select(Membership).where(Membership.user_id == c.user.id, Membership.workspace_id == inv.workspace_id)).scalar_one_or_none()
    if not existing:
        c.db.add(Membership(user_id=c.user.id, workspace_id=inv.workspace_id, role=inv.role))
        audit.record(c.db, inv.workspace_id, c.user.id, "member.joined", f"{c.user.name} joined as {inv.role}", ip=c.ip)
    inv.used_at = now()
    c.session.workspace_id = inv.workspace_id
    c.db.commit()
    return me_payload(c.db, c.user, inv.workspace_id)
