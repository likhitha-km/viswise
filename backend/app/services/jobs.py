"""Durable job queue on the database: atomic claiming, heartbeats, stale-job recovery, retries.

Workers are stateless. Run any number of them (embedded threads or separate processes).
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import traceback
from datetime import timedelta

from sqlalchemy import select, update

from ..core.db import session_scope
from ..models import Job, now

log = logging.getLogger("viswise.jobs")
HANDLERS: dict = {}
STALE_AFTER = timedelta(minutes=3)


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def enqueue(db, workspace_id: str, kind: str, target_id: str, payload: dict | None = None, max_attempts: int = 3) -> Job:
    job = Job(workspace_id=workspace_id, kind=kind, target_id=target_id, payload=payload or {}, max_attempts=max_attempts)
    db.add(job)
    db.flush()
    return job


def cancel_for(db, target_id: str) -> None:
    db.execute(update(Job).where(Job.target_id == target_id, Job.status.in_(["queued", "running"])).values(status="cancelled", finished_at=now()))


def is_cancelled(job_id: str) -> bool:
    with session_scope() as db:
        j = db.get(Job, job_id)
        return j is None or j.status == "cancelled"


def heartbeat(job_id: str) -> None:
    with session_scope() as db:
        db.execute(update(Job).where(Job.id == job_id, Job.status == "running").values(heartbeat_at=now()))


def _claim(worker_id: str) -> str | None:
    with session_scope() as db:
        cand = db.execute(select(Job.id).where(Job.status == "queued", Job.run_after <= now()).order_by(Job.created_at).limit(5)).scalars().all()
        for jid in cand:
            res = db.execute(update(Job).where(Job.id == jid, Job.status == "queued")
                             .values(status="running", locked_by=worker_id, heartbeat_at=now(), attempts=Job.attempts + 1))
            if res.rowcount == 1:
                return jid
    return None


def reap_stale() -> int:
    cutoff = now() - STALE_AFTER
    given_up = []
    with session_scope() as db:
        stale = db.execute(select(Job).where(Job.status == "running", Job.heartbeat_at < cutoff)).scalars().all()
        for j in stale:
            if j.attempts >= j.max_attempts:
                j.status = "failed"
                j.error = "Stopped responding too many times."
                j.finished_at = now()
                given_up.append((j.id, j.kind, j.target_id, dict(j.payload)))
            else:
                j.status = "queued"
                j.locked_by = None
                j.run_after = now()
        count = len(stale)
    for jid, kind, target, payload in given_up:  # let the owner of the work show it as stopped, so it can be resumed
        on_fail = HANDLERS.get(kind + ":failed")
        if on_fail:
            try:
                on_fail(jid, target, payload, "Stopped responding too many times.")
            except Exception:  # pragma: no cover
                log.exception("failure hook failed")
    return count


def run_one(worker_id: str) -> bool:
    jid = _claim(worker_id)
    if not jid:
        return False
    with session_scope() as db:
        job = db.get(Job, jid)
        kind, target, payload, attempts, max_attempts, ws = job.kind, job.target_id, dict(job.payload), job.attempts, job.max_attempts, job.workspace_id
    fn = HANDLERS.get(kind)
    stop = threading.Event()

    def beat():
        while not stop.wait(20):
            try:
                heartbeat(jid)
            except Exception:  # pragma: no cover
                pass

    t = threading.Thread(target=beat, daemon=True)
    t.start()
    try:
        if fn is None:
            raise RuntimeError(f"No handler for {kind}")
        fn(jid, target, payload)
        with session_scope() as db:
            j = db.get(Job, jid)
            if j and j.status == "running":
                j.status = "done"
                j.finished_at = now()
    except Exception as e:  # noqa: BLE001
        log.error("job %s (%s) failed: %s", jid, kind, traceback.format_exc())
        with session_scope() as db:
            j = db.get(Job, jid)
            if j and j.status == "running":
                if attempts < max_attempts:
                    j.status = "queued"
                    j.run_after = now() + timedelta(seconds=10 * attempts)
                else:
                    j.status = "failed"
                    j.finished_at = now()
                j.error = str(e)[:2000]
        if attempts >= max_attempts:
            on_fail = HANDLERS.get(kind + ":failed")
            if on_fail:
                try:
                    on_fail(jid, target, payload, str(e))
                except Exception:  # pragma: no cover
                    log.exception("failure hook failed")
    finally:
        stop.set()
    return True


def worker_loop(stop_event: threading.Event, name: str | None = None) -> None:
    worker_id = name or f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"
    last_reap = 0.0
    while not stop_event.is_set():
        try:
            if time.time() - last_reap > 30:
                reap_stale()
                last_reap = time.time()
            if not run_one(worker_id):
                stop_event.wait(0.8)
        except Exception:  # pragma: no cover - keep the worker alive
            log.exception("worker loop error")
            stop_event.wait(2)
