"""Test suite lifecycle: generation, quality gate, integrity check, eyes-needed check, lock, re-run."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import random
import zipfile
from collections import Counter

from sqlalchemy import func, select

from ..core import storage
from ..core.db import session_scope
from ..engine import catalog as C
from ..engine import pipeline as P
from ..engine import prompts
from ..engine import validate as V
from ..engine.scoring import parse, score
from ..models import Blob, Job, Scene, Suite, Task, now
from ..providers import NebiusClient, with_retries
from . import jobs
from .registry import get_key, pick_text_model


def _blob(db, ws: str, data: bytes, mime: str, cache: dict) -> Blob:
    sha = storage.put(data)
    if sha in cache:
        return cache[sha]
    b = db.execute(select(Blob).where(Blob.workspace_id == ws, Blob.sha256 == sha)).scalars().first()
    if b is None:
        w, h = storage.dimensions(data)
        b = Blob(workspace_id=ws, sha256=sha, mime=mime, size=len(data), width=w, height=h)
        db.add(b)
        db.flush()
    cache[sha] = b
    return b


@jobs.handler("generate_suite")
def run_generate(job_id: str, suite_id: str, payload: dict) -> None:
    with session_scope() as db:
        s = db.get(Suite, suite_id)
        if s is None:
            return
        # restart from scratch on retry
        db.query(Task).filter(Task.suite_id == suite_id).delete()
        db.query(Scene).filter(Scene.suite_id == suite_id).delete()
        s.status = "generating"
        s.progress = 0.02
        s.message = "Building scenes"
        cfg, rb, seed, ws = dict(s.config), dict(s.rulebook_snapshot), s.seed, s.workspace_id
    total = int(cfg["scenes"])
    val_cache: dict = {}
    blob_cache: dict = {}
    counter = 0
    for unit in P.generate(cfg, rb, seed):
        if jobs.is_cancelled(job_id):
            return
        renders = P.render_unit(unit)
        with session_scope() as db:
            scene_rows = {}
            for key, graph in unit["scenes"].items():
                row = Scene(suite_id=suite_id, key=key, env=graph["env"], graph=graph)
                db.add(row)
                db.flush()
                scene_rows[key] = row
            blob_rows = {k: _blob(db, ws, v[0], v[1], blob_cache) for k, v in renders.items()}
            for t in unit["tasks"]:
                rk = (t["scene_key"], t["view"], t["condition"])
                data, mime, info, sha = renders[rk]
                gates = V.validate_task(t, unit["scenes"][t["scene_key"]], rb, data, sha, info, val_cache)
                counter += 1
                db.add(Task(
                    suite_id=suite_id, scene_id=scene_rows[t["scene_key"]].id, idx=counter, local=t["local"], code=f"T{counter:04d}",
                    view=t["view"], condition=t["condition"], category=t["category"], question=t["question"], answer_type=t["answer_type"],
                    answer=t["answer"], rules=t.get("rules", []), meta=t["meta"], evidence=t.get("evidence", []), frame=info["frame"],
                    tags=info["tags"], difficulty=t["difficulty"], difficulty_factors=t["difficulty_factors"], band=t["band"],
                    twin_kind=t["twin_kind"], twin_of=t["twin_of"], blob_id=blob_rows[rk].id, image_sha=sha,
                    status="valid" if all(g["ok"] for g in gates.values()) else "quarantined", gates=gates,
                ))
            s = db.get(Suite, suite_id)
            s.progress = round(0.05 + 0.8 * (unit["idx"] + 1) / total, 3)
            s.message = f"Built {unit['idx'] + 1} of {total} scenes"
    finish_quality(suite_id)


def finish_quality(suite_id: str) -> None:
    with session_scope() as db:
        s = db.get(Suite, suite_id)
        s.status = "checking"
        s.message = "Running the quality gate"
        s.progress = 0.88
        rows = db.execute(select(Task).where(Task.suite_id == suite_id).order_by(Task.idx)).scalars().all()
        tdicts = []
        for r in rows:
            tdicts.append({"local": r.local, "question": r.question, "image_sha": r.image_sha, "gates": dict(r.gates), "answer": r.answer,
                           "answer_type": r.answer_type, "category": r.category, "twin_kind": r.twin_kind, "twin_of": r.twin_of,
                           "band": r.band, "status": r.status, "_row": r})
        V.dedupe(tdicts)
        for t in tdicts:
            t["status"] = "valid" if all(g["ok"] for g in t["gates"].values()) else "quarantined"
        # a twin is only usable when its partner is valid too
        by_local = {t["local"]: t for t in tdicts}
        for t in tdicts:
            if t["twin_of"] and by_local.get(t["twin_of"], {}).get("status") != "valid":
                t["status"] = "quarantined"
                t["gates"]["twins"] = {"ok": False, "detail": "Its partner task did not pass the gate."}
        ds = V.dataset_checks(tdicts, s.config.get("difficulty_mix", {}))
        for t in tdicts:
            r = t["_row"]
            r.gates = t["gates"]
            r.status = t["status"]
        s.quality = {
            "gates": {g: {"name": V.GATES[g]["name"], "description": V.GATES[g]["description"],
                          "passed": sum(1 for t in tdicts if t["gates"].get(g, {}).get("ok", True)), "total": len(tdicts)} for g in V.TASK_GATES},
            "dataset": ds,
            "fail_reasons": [{"gate": g, "detail": d, "count": c} for (g, d), c in Counter((g, v["detail"]) for t in tdicts for g, v in t["gates"].items() if not v["ok"]).most_common(10)],
        }
        cfg, rb = s.config, s.rulebook_snapshot
    # integrity check on a deterministic sample of valid tasks
    with session_scope() as db:
        s = db.get(Suite, suite_id)
        s.message = "Running the integrity check"
        s.progress = 0.93
        valid = db.execute(select(Task, Scene).join(Scene, Scene.id == Task.scene_id).where(Task.suite_id == suite_id, Task.status == "valid").order_by(Task.idx)).all()
        rng = random.Random(s.seed)
        sample = rng.sample(valid, k=min(36, len(valid)))
        samples = []
        for t, sc in sample:
            data = storage.get(t.image_sha)
            samples.append({"task": _task_dict(t), "scene": sc.graph, "image": data, "sha": t.image_sha, "info": {"frame": t.frame, "tags": t.tags}})
    ic = V.integrity_check(samples, rb, seed=7)
    with session_scope() as db:
        s = db.get(Suite, suite_id)
        s.integrity = {k: v for k, v in ic.items()}
        valid_rows = db.execute(select(Task).where(Task.suite_id == suite_id, Task.status == "valid").order_by(Task.idx)).scalars().all()
        s.fingerprint = P.fingerprint([P.task_signature({"question": t.question, "answer": t.answer, "answer_type": t.answer_type}, t.image_sha) for t in valid_rows])
        _refresh_counts(db, s)
        s.status = "ready"
        s.progress = 1.0
        s.message = "Ready for review"


def _task_dict(t: Task) -> dict:
    return {"id": t.id, "local": t.local, "category": t.category, "question": t.question, "answer_type": t.answer_type, "answer": t.answer,
            "meta": t.meta, "rules": t.rules, "view": t.view, "condition": t.condition, "tags": t.tags}


def _refresh_counts(db, s: Suite) -> None:
    rows = db.execute(select(Task.status, Task.category, Task.band, Task.twin_kind, Task.review, Task.view, Task.condition).where(Task.suite_id == s.id)).all()
    valid = [r for r in rows if r.status == "valid"]
    s.counts = {
        "total": len(rows), "valid": len(valid), "quarantined": sum(1 for r in rows if r.status == "quarantined"),
        "pending": sum(1 for r in rows if r.status == "pending"),
        "scenes": db.execute(select(func.count()).select_from(Scene).where(Scene.suite_id == s.id, ~Scene.key.like("%t"))).scalar(),
        "by_category": dict(Counter(r.category for r in valid)), "by_band": dict(Counter(r.band for r in valid)),
        "by_view": dict(Counter(r.view for r in valid)), "by_condition": dict(Counter(r.condition for r in valid)),
        "twins": dict(Counter(r.twin_kind for r in valid if r.twin_kind and r.twin_kind != "base")),
        "reviewed": sum(1 for r in valid if r.review != "unreviewed"), "flagged": sum(1 for r in valid if r.review == "flagged"),
    }


def seal(db, s: Suite) -> None:
    """Fingerprint a photo test when it locks, from its confirmed questions, answers and photos, so reports can prove it never changed."""
    if (s.config or {}).get("kind") != "photos" or s.fingerprint:
        return
    rows = db.execute(select(Task).where(Task.suite_id == s.id, Task.status == "valid").order_by(Task.idx)).scalars().all()
    h = hashlib.sha256()
    for t in rows:
        h.update(json.dumps([t.code, t.image_sha, t.question, t.answer_type, t.answer, t.rules], sort_keys=True).encode())
    s.fingerprint = h.hexdigest()


def refresh_counts(suite_id: str) -> None:
    with session_scope() as db:
        _refresh_counts(db, db.get(Suite, suite_id))


@jobs.handler("generate_suite:failed")
def on_generate_failed(job_id: str, suite_id: str, payload: dict, error: str) -> None:
    with session_scope() as db:
        s = db.get(Suite, suite_id)
        if s:
            s.status = "failed"
            s.message = "Generation stopped unexpectedly. Try again or adjust the settings."


# --------------------------------------------------------------------------------------
# Eyes-needed check: a text-only model answers every question without the image
# --------------------------------------------------------------------------------------
@jobs.handler("eyes_check")
def run_eyes(job_id: str, suite_id: str, payload: dict) -> None:
    with session_scope() as db:
        s = db.get(Suite, suite_id)
        key = get_key(db, s.workspace_id)
        model = pick_text_model(db, s.workspace_id)
        rb = s.rulebook_snapshot
        tasks = [(_task_dict(t), t.id) for t in db.execute(select(Task).where(Task.suite_id == suite_id, Task.status == "valid")).scalars()]
        s.eyes = {"status": "running", "model": model, "done": 0, "total": len(tasks)}
    if not key or not model:
        with session_scope() as db:
            s = db.get(Suite, suite_id)
            s.eyes = {"status": "unavailable", "message": "Connect Nebius AI Factory and add a language model to run this check."}
        return
    client = NebiusClient(key)

    async def go():
        sem = asyncio.Semaphore(6)
        results = {}

        async def one(td):
            async with sem:
                pr = prompts.build_blind(td, rb)
                res = await with_retries(lambda: client.chat(model, pr["system"], pr["user"], max_tokens=200))
                results[td["id"]] = res

        await asyncio.gather(*(one(td) for td, _ in tasks))
        return results

    results = asyncio.run(go())
    by_cat: dict[str, list[bool]] = {}
    removed = 0
    with session_scope() as db:
        for td, tid in tasks:
            res = results.get(td["id"])
            if res is None or res.error:
                continue
            sc = score({**td}, parse(res.raw), {t["id"] for t in td["tags"]})
            by_cat.setdefault(td["category"], []).append(bool(sc["correct"]))
            row = db.get(Task, tid)
            binary = td["answer_type"] in ("boolean", "verdict_ids") and not (td["answer_type"] == "verdict_ids" and td["answer"]["value"])
            if sc["correct"] and not binary:
                row.eyes = "not_needed"
                row.status = "quarantined"
                g = dict(row.gates)
                g["eyes"] = {"ok": False, "detail": "A text-only model answered this correctly without the image."}
                row.gates = g
                removed += 1
            else:
                row.eyes = "needed"
        s = db.get(Suite, suite_id)
        acc = {c: round(sum(v) / len(v), 3) for c, v in by_cat.items() if v}
        allv = [x for v in by_cat.values() for x in v]
        s.eyes = {"status": "done", "model": model, "total": len(tasks), "answered": len(allv), "blind_accuracy": round(sum(allv) / len(allv), 3) if allv else None,
                  "by_category": acc, "removed": removed, "at": now().isoformat()}
        if removed:
            q = dict(s.quality or {})
            reasons = [r for r in q.get("fail_reasons", []) if r.get("gate") != "eyes"]
            reasons.append({"gate": "eyes", "detail": "A text-only model answered this correctly without the image.", "count": removed})
            q["fail_reasons"] = sorted(reasons, key=lambda r: -r["count"])
            s.quality = q
        db.flush()  # the session does not autoflush, so write the set-aside tasks before counting them
        _refresh_counts(db, s)


# --------------------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------------------
def export_zip(db, suite: Suite) -> bytes:
    buf = io.BytesIO()
    rows = db.execute(select(Task).where(Task.suite_id == suite.id, Task.status == "valid").order_by(Task.idx)).scalars().all()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        manifest = {"suite": suite.name, "fingerprint": suite.fingerprint, "seed": suite.seed, "generator_version": suite.generator_version,
                    "prompt_version": C.PROMPT_VERSION, "rulebook": suite.rulebook_snapshot, "config": suite.config, "tasks": len(rows)}
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        z.writestr("quality.json", json.dumps({"quality": suite.quality, "integrity": suite.integrity, "eyes": suite.eyes}, indent=2, default=str))
        written = set()
        lines = []
        for t in rows:
            ext = "png" if t.view == "plan" and t.condition == "clear" else "jpg"
            name = f"images/{t.image_sha[:16]}.{ext}"
            if name not in written:
                data = storage.get(t.image_sha)
                if data:
                    z.writestr(name, data)
                written.add(name)
            lines.append(json.dumps({"code": t.code, "image": name, "view": t.view, "condition": t.condition, "category": t.category,
                                     "capability": C.CATEGORIES[t.category]["capability"], "question": t.question, "answer_type": t.answer_type,
                                     "reference_answer": t.answer, "rules": t.rules, "difficulty": t.difficulty, "band": t.band,
                                     "difficulty_factors": t.difficulty_factors, "twin_kind": t.twin_kind, "twin_of": t.twin_of,
                                     "meta": t.meta, "gates": t.gates, "review": t.review}))
        z.writestr("tasks.jsonl", "\n".join(lines))
        scenes = db.execute(select(Scene).where(Scene.suite_id == suite.id)).scalars().all()
        z.writestr("scenes.json", json.dumps({sc.key: sc.graph for sc in scenes}))
    return buf.getvalue()
