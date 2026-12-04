"""Quality gate: ten checks that every task must pass, plus the integrity check (mutation testing)."""
from __future__ import annotations

import copy
import hashlib
import io
import math
import random
import re

from PIL import Image
from shapely.geometry import Point, box

from . import geometry as G
from . import questions as Q
from . import render as RR
from . import rules as R
from .catalog import BANDS

GATES = {
    "scene": {"name": "Scene integrity", "description": "Every object sits inside the floor, nothing overlaps a solid object, and every label is unique."},
    "render": {"name": "Image matches the scene", "description": "The image is re-drawn from the scene and compared, and pixel probes confirm each person and object looks the way the answer assumes."},
    "labels": {"name": "Labels readable", "description": "Every label needed for the question is visible, inside the image and not covered by another label."},
    "answerable": {"name": "Answer re-derived", "description": "The reference answer is computed again from the scene and must match exactly."},
    "margin": {"name": "No knife-edge cases", "description": "No measured distance sits so close to a limit that a fair inspector could disagree."},
    "unique": {"name": "No duplicates", "description": "No two tasks share the same question on the same image."},
    "balance": {"name": "Balanced answers", "description": "Yes and no answers are balanced in every question type, so guessing does not pay."},
    "twins": {"name": "Twins behave", "description": "Threshold twins flip the answer; condition and depiction twins keep it."},
    "difficulty": {"name": "Difficulty mix", "description": "The spread of easy to expert tasks matches what was requested."},
    "eyes": {"name": "Needs the image", "description": "Tasks a text-only model can answer without seeing the image are removed."},
}
TASK_GATES = ["scene", "render", "labels", "answerable", "margin", "unique"]


def _ok(detail: str = "") -> dict:
    return {"ok": True, "detail": detail}


def _bad(detail: str) -> dict:
    return {"ok": False, "detail": detail}


def scene_ids(scene: dict) -> set[str]:
    ids = set()
    for key in ("workers", "forklifts", "pallets", "spills", "extinguishers", "exits"):
        ids |= {e["id"] for e in scene[key]}
    return ids


def check_scene(scene: dict) -> dict:
    floor = box(0, 0, scene["w"], scene["h"])
    ids = []
    for key in ("workers", "forklifts", "pallets", "spills", "extinguishers", "exits"):
        ids += [e["id"] for e in scene[key]]
    if len(ids) != len(set(ids)):
        return _bad("Two objects share a label.")
    racks = [G.rect(r) for r in scene["racks"]]
    for w in scene["workers"]:
        p = Point(w["x"], w["y"])
        if not floor.contains(p):
            return _bad(f"{w['id']} is outside the floor.")
        if any(r.contains(p) for r in racks) or any(G.rect(pl).contains(p) for pl in scene["pallets"]):
            return _bad(f"{w['id']} stands inside a solid object.")
    for f in scene["forklifts"]:
        if not floor.buffer(0.01).contains(G.forklift_footprint(f)):
            return _bad(f"{f['id']} is outside the floor.")
    for p in scene["pallets"]:
        if any(G.rect(p).intersection(r).area > 0.05 for r in racks):
            return _bad(f"{p['id']} overlaps a rack.")
    return _ok(f"{len(ids)} labelled objects checked.")


def check_render(scene: dict, view: str, cond: str, image: bytes, stored_sha: str, cache: dict) -> dict:
    if hashlib.sha256(image).hexdigest() != stored_sha:
        return _bad("Stored image is damaged.")
    try:
        Image.open(io.BytesIO(image)).verify()
    except Exception:
        return _bad("Stored image cannot be opened.")
    key = (hashlib.sha256(repr(sorted(scene.items())).encode()).hexdigest(), view, cond)
    if key not in cache:
        data, _mime, info, clean = RR.render(scene, view, cond, probe_image=True)
        probes = RR.probe(scene, view, clean)
        cache[key] = (hashlib.sha256(data).hexdigest(), probes, info)
    sha, probes, _info = cache[key]
    if sha != stored_sha:
        return _bad("Image does not match the scene it claims to show.")
    bad = [p for p in probes if not p["ok"]]
    if bad:
        return _bad(f"Pixel probe disagreed for {bad[0]['entity']} ({bad[0]['check']}).")
    return _ok(f"{len(probes)} pixel probes agree.")


