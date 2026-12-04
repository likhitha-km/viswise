from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
from threading import Lock

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import get_db
from ..core.security import token_hash
from ..models import Membership, SessionToken, User, Workspace, now

COOKIE = "vs_session"

PERMISSIONS = {
    "view": {"owner", "engineer", "reviewer", "viewer"},
    "build": {"owner", "engineer"},
    "review": {"owner", "engineer", "reviewer"},
    "share": {"owner", "engineer"},
    "models": {"owner"},
    "admin": {"owner"},
}


class ApiError(HTTPException):
    def __init__(self, status: int, message: str, code: str = "error", field: str | None = None):
        super().__init__(status_code=status, detail={"code": code, "message": message, "field": field})


@dataclass
class Ctx:
    db: Session
    user: User
    workspace: Workspace
    role: str
    session: SessionToken
    ip: str | None

    def can(self, perm: str) -> bool:
        return self.role in PERMISSIONS[perm]

    def require(self, perm: str) -> None:
        if not self.can(perm):
            raise ApiError(403, "Your role does not allow this action. Ask a workspace owner.", "forbidden")


def client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None


def current_session(request: Request, db: Session = Depends(get_db)) -> tuple[SessionToken, User] | None:
    tok = request.cookies.get(COOKIE)
    if not tok:
        return None
    s = db.execute(select(SessionToken).where(SessionToken.token_hash == token_hash(tok))).scalar_one_or_none()
    if s is None or s.revoked or _aware(s.expires_at) < now():
        return None
    user = db.get(User, s.user_id)
    if user is None:
        return None
    if (now() - _aware(s.last_seen)) > timedelta(minutes=5):
        s.last_seen = now()
        db.commit()
    return s, user


def _aware(dt):
    from datetime import timezone

    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def ctx(request: Request, db: Session = Depends(get_db), sess=Depends(current_session)) -> Ctx:
    if sess is None:
        raise ApiError(401, "Please sign in to continue.", "unauthenticated")
    s, user = sess
    mem = None
    if s.workspace_id:
        mem = db.execute(select(Membership).where(Membership.user_id == user.id, Membership.workspace_id == s.workspace_id)).scalar_one_or_none()
    if mem is None:
        mem = db.execute(select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at)).scalars().first()
        if mem is None:
            raise ApiError(403, "You are not a member of any workspace.", "no_workspace")
        s.workspace_id = mem.workspace_id
        db.commit()
    ws = db.get(Workspace, mem.workspace_id)
    return Ctx(db=db, user=user, workspace=ws, role=mem.role, session=s, ip=client_ip(request))


def need(perm: str):
    def dep(c: Ctx = Depends(ctx)) -> Ctx:
        c.require(perm)
        return c
    return dep


# --------------------------------------------------------------------------------------
# Simple in-process rate limiter (per key, sliding window). Replace with a shared store when
# running several API replicas.
# --------------------------------------------------------------------------------------
class RateLimiter:
    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = Lock()

    def allow(self, key: str, limit: int, window_s: float) -> bool:
        t = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and t - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(t)
            return True


limiter = RateLimiter()


def rate_limit(name: str, limit: int, window_s: float):
    def dep(request: Request):
        key = f"{name}:{client_ip(request)}"
        if get_settings().env != "test" and not limiter.allow(key, limit, window_s):
            raise ApiError(429, "Too many attempts. Please wait a minute and try again.", "rate_limited")
    return dep
