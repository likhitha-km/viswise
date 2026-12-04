"""Demo workspace: one account per role, ready-made rulebooks, a built test, a reference run and a report."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .core.config import get_settings
from .core.db import session_scope
from .core.security import hash_password, new_token
from .engine import catalog as C
from .models import Evaluation, Job, Membership, ModelEntry, Report, Rulebook, Suite, User, Workspace, now
from .services import audit, registry
from .services.evaluations import estimate_cost

log = logging.getLogger("viswise.seed")

DEMO_USERS = {
    "owner": {"email": "owner@demo.viswise.local", "name": "Maya Okafor"},
    "engineer": {"email": "engineer@demo.viswise.local", "name": "Daniel Reyes"},
    "reviewer": {"email": "reviewer@demo.viswise.local", "name": "Priya Nair"},
    "viewer": {"email": "viewer@demo.viswise.local", "name": "Tom Lindqvist"},
}
PREFERRED_VISION = ["Qwen/Qwen3.8-27B", "MiniMaxAI/MiniMax-M3.1-Flash", "thinkingmachines/Inkling-2-Small", "nvidia/Nemotron-3.5-Super-VL", "Qwen/Qwen2.5-VL-72B-Instruct", "google/gemma-3-27b-it", "Qwen/Qwen2-VL-72B-Instruct", "mistralai/Mistral-Small-3.1-24B-Instruct-2503",
                    "nvidia/Nemotron-Nano-V2-12b", "moonshotai/Kimi-VL-A3B-Instruct", "Qwen/Qwen2.5-VL-7B-Instruct"]


def _run_job(ws_id: str, kind: str, target: str, fn) -> None:
    with session_scope() as db:
        j = Job(workspace_id=ws_id, kind=kind, target_id=target, status="running", locked_by="seed", heartbeat_at=now(), attempts=1)
        db.add(j)
        db.flush()
        jid = j.id
    try:
        fn(jid, target, {})
        status = "done"
    except Exception:
        log.exception("seed step %s failed", kind)
        status = "failed"
    with session_scope() as db:
        j = db.get(Job, jid)
        j.status = status
        j.finished_at = now()


def seed_demo() -> None:
    from .services.evaluations import run_evaluation
    from .services.suites import run_generate

    try:
        with session_scope() as db:
            if db.execute(select(User).where(User.email == DEMO_USERS["owner"]["email"])).scalar_one_or_none():
                return
            ws = Workspace(name="Riverside Distribution", spend_limit_usd=10.0)
            db.add(ws)
            db.flush()
            users = {}
            for role, spec in DEMO_USERS.items():
                u = User(email=spec["email"], name=spec["name"], password_hash=hash_password(new_token()))
                db.add(u)
                db.flush()
                db.add(Membership(user_id=u.id, workspace_id=ws.id, role=role))
                users[role] = u.id
            registry.ensure_baselines(db, ws.id)
            rbs = {}
            for key in ("warehouse", "dock", "production"):
                t = C.template_copy(key)
                rb = Rulebook(workspace_id=ws.id, name=t["name"], description=t["description"], template=key, rules=t["rules"],
                              policy=dict(C.DEFAULT_POLICY), created_by=users["owner"])
                db.add(rb)
                db.flush()
                rbs[key] = rb
            audit.record(db, ws.id, users["owner"], "workspace.created", "Maya Okafor created the workspace")
            rb = rbs["warehouse"]
            cfg = dict(C.DEFAULT_SUITE_CONFIG)
            cfg.update({"scenes": 30, "environments": ["warehouse"]})
            suite = Suite(workspace_id=ws.id, name="Aisle camera acceptance", rulebook_id=rb.id,
                          rulebook_snapshot={"id": rb.id, "name": rb.name, "version": rb.version, "rules": rb.rules, "policy": rb.policy, "template": rb.template},
                          config=cfg, seed=20260412, generator_version=C.GENERATOR_VERSION, created_by=users["engineer"], message="Waiting to start")
            db.add(suite)
            db.flush()
            audit.record(db, ws.id, users["engineer"], "suite.created", f"Started building test {suite.name}", "suite", suite.id)
            drb = rbs["dock"]
            dcfg = dict(C.DEFAULT_SUITE_CONFIG)
            dcfg.update({"scenes": 14, "environments": ["dock"]})
            dock = Suite(workspace_id=ws.id, name="Loading dock pilot", rulebook_id=drb.id,
                         rulebook_snapshot={"id": drb.id, "name": drb.name, "version": drb.version, "rules": drb.rules, "policy": drb.policy, "template": drb.template},
                         config=dcfg, seed=20260519, generator_version=C.GENERATOR_VERSION, created_by=users["engineer"], message="Waiting to start")
            db.add(dock)
            db.flush()
            audit.record(db, ws.id, users["engineer"], "suite.created", f"Started building test {dock.name}", "suite", dock.id)
            ws_id, suite_id, eng, dock_id = ws.id, suite.id, users["engineer"], dock.id
    except IntegrityError:
        return  # another process is seeding
    log.info("seeding demo workspace")
    _run_job(ws_id, "generate_suite", suite_id, run_generate)
    _run_job(ws_id, "generate_suite", dock_id, run_generate)
    live = []
    with session_scope() as db:
        key = registry.get_key(db, ws_id)
        if key and get_settings().demo_live:
            res = registry.discover(db, ws_id)
            log.info("demo discovery: %s", res.get("message"))
    if key and get_settings().demo_live:
        with session_scope() as db:
            avail = {m.model_id: m for m in db.execute(select(ModelEntry).where(ModelEntry.workspace_id == ws_id, ModelEntry.provider == "nebius",
                                                                                 ModelEntry.kind == "vision")).scalars()}
            order = [m for m in PREFERRED_VISION if m in avail] + [m for m in avail if m not in PREFERRED_VISION]
            for mid in order:
                r = registry.check(db, avail[mid])
                if not r["ok"]:
                    avail[mid].enabled = False
                elif len(live) < get_settings().demo_live_models:
                    live.append(avail[mid].id)
            tx = db.execute(select(ModelEntry).where(ModelEntry.workspace_id == ws_id, ModelEntry.model_id == "text_only")).scalar_one()
            if registry.check(db, tx)["ok"]:
                live.append(tx.id)
    with session_scope() as db:
        s = db.get(Suite, suite_id)
        if s.status != "ready":
            return
        s.locked_at = now()
        s.locked_by = eng
        base = [m.id for m in db.execute(select(ModelEntry).where(ModelEntry.workspace_id == ws_id, ModelEntry.provider == "baseline",
                                                                 ModelEntry.model_id.in_(["random", "always_safe"]))).scalars()]
        ev = Evaluation(workspace_id=ws_id, suite_id=suite_id, name="Reference run" if not live else "Vision models on aisle cameras",
                        model_ids=live + base, settings={"temperature": 0.0, "concurrency": 6, "thinking": True, "auto_report": True}, total=0, prompt_version=C.PROMPT_VERSION, created_by=eng)
        ev.estimate_usd = estimate_cost([db.get(ModelEntry, i) for i in live + base], (s.counts or {}).get("valid", 0))
        db.add(ev)
        db.flush()
        eid = ev.id
        audit.record(db, ws_id, eng, "evaluation.started", f"Started {ev.name}", "evaluation", eid)
    _run_job(ws_id, "evaluate", eid, run_evaluation)
    log.info("demo workspace ready")


def make_report(eval_id: str) -> None:
    """Create the demo's readiness report once its evaluation has finished (also after a restart)."""
    with session_scope() as db:
        ev = db.get(Evaluation, eval_id)
        if ev is None or ev.status != "completed" or db.execute(select(Report.id).where(Report.evaluation_id == eval_id)).first():
            return
        from .api.reports import _examples, narrative

        ws_id, eng, suite_id, eid = ev.workspace_id, ev.created_by, ev.suite_id, ev.id
        s = db.get(Suite, suite_id)
        snap = {"summary": ev.summary, "examples": _examples(db, ev),
                "suite": {"name": s.name, "kind": (s.config or {}).get("kind", "generated"), "fingerprint": s.fingerprint, "seed": s.seed, "generator_version": s.generator_version, "counts": s.counts,
                          "integrity": {k: v for k, v in (s.integrity or {}).items() if k != "results"}, "quality": s.quality, "eyes": s.eyes,
                          "rulebook": {k: s.rulebook_snapshot.get(k) for k in ("name", "version", "rules", "policy")},
                          "statements": {k: C.rule_statement(k, v["params"]) for k, v in s.rulebook_snapshot["rules"].items() if v.get("enabled")}},
                "evaluation": {"name": ev.name, "finished_at": str(ev.finished_at), "prompt_version": ev.prompt_version, "settings": ev.settings,
                               "cost_usd": ev.cost_usd, "kind": ev.kind}}
        rep = Report(workspace_id=ws_id, evaluation_id=eid, title=f"Readiness report · {ev.name}", snapshot=snap, narrative=narrative(ev.summary, s), created_by=eng)
        db.add(rep)
        db.flush()
        audit.record(db, ws_id, eng, "report.created", f"Created report {rep.title}", "report", rep.id)
    log.info("demo report ready")
