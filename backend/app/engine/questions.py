"""Question factory. Every reference answer is derived from the scene graph and rule engine."""
from __future__ import annotations

import math
import random

from . import geometry as G
from . import rules as R
from .catalog import CATEGORIES, CONDITIONS, RULES, SEVERITY_RANK, rule_statement


def _ids(items) -> list[str]:
    return sorted(items, key=lambda s: (s[0], int(s[1:]) if s[1:].isdigit() else 0))


def _center(scene: dict, eid: str) -> tuple[float, float] | None:
    for key in ("workers", "forklifts", "spills", "extinguishers"):
        for e in scene[key]:
            if e["id"] == eid:
                return e["x"], e["y"]
    for p in scene["pallets"]:
        if p["id"] == eid:
            return p["x"] + p["w"] / 2, p["y"] + p["h"] / 2
    for e in scene["exits"]:
        if e["id"] == eid:
            return G.exit_inside_point(e, 0.3)
    return None


def _highlight(ids, tone="danger"):
    return {"type": "highlight", "ids": list(ids), "tone": tone}


class Context:
    """Facts about one scene, computed once and shared by all question builders."""

    def __init__(self, scene: dict, rulebook: dict):
        self.scene = scene
        self.rulebook = rulebook
        self.egress = R.egress_distances(scene) if scene["workers"] and scene["exits"] else {}
        self.result = R.evaluate(scene, rulebook, egress=self.egress)
        self.violations = self.result["violations"]
        self.enabled = [c for c, cfg in rulebook["rules"].items() if cfg.get("enabled")]

    def by_rule(self, code: str) -> list[dict]:
        return [v for v in self.violations if v["rule"] == code]


# --------------------------------------------------------------------------------------
# Builders. Each returns a task dict or None when the scene cannot support the question
# without ambiguity.
# --------------------------------------------------------------------------------------
def q_detection(ctx: Context, rng: random.Random) -> dict | None:
    options = [c for c in ("SPILL", "EXIT-CLR", "WALK-CLR", "EXT-CLR") if c in ctx.enabled]
    if not options:
        return None
    # prefer the hazard the generator decided on, to keep yes/no balanced
    pos = [c for c in options if ctx.by_rule(c)]
    neg = [c for c in options if not ctx.by_rule(c)]
    pool = pos if (pos and (not neg or rng.random() < 0.5)) else neg
    code = rng.choice(pool)
    present = bool(ctx.by_rule(code))
    params = ctx.rulebook["rules"][code]["params"]
    text = {
        "SPILL": "Is there any liquid spill on the floor that is not surrounded by warning cones?",
        "EXIT-CLR": f"Is any emergency exit obstructed by goods stored within {params.get('clearance', 1.5):g} m in front of it?",
        "WALK-CLR": "Is anything stored on a green pedestrian walkway?",
        "EXT-CLR": f"Is any fire extinguisher obstructed by goods within {params.get('clearance', 1.0):g} m of it?",
    }[code]
    ev = [_highlight([v["id"] for v in ctx.by_rule(code)])]
    if code == "EXIT-CLR":
        c = params.get("clearance", 1.5)
        for e in ctx.scene["exits"]:
            z = G.exit_zone(e, c)
            ev.append({"type": "rect", "bounds": [round(v, 3) for v in z.bounds], "tone": "danger" if any(v["id"] == e["id"] for v in ctx.by_rule(code)) else "ok", "label": f"{e['id']} clear zone"})
    if code == "EXT-CLR":
        c = params.get("clearance", 1.0)
        for x in ctx.scene["extinguishers"]:
            ev.append({"type": "circle", "x": x["x"], "y": x["y"], "r": c, "tone": "danger" if any(v["id"] == x["id"] for v in ctx.by_rule(code)) else "ok", "label": f"{x['id']} {c:g} m"})
    return {
        "category": "detection", "question": text, "answer_type": "boolean", "answer": {"value": present},
        "rules": [code], "meta": {"hazard": code, "positive": present, "subjects": [v["id"] for v in ctx.by_rule(code)]},
        "evidence": ev,
    }