def check_labels(task: dict, info: dict) -> dict:
    tags = {t["id"]: t for t in info.get("tags", [])}
    fr = info["frame"]
    need = set(task["meta"].get("subjects", [])) | set(re.findall(r"\b[WFPSXE]\d+\b", task["question"]))
    boxes = list(tags.values())
    for tid in need:
        t = tags.get(tid)
        if t is None:
            return _bad(f"Label {tid} is missing from the image.")
        b = t["box"]
        if b[0] < 0 or b[1] < 0 or b[2] > fr["width"] or b[3] > fr["height"]:
            return _bad(f"Label {tid} is cut off.")
        for o in boxes:
            if o["id"] == tid:
                continue
            ob = o["box"]
            if not (b[2] <= ob[0] or b[0] >= ob[2] or b[3] <= ob[1] or b[1] >= ob[3]):
                return _bad(f"Label {tid} is covered by {o['id']}.")
    return _ok(f"{len(need)} labels readable.")


def recompute(task: dict, scene: dict, rulebook: dict) -> dict | None:
    """Re-derive the reference answer from the scene, following the task's own metadata."""
    ctx = Q.Context(scene, rulebook)
    m = task["meta"]
    cat = task["category"]
    ws = scene["workers"]
    if cat == "detection":
        return {"value": bool(ctx.by_rule(m["hazard"]))}
    if cat == "counting":
        k = m.get("kind")
        if k == "hat":
            return {"value": sum(1 for w in ws if not w["hat"])}
        if k == "vest":
            return {"value": sum(1 for w in ws if not w["vest"])}
        return {"value": sum(1 for f in scene["forklifts"] if f["moving"])}
    if cat == "ppe":
        k = m.get("kind")
        if k == "hat":
            ids = [w["id"] for w in ws if not w["hat"]]
        elif k == "vest":
            ids = [w["id"] for w in ws if not w["vest"]]
        else:
            ids = [w["id"] for w in ws if not (w["hat"] and w["vest"])]
        return {"value": Q._ids(ids)}
    if cat == "relation":
        f = next((x for x in scene["forklifts"] if x["id"] == m.get("forklift")), None)
        if f is None or len(ws) < 2:
            return None
        fp = G.forklift_footprint(f)
        ds = sorted(((fp.distance(G.worker_point(w)), w["id"]) for w in ws))
        if ds[1][0] - ds[0][0] < 1.2:
            return None
        return {"value": ds[0][1]}
    if cat == "measurement":
        a = Q._center(scene, m.get("worker", ""))
        b = None
        for key in ("forklifts", "exits", "extinguishers"):
            for e in scene[key]:
                if e["id"] == m.get("target"):
                    b = (e["x"], e["y"])
        if a is None or b is None:
            return None
        d = G.dist(a, b)
        return {"value": round(d, 2), "tolerance": max(1.0, round(0.2 * d, 2))}
    if cat == "rule":
        vs = ctx.by_rule(m["hazard"])
        return {"value": bool(vs), "ids": Q._ids([v["id"] for v in vs])}
    if cat == "route":
        r = ctx.egress.get(m.get("worker"))
        if not r:
            return None
        finite = sorted((v["distance"], eid) for eid, v in r["routes"].items() if math.isfinite(v["distance"]))
        if len(finite) < 2 or finite[1][0] - finite[0][0] < 2.0:
            return None
        return {"value": finite[0][1]}
    if cat == "triage":
        t = Q.q_triage(ctx, random.Random(0))
        return t["answer"] if t else None
    if cat == "audit":
        return {"value": [list(p) for p in sorted({(v["rule"], v["id"]) for v in ctx.violations})]}
    return None


def check_answerable(task: dict, scene: dict, rulebook: dict) -> dict:
    if "{" in task["question"] or "}" in task["question"]:
        return _bad("Question text has an unfilled placeholder.")
    ids = scene_ids(scene)
    refs = set(re.findall(r"\b[WFPSXE]\d+\b", task["question"]))
    missing = refs - ids
    if missing:
        return _bad(f"Question mentions {sorted(missing)[0]}, which is not in the scene.")
    again = recompute(task, scene, rulebook)
    if again is None:
        return _bad("The answer cannot be derived unambiguously from the scene.")
    if again != task["answer"]:
        return _bad("Stored answer differs from the answer re-derived from the scene.")
    return _ok("Answer re-derived and matched.")


