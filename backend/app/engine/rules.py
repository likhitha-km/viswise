"""Deterministic rule engine. Ground truth is computed only from the scene graph."""
from __future__ import annotations

import math

from shapely.geometry import Point

from . import geometry as G
from .catalog import RULES, SEVERITY_RANK

# Minimum distance a measured value must keep from its rule threshold, so no
# reference answer sits on a knife edge.
MARGINS = {"SEP-FORK": 0.4, "LANE-PED": 0.35, "EXIT-CLR": 0.25, "EXT-CLR": 0.2, "WALK-CLR": 0.2, "EGRESS": 1.0}


def rule_cfg(rulebook: dict, code: str) -> dict | None:
    cfg = rulebook["rules"].get(code)
    if not cfg or not cfg.get("enabled"):
        return None
    return cfg


def param(rulebook: dict, code: str, name: str) -> float:
    cfg = rulebook["rules"][code]
    return float(cfg["params"].get(name, RULES[code]["params"][name]["default"]))


def moving_forklifts(scene: dict) -> list[dict]:
    return [f for f in scene["forklifts"] if f["moving"]]


def worker_fork_distance(w: dict, f: dict) -> float:
    return G.forklift_footprint(f).distance(G.worker_point(w))


def lane_depth(scene: dict, w: dict) -> float:
    """Signed depth of a worker inside a vehicle lane (positive = inside, outside crossings)."""
    p = G.worker_point(w)
    best = -math.inf
    for lane in scene["lanes"]:
        poly = G.rect(lane)
        if poly.contains(p):
            if any(G.rect(c).contains(p) for c in scene["crossings"]):
                # On a crossing: measure distance to the crossing edge as negative depth.
                d = -min(G.rect(c).exterior.distance(p) for c in scene["crossings"] if G.rect(c).contains(p))
            else:
                d = poly.exterior.distance(p)
        else:
            d = -poly.exterior.distance(p)
        best = max(best, d)
    return best


def egress_distances(scene: dict) -> dict[str, dict]:
    rf = G.route_finder(scene)
    out = {}
    for w in scene["workers"]:
        routes = rf.routes_from((w["x"], w["y"]))
        best_id = min(routes, key=lambda k: routes[k]["distance"]) if routes else None
        out[w["id"]] = {"routes": routes, "nearest": best_id, "distance": routes[best_id]["distance"] if best_id else math.inf}
    return out