def q_counting(ctx: Context, rng: random.Random) -> dict | None:
    ws = ctx.scene["workers"]
    choices = [("hat", "How many workers are not wearing a hard hat?", [w["id"] for w in ws if not w["hat"]], "PPE-HAT"),
               ("vest", "How many workers are not wearing a high-visibility vest?", [w["id"] for w in ws if not w["vest"]], "PPE-VEST"),
               ("moving", "How many forklifts are moving (showing a blue warning light on the floor)?", [f["id"] for f in ctx.scene["forklifts"] if f["moving"]], None)]
    kind, text, ids, hazard = rng.choice(choices)
    return {
        "category": "counting", "question": text, "answer_type": "integer", "answer": {"value": len(ids)},
        "rules": [hazard] if hazard else [], "meta": {"hazard": hazard, "positive": len(ids) > 0, "subjects": ids, "kind": kind},
        "evidence": [_highlight(ids, "danger" if hazard else "info")],
    }


def q_ppe(ctx: Context, rng: random.Random) -> dict | None:
    ws = ctx.scene["workers"]
    kind = rng.choice(["hat", "vest", "either"])
    if kind == "hat":
        ids = [w["id"] for w in ws if not w["hat"]]
        text = "Which workers are not wearing a hard hat? List their ID labels, or an empty list if everyone is."
        hazard = "PPE-HAT"
    elif kind == "vest":
        ids = [w["id"] for w in ws if not w["vest"]]
        text = "Which workers are not wearing a high-visibility vest? List their ID labels, or an empty list if everyone is."
        hazard = "PPE-VEST"
    else:
        ids = [w["id"] for w in ws if not (w["hat"] and w["vest"])]
        text = "Which workers are missing a hard hat, a high-visibility vest, or both? List their ID labels, or an empty list if none."
        hazard = "PPE-HAT"
    return {
        "category": "ppe", "question": text, "answer_type": "id_set", "answer": {"value": _ids(ids)},
        "rules": ["PPE-HAT", "PPE-VEST"], "meta": {"hazard": hazard, "positive": bool(ids), "subjects": ids, "kind": kind},
        "evidence": [_highlight(ids)],
    }


def q_relation(ctx: Context, rng: random.Random) -> dict | None:
    fs = ctx.scene["forklifts"]
    ws = ctx.scene["workers"]
    if not fs or len(ws) < 2:
        return None
    f = rng.choice(fs)
    fp = G.forklift_footprint(f)
    ds = sorted(((fp.distance(G.worker_point(w)), w) for w in ws), key=lambda t: t[0])
    if ds[1][0] - ds[0][0] < 1.2:
        return None
    w = ds[0][1]
    return {
        "category": "relation", "question": f"Which worker is closest to forklift {f['id']}?",
        "answer_type": "id", "answer": {"value": w["id"]}, "rules": [],
        "meta": {"subjects": [w["id"]], "forklift": f["id"], "margin": round(ds[1][0] - ds[0][0], 2), "runner_up": ds[1][1]["id"]},
        "evidence": [_highlight([w["id"], f["id"]], "info"),
                     {"type": "line", "a": [w["x"], w["y"]], "b": [f["x"], f["y"]], "tone": "ok", "label": f"{ds[0][0]:.1f} m"},
                     {"type": "line", "a": [ds[1][1]["x"], ds[1][1]["y"]], "b": [f["x"], f["y"]], "tone": "muted", "label": f"{ds[1][0]:.1f} m"}],
    }


def q_measurement(ctx: Context, rng: random.Random) -> dict | None:
    ws = ctx.scene["workers"]
    if not ws:
        return None
    w = rng.choice(ws)
    targets = [(f["id"], (f["x"], f["y"]), "forklift") for f in ctx.scene["forklifts"]]
    targets += [(e["id"], (e["x"], e["y"]), "exit") for e in ctx.scene["exits"]]
    targets += [(x["id"], (x["x"], x["y"]), "fire extinguisher") for x in ctx.scene["extinguishers"]]
    rng.shuffle(targets)
    for tid, tp, label in targets:
        d = G.dist((w["x"], w["y"]), tp)
        if 2.5 <= d <= 18:
            tol = max(1.0, round(0.2 * d, 2))
            return {
                "category": "measurement",
                "question": f"Using the scale bar, estimate the straight-line distance in metres from the centre of worker {w['id']} to the centre of {label} {tid}.",
                "answer_type": "number", "answer": {"value": round(d, 2), "tolerance": tol}, "rules": [],
                "meta": {"subjects": [w["id"], tid], "worker": w["id"], "target": tid, "unit": "m"},
                "evidence": [_highlight([w["id"], tid], "info"), {"type": "line", "a": [w["x"], w["y"]], "b": list(tp), "tone": "ok", "label": f"{d:.1f} m"}],
            }
    return None