def check_margin(task: dict, scene: dict, rulebook: dict) -> dict:
    probs = R.margin_problems(scene, rulebook, R.evaluate(scene, rulebook))
    if probs:
        p = probs[0]
        return _bad(f"{p['entity']} is too close to the {p['rule']} limit to judge fairly.")
    return _ok("All measured values keep a safe distance from their limits.")


def validate_task(task: dict, scene: dict, rulebook: dict, image: bytes, stored_sha: str, info: dict, cache: dict) -> dict:
    gates = {
        "scene": check_scene(scene),
        "render": check_render(scene, task["view"], task["condition"], image, stored_sha, cache),
        "labels": check_labels(task, info),
        "answerable": check_answerable(task, scene, rulebook),
        "margin": check_margin(task, scene, rulebook),
        "unique": _ok("Unique."),
    }
    return gates


def dedupe(tasks: list[dict]) -> None:
    """Mark later duplicates (same question on the same image) as failing the uniqueness gate."""
    seen = {}
    for t in tasks:
        key = (t["question"], t["image_sha"])
        if key in seen:
            t["gates"]["unique"] = _bad(f"Same question and image as an earlier task.")
        else:
            seen[key] = t.get("local")


def dataset_checks(tasks: list[dict], requested_mix: dict) -> dict:
    valid = [t for t in tasks if t.get("status") == "valid"]
    out = {}
    # balance
    groups: dict[str, list[bool]] = {}
    for t in valid:
        if t["answer_type"] in ("boolean", "verdict_ids"):
            groups.setdefault(t["category"], []).append(bool(t["answer"]["value"]))
    rows = []
    worst = 0.0
    for cat, vals in groups.items():
        share = sum(vals) / len(vals)
        rows.append({"category": cat, "yes_share": round(share, 3), "n": len(vals)})
        if len(vals) >= 6:
            worst = max(worst, abs(share - 0.5))
    out["balance"] = {"ok": worst <= 0.2, "rows": rows, "detail": "Yes and no answers are balanced." if worst <= 0.2 else "Some question types lean towards one answer."}
    # twins
    by_local = {t["local"]: t for t in tasks}
    tw_rows = []
    tw_ok = True
    for t in tasks:
        if not t.get("twin_of"):
            continue
        base = by_local.get(t["twin_of"])
        if base is None:
            continue
        if t["twin_kind"] == "threshold":
            good = t["answer"]["value"] != base["answer"]["value"]
        else:
            good = t["answer"] == base["answer"]
        tw_ok &= good
        tw_rows.append({"twin": t["local"], "base": base["local"], "kind": t["twin_kind"], "ok": good})
    out["twins"] = {"ok": tw_ok, "rows": tw_rows, "detail": f"{sum(r['ok'] for r in tw_rows)} of {len(tw_rows)} twins behave as designed."}
    # difficulty
    total = len(valid) or 1
    got = {b: round(100 * sum(1 for t in valid if t["band"] == b) / total, 1) for b in BANDS}
    req_total = sum(requested_mix.get(b, 0) for b in BANDS) or 1
    req = {b: round(100 * requested_mix.get(b, 0) / req_total, 1) for b in BANDS}
    dev = max(abs(got[b] - req[b]) for b in BANDS)
    out["difficulty"] = {"ok": dev <= 20, "requested": req, "actual": got,
                         "detail": "Difficulty spread is close to the request." if dev <= 20 else "Difficulty spread differs from the request."}
    return out


# --------------------------------------------------------------------------------------
# Integrity check: deliberately broken tasks must all be caught
# --------------------------------------------------------------------------------------
MUTATIONS = {
    "wrong_answer": "Reference answer changed",
    "moved_object": "Object moved without redrawing the image",
    "broken_image": "Image file damaged",
    "duplicate": "Task copied twice",
    "knife_edge": "Worker placed exactly on a limit",
    "ghost_reference": "Question names an object that does not exist",
}


def _wrong(answer: dict, at: str, scene: dict) -> dict:
    a = copy.deepcopy(answer)
    if at in ("boolean",):
        a["value"] = not a["value"]
    elif at == "verdict_ids":
        a["value"] = not a["value"]
        a["ids"] = [] if a["ids"] else sorted(scene_ids(scene))[:1]
    elif at == "integer":
        a["value"] = a["value"] + 1
    elif at == "number":
        a["value"] = round(a["value"] + 3 * a["tolerance"], 2)
    elif at == "id":
        others = sorted(i for i in scene_ids(scene) if i != a["value"] and i[0] == a["value"][0])
        a["value"] = others[0] if others else "W99"
    elif at == "id_set":
        a["value"] = a["value"][1:] if a["value"] else sorted(w["id"] for w in scene["workers"])[:1]
    elif at == "rule_code":
        a["value"] = "WALK-CLR" if a["value"] != "WALK-CLR" else "SPILL"
    elif at == "violation_set":
        a["value"] = a["value"][1:] if a["value"] else [["PPE-HAT", sorted(w["id"] for w in scene["workers"])[0]]]
    return a


