from __future__ import annotations

import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select, text
from starlette.exceptions import HTTPException as StarletteHTTPException

from .core.config import get_settings
from .core.db import Base, SessionLocal, engine
from .models import Job, now

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("viswise")

# importing registers job handlers
from .services import evaluations as _ev  # noqa: E402,F401
from .services import jobs  # noqa: E402
from .services import suites as _su  # noqa: E402,F401

STARTED = time.time()


def init_db() -> None:
    """Create missing tables. On Postgres an advisory lock lets many processes start at once."""
    if engine.dialect.name == "postgresql":
        from sqlalchemy import text

        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(727001)"))
            try:
                Base.metadata.create_all(conn)
                conn.commit()
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(727001)"))
                conn.commit()
        return
    Base.metadata.create_all(engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    init_db()
    threads = []
    stop = threading.Event()  # one per start, so a restarted app gets working job threads again
    if s.embedded_worker:
        for i in range(2):
            t = threading.Thread(target=jobs.worker_loop, args=(stop, f"embedded-{i}"), daemon=True)
            t.start()
            threads.append(t)
    if s.demo_seed:
        from .seed import seed_demo

        threading.Thread(target=seed_demo, daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="Viswise", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and request.method in UNSAFE:
        # cookie sessions + custom header: browsers cannot send this header cross-site without a preflight we never grant
        if request.headers.get("x-viswise") != "1":
            return JSONResponse({"error": {"code": "csrf", "message": "This request was blocked for your safety. Refresh the page and try again."}}, status_code=403)
        limit = 13_000_000 if request.method == "POST" and path.startswith("/api/suites/") and path.endswith("/photos") else 2_000_000
        if int(request.headers.get("content-length") or 0) > limit:
            return JSONResponse({"error": {"code": "too_large", "message": "That request is too large."}}, status_code=413)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if not path.startswith("/api/docs"):
        resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                                "font-src 'self' data:; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if path.startswith("/api/") and "Cache-Control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail) if exc.status_code != 404 else "Not found."}
    return JSONResponse({"error": detail}, status_code=exc.status_code)


FIELD_WORDS = {"email": "Enter a valid email address.", "password": "Enter your password.", "name": "Enter a name."}


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    errs = exc.errors()
    field = None
    msg = "Some details are missing or not valid. Check the form and try again."
    if errs:
        loc = [p for p in errs[0].get("loc", []) if isinstance(p, str) and p not in ("body", "query", "path")]
        field = loc[-1] if loc else None
        if field in FIELD_WORDS:
            msg = FIELD_WORDS[field]
    return JSONResponse({"error": {"code": "invalid", "message": msg, "field": field}}, status_code=422)


@app.exception_handler(Exception)
async def crash(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"error": {"code": "server", "message": "Something went wrong on our side. Please try again."}}, status_code=500)


@app.get("/api/health")
def health():
    db_ok = True
    stale = 0
    try:
        with SessionLocal() as db:
            db.execute(text("select 1"))
            stale = db.execute(select(func.count()).select_from(Job).where(Job.status == "queued")).scalar()
    except Exception:
        db_ok = False
    return JSONResponse({"status": "ok" if db_ok else "degraded", "database": db_ok, "queued_jobs": stale, "uptime_s": int(time.time() - STARTED),
                         "time": now().isoformat()}, status_code=200 if db_ok else 503)


from .api import auth, endpoints, help, library, photos, reports, runs, workspace  # noqa: E402

for r in (auth.router, workspace.router, library.router, photos.router, runs.router, reports.router, help.router, endpoints.router):
    app.include_router(r)


# --------------------------------------------------------------------------------------
# Single-page app
# --------------------------------------------------------------------------------------
@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    dist = get_settings().frontend_dist
    if full_path.startswith("api/"):
        return JSONResponse({"error": {"code": "not_found", "message": "Not found."}}, status_code=404)
    target = (dist / full_path).resolve()
    if full_path and target.is_file() and dist.resolve() in target.parents:
        headers = {"Cache-Control": "public, max-age=31536000, immutable"} if "/assets/" in f"/{full_path}" else {}
        return FileResponse(target, headers=headers)
    index = dist / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"message": "The interface has not been built yet. Run the frontend build."}, status_code=503)