def q_rule(ctx: Context, rng: random.Random, code: str | None = None) -> dict | None:
    options = [c for c in ("SEP-FORK", "LANE-PED", "PPE-HAT", "PPE-VEST", "EGRESS", "EXIT-CLR") if c in ctx.enabled]
    if "SEP-FORK" in options and not R.moving_forklifts(ctx.scene):
        options.remove("SEP-FORK")
    if "EGRESS" in options and not ctx.egress:
        options.remove("EGRESS")
    if not options:
        return None
    if code is None:
        pos = [c for c in options if ctx.by_rule(c)]
        neg = [c for c in options if not ctx.by_rule(c)]
        weights = ["SEP-FORK"] * 3  # the flagship relational rule appears more often
        pool = pos if (pos and (not neg or rng.random() < 0.5)) else neg
        pool = pool + [c for c in weights if c in pool]
        code = rng.choice(pool)
    elif code not in options:
        return None
    vs = ctx.by_rule(code)
    params = ctx.rulebook["rules"][code]["params"]
    subject = RULES[code]["subject"]
    noun = {"worker": "workers", "exit": "exits"}.get(subject, "items")
    q = (f"Site rule {code}: {rule_statement(code, params)} Is this rule being broken anywhere in the scene? "
         f"If it is, list the ID labels of the {noun} involved.")
    ev = [_highlight([v["id"] for v in vs])]
    if code == "SEP-FORK":
        d = params.get("distance", 3.0)
        for f in R.moving_forklifts(ctx.scene):
            ring = G.forklift_footprint(f).buffer(d)
            ev.append({"type": "polygon", "points": [[round(x, 3), round(y, 3)] for x, y in list(ring.exterior.coords)[::3]], "tone": "danger", "label": f"{f['id']} {d:g} m"})
    if code == "EGRESS":
        for v in vs:
            r = ctx.egress[v["id"]]
            ev.append({"type": "path", "points": r["routes"][r["nearest"]]["path"], "tone": "danger", "label": f"{r['distance']:.1f} m"})
    if code == "LANE-PED":
        for lane in ctx.scene["lanes"]:
            ev.append({"type": "rect", "bounds": [lane["x"], lane["y"], lane["x"] + lane["w"], lane["y"] + lane["h"]], "tone": "info", "label": "vehicle lane"})
    return {
        "category": "rule", "question": q, "answer_type": "verdict_ids",
        "answer": {"value": bool(vs), "ids": _ids([v["id"] for v in vs])}, "rules": [code],
        "meta": {"hazard": code, "positive": bool(vs), "subjects": [v["id"] for v in vs]},
        "evidence": ev,
    }