def integrity_check(samples: list[dict], rulebook: dict, seed: int = 7) -> dict:
    """samples: list of dicts with task, scene, image, sha, info (all valid tasks)."""
    rng = random.Random(seed)
    results = []
    cache: dict = {}
    for i, s in enumerate(samples):
        kind = list(MUTATIONS)[i % len(MUTATIONS)]
        task = copy.deepcopy(s["task"])
        scene = copy.deepcopy(s["scene"])
        image, sha, info = s["image"], s["sha"], s["info"]
        extra_dupe = False
        if kind == "wrong_answer":
            task["answer"] = _wrong(task["answer"], task["answer_type"], scene)
        elif kind == "moved_object":
            pool = [w for w in scene["workers"]] or scene["pallets"]
            if not pool:
                kind = "wrong_answer"
                task["answer"] = _wrong(task["answer"], task["answer_type"], scene)
            else:
                e = rng.choice(pool)
                e["x"] = round(min(scene["w"] - 1, max(1, e["x"] + rng.choice([-2.5, 2.5]))), 2)
                if "hat" in e:
                    e["hat"] = not e["hat"]
        elif kind == "broken_image":
            image = image[: len(image) // 3] + b"\x00" * 64
        elif kind == "duplicate":
            extra_dupe = True
        elif kind == "knife_edge":
            moving = R.moving_forklifts(scene)
            if moving and scene["workers"] and R.rule_cfg(rulebook, "SEP-FORK"):
                f = moving[0]
                w = scene["workers"][0]
                d = R.param(rulebook, "SEP-FORK", "distance")
                fp = G.forklift_footprint(f)
                c = fp.centroid
                ang = rng.uniform(0, 2 * math.pi)
                # walk outward from the footprint until the edge distance equals the limit
                for step in range(400):
                    r = step * 0.02
                    px, py = c.x + math.cos(ang) * r, c.y + math.sin(ang) * r
                    if fp.distance(Point(px, py)) >= d:
                        w["x"], w["y"] = round(px, 2), round(py, 2)
                        break
            else:
                pal = scene["pallets"][0] if scene["pallets"] else None
                if pal and scene["walkways"]:
                    wk = scene["walkways"][0]
                    pal["y"] = round(wk["y"] - pal["h"] - 0.05, 2)
            again = recompute(task, scene, rulebook)
            if again is not None:
                task["answer"] = again
            data, _mime, info, _clean = RR.render(scene, task["view"], task["condition"])
            image, sha = data, hashlib.sha256(data).hexdigest()
        elif kind == "ghost_reference":
            task["question"] = re.sub(r"\b([WFPSXE])\d+\b", lambda m: f"{m.group(1)}97", task["question"], count=1)
            if task["question"] == s["task"]["question"]:
                task["question"] = task["question"].rstrip("?") + " near worker W97?"
        gates = validate_task(task, scene, rulebook, image, sha, info, cache)
        if extra_dupe:
            a = {**task, "gates": validate_task(task, scene, rulebook, image, sha, info, cache), "image_sha": sha, "local": "a"}
            b = {**task, "gates": dict(gates), "image_sha": sha, "local": "b"}
            dedupe([a, b])
            gates = b["gates"]
        failed = [g for g, v in gates.items() if not v["ok"]]
        results.append({"kind": kind, "label": MUTATIONS[kind], "task": s["task"].get("local"), "caught": bool(failed),
                        "gate": failed[0] if failed else None, "detail": gates[failed[0]]["detail"] if failed else "Not caught."})
    caught = sum(r["caught"] for r in results)
    by_kind = {}
    for r in results:
        k = by_kind.setdefault(r["kind"], {"kind": r["kind"], "label": r["label"], "total": 0, "caught": 0})
        k["total"] += 1
        k["caught"] += int(r["caught"])
    return {"total": len(results), "caught": caught, "rate": round(caught / len(results), 4) if results else None,
            "by_kind": list(by_kind.values()), "results": results}