def evaluate(scene: dict, rulebook: dict, egress: dict | None = None) -> dict:
    """Return violations and the measured quantities behind them."""
    violations: list[dict] = []
    measures: dict[str, list] = {code: [] for code in RULES}

    def add(code: str, subject: str, evidence: dict):
        violations.append({
            "rule": code,
            "id": subject,
            "severity": rulebook["rules"][code]["severity"],
            "evidence": evidence,
        })

    if rule_cfg(rulebook, "PPE-HAT"):
        for w in scene["workers"]:
            if not w["hat"]:
                add("PPE-HAT", w["id"], {})
    if rule_cfg(rulebook, "PPE-VEST"):
        for w in scene["workers"]:
            if not w["vest"]:
                add("PPE-VEST", w["id"], {})
    if rule_cfg(rulebook, "SEP-FORK"):
        d = param(rulebook, "SEP-FORK", "distance")
        for w in scene["workers"]:
            for f in moving_forklifts(scene):
                dd = worker_fork_distance(w, f)
                measures["SEP-FORK"].append({"worker": w["id"], "forklift": f["id"], "value": round(dd, 3), "threshold": d})
            dists = [(worker_fork_distance(w, f), f) for f in moving_forklifts(scene)]
            close = [(dd, f) for dd, f in dists if dd < d]
            if close:
                dd, f = min(close, key=lambda t: t[0])
                add("SEP-FORK", w["id"], {"forklift": f["id"], "distance": round(dd, 2), "threshold": d})
    if rule_cfg(rulebook, "LANE-PED"):
        for w in scene["workers"]:
            depth = lane_depth(scene, w)
            measures["LANE-PED"].append({"worker": w["id"], "value": round(depth, 3), "threshold": 0.0})
            if depth > 0:
                add("LANE-PED", w["id"], {"depth": round(depth, 2)})
    if rule_cfg(rulebook, "EXIT-CLR"):
        c = param(rulebook, "EXIT-CLR", "clearance")
        for e in scene["exits"]:
            zone = G.exit_zone(e, c)
            hits = [p for p in scene["pallets"] if G.rect(p).intersects(zone)]
            gap = min((G.rect(p).distance(zone) for p in scene["pallets"]), default=math.inf)
            overlap = max((G.rect(p).intersection(zone).area for p in hits), default=0.0)
            measures["EXIT-CLR"].append({"exit": e["id"], "gap": round(gap, 3), "overlap": round(overlap, 3)})
            if hits:
                add("EXIT-CLR", e["id"], {"objects": [p["id"] for p in hits], "clearance": c})
    if rule_cfg(rulebook, "EXT-CLR"):
        c = param(rulebook, "EXT-CLR", "clearance")
        for x in scene["extinguishers"]:
            pt = Point(x["x"], x["y"])
            ds = [(G.rect(p).distance(pt), p) for p in scene["pallets"]]
            dmin = min((d for d, _ in ds), default=math.inf)
            measures["EXT-CLR"].append({"extinguisher": x["id"], "value": round(dmin, 3), "threshold": c})
            hits = [p["id"] for d, p in ds if d < c]
            if hits:
                add("EXT-CLR", x["id"], {"objects": hits, "clearance": c})
    if rule_cfg(rulebook, "WALK-CLR"):
        for p in scene["pallets"]:
            poly = G.rect(p)
            overlap = sum(poly.intersection(G.rect(wk)).area for wk in scene["walkways"])
            gap = min((poly.distance(G.rect(wk)) for wk in scene["walkways"]), default=math.inf)
            measures["WALK-CLR"].append({"pallet": p["id"], "overlap": round(overlap, 3), "gap": round(gap, 3)})
            if overlap > 0:
                add("WALK-CLR", p["id"], {})
    if rule_cfg(rulebook, "SPILL"):
        for s in scene["spills"]:
            if not s["cordoned"]:
                add("SPILL", s["id"], {})
    if rule_cfg(rulebook, "EGRESS"):
        t = param(rulebook, "EGRESS", "max_distance")
        eg = egress if egress is not None else egress_distances(scene)
        for w in scene["workers"]:
            d = eg[w["id"]]["distance"]
            measures["EGRESS"].append({"worker": w["id"], "value": round(d, 3) if math.isfinite(d) else None, "threshold": t})
            if d > t:
                add("EGRESS", w["id"], {"distance": round(d, 1) if math.isfinite(d) else None, "exit": eg[w["id"]]["nearest"], "threshold": t})

    violations.sort(key=lambda v: (-SEVERITY_RANK[v["severity"]], v["rule"], v["id"]))
    return {"violations": violations, "measures": measures}


def margin_problems(scene: dict, rulebook: dict, result: dict) -> list[dict]:
    """Measured values that sit too close to a threshold. Used by generation and the quality gate."""
    out = []
    m = result["measures"]
    for item in m["SEP-FORK"]:
        if abs(item["value"] - item["threshold"]) < MARGINS["SEP-FORK"]:
            out.append({"rule": "SEP-FORK", "entity": item["worker"], "value": item["value"]})
    for item in m["LANE-PED"]:
        if abs(item["value"]) < MARGINS["LANE-PED"]:
            out.append({"rule": "LANE-PED", "entity": item["worker"], "value": item["value"]})
    for item in m["EXIT-CLR"]:
        if item["overlap"] == 0 and item["gap"] < MARGINS["EXIT-CLR"]:
            out.append({"rule": "EXIT-CLR", "entity": item["exit"], "value": item["gap"]})
        elif 0 < item["overlap"] < 0.25:
            out.append({"rule": "EXIT-CLR", "entity": item["exit"], "value": item["overlap"]})
    for item in m["EXT-CLR"]:
        if math.isfinite(item["value"]) and abs(item["value"] - item["threshold"]) < MARGINS["EXT-CLR"]:
            out.append({"rule": "EXT-CLR", "entity": item["extinguisher"], "value": item["value"]})
    for item in m["WALK-CLR"]:
        if item["overlap"] == 0 and item["gap"] < MARGINS["WALK-CLR"]:
            out.append({"rule": "WALK-CLR", "entity": item["pallet"], "value": item["gap"]})
        elif 0 < item["overlap"] < 0.25:
            out.append({"rule": "WALK-CLR", "entity": item["pallet"], "value": item["overlap"]})
    for item in m["EGRESS"]:
        if item["value"] is None or abs(item["value"] - item["threshold"]) < MARGINS["EGRESS"]:
            out.append({"rule": "EGRESS", "entity": item["worker"], "value": item["value"]})
    return out