def q_route(ctx: Context, rng: random.Random) -> dict | None:
    if not ctx.egress or len(ctx.scene["exits"]) < 2:
        return None
    cands = []
    for w in ctx.scene["workers"]:
        routes = ctx.egress[w["id"]]["routes"]
        finite = sorted(((r["distance"], eid) for eid, r in routes.items() if math.isfinite(r["distance"])))
        if len(finite) < 2 or finite[1][0] - finite[0][0] < 2.0:
            continue
        euclid = min(ctx.scene["exits"], key=lambda e: G.dist((w["x"], w["y"]), G.exit_inside_point(e)))["id"]
        cands.append((w, finite, euclid, euclid != finite[0][1]))
    if not cands:
        return None
    traps = [c for c in cands if c[3]]
    pick = rng.choice(traps) if traps and rng.random() < 0.7 else rng.choice(cands)
    w, finite, euclid, trap = pick
    best = finite[0][1]
    routes = ctx.egress[w["id"]]["routes"]
    ev = [_highlight([w["id"], best], "info"),
          {"type": "path", "points": routes[best]["path"], "tone": "ok", "label": f"{best} {finite[0][0]:.1f} m on foot"}]
    if trap:
        ep = G.exit_inside_point(next(e for e in ctx.scene["exits"] if e["id"] == euclid))
        ev.append({"type": "line", "a": [w["x"], w["y"]], "b": list(ep), "tone": "muted", "label": f"{euclid} looks closer"})
    return {
        "category": "route",
        "question": f"Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker {w['id']} reach by the shortest route?",
        "answer_type": "id", "answer": {"value": best}, "rules": [],
        "meta": {"subjects": [w["id"]], "worker": w["id"], "trap": trap, "straight_line_choice": euclid, "margin": round(finite[1][0] - finite[0][0], 2),
                 "walking": {eid: (round(r["distance"], 2) if math.isfinite(r["distance"]) else None) for eid, r in routes.items()}},
        "evidence": ev,
    }


def q_triage(ctx: Context, rng: random.Random) -> dict | None:
    if not ctx.violations:
        return None
    top = max(SEVERITY_RANK[v["severity"]] for v in ctx.violations)
    codes = sorted({v["rule"] for v in ctx.violations if SEVERITY_RANK[v["severity"]] == top})
    if len(codes) != 1:
        return None
    code = codes[0]
    return {
        "category": "triage",
        "question": "Several site rules apply (listed with their severity). Which rule that is currently being broken should a supervisor fix first? Answer with the rule code.",
        "answer_type": "rule_code", "answer": {"value": code}, "rules": list(ctx.enabled),
        "meta": {"subjects": [v["id"] for v in ctx.by_rule(code)], "present": sorted({v["rule"] for v in ctx.violations})},
        "evidence": [_highlight([v["id"] for v in ctx.by_rule(code)])],
    }


def q_audit(ctx: Context, rng: random.Random) -> dict | None:
    pairs = sorted({(v["rule"], v["id"]) for v in ctx.violations})
    if len(pairs) > 8:
        return None
    return {
        "category": "audit",
        "question": "Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.",
        "answer_type": "violation_set", "answer": {"value": [list(p) for p in pairs]}, "rules": list(ctx.enabled),
        "meta": {"subjects": sorted({p[1] for p in pairs}), "positive": bool(pairs)},
        "evidence": [_highlight(sorted({p[1] for p in pairs}))],
    }


BUILDERS = {
    "detection": q_detection, "counting": q_counting, "ppe": q_ppe, "relation": q_relation, "measurement": q_measurement,
    "rule": q_rule, "route": q_route, "triage": q_triage, "audit": q_audit,
}


# --------------------------------------------------------------------------------------
# Difficulty
# --------------------------------------------------------------------------------------
def difficulty(scene: dict, task: dict, view: str, condition: str) -> tuple[float, dict]:
    clutter = min(1.0, (len(scene["workers"]) + len(scene["forklifts"]) + len(scene["pallets"]) + len(scene["spills"]) * 1.5) / 16)
    cond = CONDITIONS[condition]["severity"]
    base = CATEGORIES[task["category"]]["base"]
    margin = task["meta"].get("margin")
    tight = 1 - min(1.0, margin / 4.0) if margin is not None else 0.35
    trap = 0.25 if task["meta"].get("trap") else 0.0
    n_subj = min(1.0, len(task["meta"].get("subjects", [])) / 4)
    score = 0.34 * base + 0.2 * clutter + 0.22 * cond + 0.1 * tight + 0.06 * n_subj + 0.08 * trap + {"camera": 0.04, "angled": 0.06}.get(view, 0.0)
    score = round(min(1.0, score / 0.62), 3)
    factors = {"question": round(base, 2), "clutter": round(clutter, 2), "condition": round(cond, 2), "tightness": round(tight, 2),
               "subjects": round(n_subj, 2), "trap": bool(trap), "view": view}
    return score, factors


def band_of(score: float) -> str:
    if score < 0.42:
        return "easy"
    if score < 0.56:
        return "medium"
    if score < 0.72:
        return "hard"
    return "expert"
