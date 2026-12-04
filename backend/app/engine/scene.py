"""Seeded procedural generator for industrial workspace scene graphs.

A scene is plain JSON (metres, y grows downward). Same seed and same rulebook give
the same scene, byte for byte.
"""
from __future__ import annotations

import copy
import math
import random

from shapely.geometry import Point, box
from shapely.ops import unary_union

from . import geometry as G
from . import rules as R
from .catalog import GENERATOR_VERSION

W, H = 32.0, 20.0

BAND_PARAMS = {
    "easy": {"workers": (2, 3), "moving": (1, 1), "sep_delta": (1.6, 2.2), "violations": 1, "pallets_extra": (0, 1)},
    "medium": {"workers": (3, 5), "moving": (1, 2), "sep_delta": (1.0, 1.6), "violations": 2, "pallets_extra": (0, 2)},
    "hard": {"workers": (5, 7), "moving": (1, 2), "sep_delta": (0.6, 1.0), "violations": 3, "pallets_extra": (1, 2)},
    "expert": {"workers": (7, 9), "moving": (2, 2), "sep_delta": (0.45, 0.7), "violations": 3, "pallets_extra": (1, 3)},
}

SHIRTS = ["#2d3a5c", "#4b4f58", "#6b2e3a", "#3d5a40", "#5a4632", "#1f2a33"]
HAT_COLORS = ["#f6f1e4", "#f2c230", "#e8772a", "#f6f1e4", "#e23b3b"]
VESTS = ["#d6ff3a", "#ff8a1f"]
HAIR = ["#2a1d14", "#3b2a1e", "#151515", "#5a3b22"]


class SceneBuildError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------------------
def _layout(rng: random.Random, env: str) -> dict:
    s: dict = {
        "w": W, "h": H, "env": env, "lanes": [], "crossings": [], "walkways": [], "racks": [],
        "bays": [], "docks": [], "exits": [], "extinguishers": [], "pallets": [], "spills": [],
        "forklifts": [], "workers": [],
    }
    lane_y = round(rng.uniform(8.2, 9.0), 2)
    lane_h = 3.0
    s["lanes"].append({"id": "L1", "x": 0.0, "y": lane_y, "w": W, "h": lane_h})
    upper = (2.3, lane_y - 0.8)
    lower = (lane_y + lane_h + 0.8, H - 2.3)

    if env == "dock":
        s["walkways"].append({"id": "WK1", "x": 0.4, "y": H - 1.6, "w": W - 0.8, "h": 1.2})
        s["walkways"].append({"id": "WK2", "x": 0.4, "y": 0.4, "w": 1.2, "h": H - 2.0})
        pitch = rng.uniform(6.2, 7.0)
        n_docks = 4
        start = rng.uniform(3.6, 4.6)
        for i in range(n_docks):
            x = start + i * pitch
            s["docks"].append({"id": f"D{i + 1}", "x": round(x, 2), "w": 3.0})
            # staging rows either side of the dock approach
            for dx in (-1.9, 3.7):
                rx = x + dx
                if 2.0 < rx < W - 2.4:
                    s["racks"].append({"id": f"ST{len(s['racks']) + 1}", "kind": "staging", "x": round(rx, 2), "y": 2.0,
                                       "w": 1.2, "h": round(upper[1] - 2.0, 2)})
        _rack_row(rng, s, lower, start_x=rng.uniform(3.4, 4.2))
    elif env == "production":
        s["walkways"].append({"id": "WK1", "x": 0.4, "y": 0.4, "w": W - 0.8, "h": 1.2})
        s["walkways"].append({"id": "WK2", "x": 0.4, "y": H - 1.6, "w": W - 0.8, "h": 1.2})
        names = ["CNC", "PRESS", "WELD", "CNC", "PACK", "LATHE", "PRESS"]
        x = rng.uniform(3.0, 3.8)
        i = 0
        while x + 2.6 < W - 3.0:
            mw, mh = rng.choice([(2.6, 2.4), (2.2, 2.8), (3.0, 2.2)])
            s["racks"].append({"id": f"M{i + 1}", "kind": "machine", "label": f"{names[i % len(names)]} {i + 1}",
                               "x": round(x, 2), "y": round(upper[0] + 0.2, 2), "w": mw, "h": mh})
            x += mw + rng.uniform(2.7, 3.3)
            i += 1
        conv_y = round(upper[1] - 0.9, 2)
        s["racks"].append({"id": "CV1", "kind": "conveyor", "x": 5.5, "y": conv_y, "w": round(W - 11.0, 2), "h": 0.8})
        _rack_row(rng, s, lower, start_x=rng.uniform(3.2, 4.2))
    else:
        s["walkways"].append({"id": "WK1", "x": 0.4, "y": 0.4, "w": W - 0.8, "h": 1.2})
        s["walkways"].append({"id": "WK2", "x": 0.4, "y": H - 1.6, "w": W - 0.8, "h": 1.2})
        start = rng.uniform(3.2, 4.2)
        _rack_row(rng, s, upper, start_x=start)
        _rack_row(rng, s, lower, start_x=start + rng.choice([0.0, 0.0, 1.2]))

    # crossings over the lane at aisle centres
    aisles = _aisle_centres(s, lower)
    rng.shuffle(aisles)
    for i, cx in enumerate(sorted(aisles[:2])):
        s["crossings"].append({"id": f"C{i + 1}", "x": round(cx - 0.8, 2), "y": lane_y, "w": 1.6, "h": lane_h})

    # forklift parking bays against the right wall in the upper zone (or lower in docks)
    by = lower[0] + 0.4 if env == "dock" else upper[0] + 0.3
    s["bays"].append({"id": "B1", "x": round(W - 1.75, 2), "y": round(by, 2), "w": 1.45, "h": 3.2})

    _place_exits(rng, s, lane_y, lane_h, lower)
    _place_extinguishers(rng, s, lane_y, lane_h)
    return s


def _rack_row(rng: random.Random, s: dict, span: tuple[float, float], start_x: float) -> None:
    y0, y1 = span
    pitch = rng.uniform(3.9, 4.5)
    x = start_x
    i = len([r for r in s["racks"] if r["kind"] == "rack"])
    while x + 1.1 < W - 3.4:
        s["racks"].append({"id": f"R{i + 1}", "kind": "rack", "x": round(x, 2), "y": round(y0, 2), "w": 1.1,
                           "h": round(y1 - y0, 2)})
        x += pitch
        i += 1


def _aisle_centres(s: dict, span: tuple[float, float]) -> list[float]:
    xs = sorted(r["x"] for r in s["racks"] if r["y"] >= span[0] - 0.01 and r["kind"] in ("rack", "machine"))
    widths = {r["x"]: r["w"] for r in s["racks"]}
    out = []
    for a, b in zip(xs, xs[1:]):
        out.append(round((a + widths[a] + b) / 2, 2))
    return out or [W / 2]


def _place_exits(rng: random.Random, s: dict, lane_y: float, lane_h: float, lower) -> None:
    cands = []
    up_aisles = _aisle_centres(s, (2.3, lane_y))
    low_aisles = _aisle_centres(s, lower)
    if s["env"] != "dock":
        cands += [("top", x, 0.0) for x in up_aisles[1:-1]]
    cands += [("bottom", x, H) for x in low_aisles[1:-1]]
    for side, x in (("left", 0.0), ("right", W)):
        cands += [(side, x, 1.0), (side, x, H - 1.0), (side, x, round(lane_y + lane_h / 2, 2))]
    if s["env"] == "dock":
        cands = [c for c in cands if not (c[0] == "left" and c[2] == 1.0)]
    n = rng.choice([2, 3, 3])
    chosen: list[tuple] = []
    sides_used: set[str] = set()
    rng.shuffle(cands)
    for c in cands:
        if c[0] in sides_used and len(sides_used) < 3:
            continue
        if any(G.dist((c[1], c[2]), (o[1], o[2])) < 8 for o in chosen):
            continue
        chosen.append(c)
        sides_used.add(c[0])
        if len(chosen) == n:
            break
    for i, (side, x, y) in enumerate(chosen):
        if side in ("left", "right"):
            s["exits"].append({"id": f"E{i + 1}", "side": side, "x": x, "y": y, "width": 1.2})
        else:
            s["exits"].append({"id": f"E{i + 1}", "side": side, "x": x, "y": y, "width": 1.2})


def _place_extinguishers(rng: random.Random, s: dict, lane_y: float, lane_h: float) -> None:
    ends = []
    for r in s["racks"]:
        if r["kind"] not in ("rack", "staging"):
            continue
        cx = r["x"] + r["w"] / 2
        if abs(r["y"] + r["h"] - (lane_y - 0.8)) < 0.05:
            ends.append((cx, r["y"] + r["h"] + 0.15, "rack"))
        if abs(r["y"] - (lane_y + lane_h + 0.8)) < 0.05:
            ends.append((cx, r["y"] - 0.15, "rack"))
    for r in s["racks"]:
        if r["kind"] == "machine":
            ends.append((r["x"] + r["w"] + 0.15, r["y"] + r["h"] / 2, "machine"))
    rng.shuffle(ends)
    n = rng.randint(2, 3)
    chosen = []
    for e in ends:
        if all(G.dist(e[:2], c[:2]) > 7 for c in chosen):
            chosen.append(e)
        if len(chosen) == n:
            break
    for i, (x, y, _) in enumerate(chosen):
        s["extinguishers"].append({"id": f"X{i + 1}", "x": round(x, 2), "y": round(y, 2)})


# --------------------------------------------------------------------------------------
# Dynamic entities
# --------------------------------------------------------------------------------------
class _Placer:
    def __init__(self, rng: random.Random, s: dict):
        self.rng = rng
        self.s = s
        self.floor = box(0.5, 0.5, W - 0.5, H - 0.5)

    def static_blocked(self, extra: float = 0.0):
        polys = [G.rect(r).buffer(0.3 + extra) for r in self.s["racks"]]
        polys += [G.rect(p).buffer(0.25 + extra) for p in self.s["pallets"]]
        polys += [G.forklift_footprint(f).buffer(0.4 + extra) for f in self.s["forklifts"]]
        polys += [Point(w["x"], w["y"]).buffer(1.15) for w in self.s["workers"]]
        polys += [Point(sp["x"], sp["y"]).buffer(sp["r"] + 0.6) for sp in self.s["spills"]]
        return unary_union(polys) if polys else None

    def sample_in(self, region, tries: int = 200, extra: float = 0.0, check=None):
        if region is None or region.is_empty:
            return None
        blocked = self.static_blocked(extra)
        region = region.intersection(self.floor)
        if blocked is not None:
            region = region.difference(blocked)
        if region.is_empty or region.area < 0.05:
            return None
        minx, miny, maxx, maxy = region.bounds
        for _ in range(tries):
            x = self.rng.uniform(minx, maxx)
            y = self.rng.uniform(miny, maxy)
            if region.contains(Point(x, y)) and (check is None or check(x, y)):
                return round(x, 2), round(y, 2)
        return None


def _regions(s: dict) -> dict:
    lane = G.rect(s["lanes"][0])
    crossings = unary_union([G.rect(c) for c in s["crossings"]])
    walk = unary_union([G.rect(w) for w in s["walkways"]])
    racks = unary_union([G.rect(r) for r in s["racks"]])
    floor = box(0.5, 0.5, W - 0.5, H - 0.5)
    open_floor = floor.difference(lane).difference(walk).difference(racks.buffer(0.3))
    return {"lane": lane.difference(crossings).buffer(-0.5), "crossings": crossings.buffer(-0.15), "walk": walk.buffer(-0.15),
            "open": open_floor, "lane_full": lane}


def _place_forklifts(p: _Placer, s: dict, n_moving: int, n_parked: int) -> None:
    rng = p.rng
    lane = s["lanes"][0]
    idx = 1
    for i in range(n_moving):
        for _ in range(60):
            if rng.random() < 0.65:
                heading = rng.choice([0, 180])
                x = rng.uniform(5.0, W - 5.0)
                y = lane["y"] + lane["h"] / 2 + rng.uniform(-0.5, 0.5)
            else:
                aisles = _aisle_centres(s, (2.3, lane["y"])) + _aisle_centres(s, (lane["y"] + lane["h"], H))
                x = rng.choice(aisles)
                y = rng.uniform(3.2, H - 3.2)
                heading = rng.choice([90, 270])
            f = {"id": "", "x": round(x, 2), "y": round(y, 2), "heading": heading, "moving": True}
            fp = G.forklift_footprint(f)
            spot = Point(G.forklift_front(f, 1.6)).buffer(1.0)
            if not p.floor.buffer(-0.3).contains(fp.union(spot)):
                continue
            racks = unary_union([G.rect(r) for r in s["racks"]])
            if fp.buffer(0.15).intersects(racks) or spot.intersects(racks):
                continue
            if any(G.forklift_footprint(o).buffer(2.5).intersects(fp) for o in s["forklifts"]):
                continue
            s["forklifts"].append(f)
            idx += 1
            break
    for b in s["bays"][:n_parked]:
        f = {"id": "", "x": round(b["x"] + b["w"] / 2, 2), "y": round(b["y"] + b["h"] / 2 - 0.3, 2), "heading": 90, "moving": False}
        s["forklifts"].append(f)


def _pallet_at(p: _Placer, region, size=None):
    rng = p.rng
    w, h = size or rng.choice([(1.2, 1.0), (1.0, 1.2), (1.2, 1.2)])
    solids = [G.rect(r).buffer(0.15) for r in p.s["racks"]] + [G.rect(o).buffer(0.25) for o in p.s["pallets"]]
    solids += [G.forklift_footprint(f).buffer(0.4) for f in p.s["forklifts"]]
    solids += [Point(G.forklift_front(f, 1.6)).buffer(1.0) for f in p.s["forklifts"] if f["moving"]]
    floor = box(0.35, 0.35, W - 0.35, H - 0.35)

    def fits(x, y):
        poly = box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        return floor.contains(poly) and not any(sd.intersects(poly) for sd in solids)

    pt = p.sample_in(region.buffer(-0.1) if region is not None else None, extra=0.1, check=fits)
    if pt is None:
        return None
    return {"id": "", "x": round(pt[0] - w / 2, 2), "y": round(pt[1] - h / 2, 2), "w": w, "h": h}


def _place_pallets(p: _Placer, s: dict, plan: dict, rulebook: dict, extra_n: int) -> None:
    rng = p.rng
    regions = _regions(s)
    if plan.get("EXIT-CLR") and s["exits"]:
        e = rng.choice(s["exits"])
        c = R.param(rulebook, "EXIT-CLR", "clearance")
        zone = G.exit_zone(e, c)
        for _ in range(30):
            pal = _pallet_at(p, zone.buffer(0.3))
            if pal and G.rect(pal).intersection(zone).area > 0.35:
                s["pallets"].append(pal)
                break
    if plan.get("EXT-CLR") and s["extinguishers"]:
        x = rng.choice(s["extinguishers"])
        c = R.param(rulebook, "EXT-CLR", "clearance")
        ring = Point(x["x"], x["y"]).buffer(max(0.2, c - 0.35))
        for _ in range(30):
            pal = _pallet_at(p, ring.buffer(0.9), size=(1.0, 1.0))
            if pal and G.rect(pal).distance(Point(x["x"], x["y"])) < c - 0.3:
                s["pallets"].append(pal)
                break
    if plan.get("WALK-CLR"):
        for _ in range(30):
            pal = _pallet_at(p, regions["walk"].buffer(0.1))
            if pal:
                overlap = sum(G.rect(pal).intersection(G.rect(wk)).area for wk in s["walkways"])
                if overlap > 0.5:
                    s["pallets"].append(pal)
                    break
    # distractor pallets parked safely in open floor away from exits, extinguishers and walkways
    safe = regions["open"]
    for e in s["exits"]:
        safe = safe.difference(G.exit_zone(e, 3.5).buffer(0.6))
    for x in s["extinguishers"]:
        safe = safe.difference(Point(x["x"], x["y"]).buffer(2.4))
    safe = safe.difference(regions["lane_full"].buffer(0.5))
    for _ in range(extra_n):
        pal = _pallet_at(p, safe)
        if pal:
            s["pallets"].append(pal)


def _place_spills(p: _Placer, s: dict, plan: dict) -> None:
    rng = p.rng
    regions = _regions(s)
    zone = regions["open"].union(regions["lane"])
    make = []
    if plan.get("SPILL"):
        make.append(False)
    if rng.random() < 0.5:
        make.append(True)
    for cordoned in make:
        r = round(rng.uniform(0.55, 0.9), 2)
        pt = p.sample_in(zone.buffer(-r - 0.4), extra=0.3)
        if pt is None:
            continue
        cones = []
        if cordoned:
            k = rng.choice([3, 4])
            a0 = rng.uniform(0, math.pi)
            for i in range(k):
                a = a0 + i * 2 * math.pi / k
                cones.append([round(pt[0] + math.cos(a) * (r + 0.45), 2), round(pt[1] + math.sin(a) * (r + 0.45), 2)])
        s["spills"].append({"id": "", "x": pt[0], "y": pt[1], "r": r, "cordoned": cordoned, "cones": cones,
                            "shape_seed": rng.randint(0, 10_000)})


def _ring_around(f: dict, inner: float, outer: float):
    fp = G.forklift_footprint(f)
    return fp.buffer(outer).difference(fp.buffer(inner))


def _place_workers(p: _Placer, s: dict, plan: dict, rulebook: dict, n: int, band: str) -> None:
    rng = p.rng
    regions = _regions(s)
    moving = [f for f in s["forklifts"] if f["moving"]]
    d_sep = R.param(rulebook, "SEP-FORK", "distance") if "SEP-FORK" in rulebook["rules"] else 3.0
    lo, hi = BAND_PARAMS[band]["sep_delta"]

    def far_from_forks(x, y):
        return all(G.forklift_footprint(f).distance(Point(x, y)) > d_sep + 0.6 for f in moving)

    def make(x, y):
        return {"id": "", "x": x, "y": y, "heading": rng.choice([0, 45, 90, 135, 180, 225, 270, 315]),
                "hat": True, "vest": True, "shirt": rng.choice(SHIRTS), "hat_color": rng.choice(HAT_COLORS),
                "vest_color": rng.choice(VESTS), "hair": rng.choice(HAIR)}

    placed = 0
    if plan.get("SEP-FORK") and moving:
        f = rng.choice(moving)
        delta = rng.uniform(lo, hi)
        target = max(0.45, d_sep - delta)
        ring = _ring_around(f, max(0.35, target - 0.15), target + 0.15)
        pt = p.sample_in(ring.difference(regions["lane_full"]) if rng.random() < 0.5 else ring)
        if pt:
            s["workers"].append(make(*pt))
            placed += 1
    if plan.get("LANE-PED") and placed < n:
        pt = p.sample_in(regions["lane"], check=lambda x, y: plan.get("SEP-FORK") or far_from_forks(x, y))
        if pt:
            s["workers"].append(make(*pt))
            placed += 1
    contexts = ["walk", "open", "crossings", "open", "walk", "open"]
    guard = 0
    while placed < n and guard < 40:
        guard += 1
        ctx = rng.choice(contexts)
        pt = p.sample_in(regions[ctx], check=lambda x, y: (plan.get("SEP-FORK") and placed > 0) or far_from_forks(x, y))
        if pt:
            s["workers"].append(make(*pt))
            placed += 1
    # protective equipment
    k_max = {"easy": 1, "medium": 2, "hard": 2, "expert": 3}[band]
    if plan.get("PPE-HAT") and s["workers"]:
        for w in rng.sample(s["workers"], k=min(len(s["workers"]), rng.randint(1, k_max))):
            w["hat"] = False
    if plan.get("PPE-VEST") and s["workers"]:
        for w in rng.sample(s["workers"], k=min(len(s["workers"]), rng.randint(1, k_max))):
            w["vest"] = False


def _egress_adjust(p: _Placer, s: dict, plan: dict, rulebook: dict) -> None:
    """Steer egress: either add one worker far from every exit, or keep all clearly within the limit."""
    if not R.rule_cfg(rulebook, "EGRESS"):
        return
    t = R.param(rulebook, "EGRESS", "max_distance")
    rf = G.RouteFinder(s)
    margin = R.MARGINS["EGRESS"] + 0.3
    if plan.get("EGRESS"):
        regions = _regions(s)
        best = None
        for _ in range(40):
            pt = p.sample_in(regions["open"].union(regions["walk"]), tries=40)
            if not pt:
                continue
            routes = rf.routes_from(pt)
            d = min(r["distance"] for r in routes.values())
            if math.isfinite(d) and d > t + margin and (best is None or d > best[1]):
                best = (pt, d)
        if best:
            w = s["workers"][-1] if s["workers"] else None
            proto = copy.deepcopy(w) if w else {"heading": 0, "hat": True, "vest": True, "shirt": SHIRTS[0],
                                                  "hat_color": HAT_COLORS[0], "vest_color": VESTS[0], "hair": HAIR[0]}
            proto.update({"id": "", "x": best[0][0], "y": best[0][1], "hat": True, "vest": True})
            s["workers"].append(proto)


# --------------------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------------------
def _assign_ids(rng: random.Random, s: dict) -> None:
    for key, prefix in (("workers", "W"), ("forklifts", "F"), ("pallets", "P"), ("spills", "S")):
        items = s[key]
        order = list(range(1, len(items) + 1))
        rng.shuffle(order)
        for item, n in zip(items, order):
            item["id"] = f"{prefix}{n}"
        items.sort(key=lambda it: int(it["id"][1:]))


def sample_plan(rng: random.Random, rulebook: dict, band: str) -> dict:
    enabled = [c for c, cfg in rulebook["rules"].items() if cfg.get("enabled")]
    plan = {c: rng.random() < 0.5 for c in enabled}
    # keep scene complexity in line with the band
    cap = BAND_PARAMS[band]["violations"] + 1
    on = [c for c in enabled if plan[c]]
    rng.shuffle(on)
    for c in on[cap:]:
        plan[c] = False
    return plan


def build_scene(seed: int, env: str, band: str, rulebook: dict, plan: dict | None = None) -> dict:
    rng = random.Random(seed)
    for attempt in range(12):
        s = _layout(rng, env)
        bp = BAND_PARAMS[band]
        pl = plan if plan is not None else sample_plan(rng, rulebook, band)
        p = _Placer(rng, s)
        n_moving = rng.randint(*bp["moving"]) if (R.rule_cfg(rulebook, "SEP-FORK") or rng.random() < 0.7) else 0
        _place_forklifts(p, s, n_moving, rng.choice([0, 1]))
        _place_pallets(p, s, pl, rulebook, rng.randint(*bp["pallets_extra"]))
        _place_spills(p, s, pl)
        _place_workers(p, s, pl, rulebook, rng.randint(*bp["workers"]), band)
        _egress_adjust(p, s, pl, rulebook)
        _assign_ids(rng, s)
        if _resolve_margins(rng, s, rulebook) and s["workers"]:
            s.update({"seed": seed, "band": band, "version": GENERATOR_VERSION, "plan": pl})
            return s
    raise SceneBuildError(f"could not build an unambiguous scene for seed {seed}")


def _resolve_margins(rng: random.Random, s: dict, rulebook: dict) -> bool:
    """Drop entities whose measured values sit too close to a threshold."""
    for _ in range(6):
        res = R.evaluate(s, rulebook)
        probs = R.margin_problems(s, rulebook, res)
        if not probs:
            return True
        for pr in probs:
            ent = pr["entity"]
            for key in ("workers", "pallets"):
                s[key] = [e for e in s[key] if e["id"] != ent]
            if pr["rule"] == "EXIT-CLR":
                zone_exit = next(e for e in s["exits"] if e["id"] == ent)
                c = R.param(rulebook, "EXIT-CLR", "clearance")
                zone = G.exit_zone(zone_exit, c)
                s["pallets"] = [pl for pl in s["pallets"] if G.rect(pl).distance(zone) > 0.5]
            if pr["rule"] == "EXT-CLR":
                x = next(e for e in s["extinguishers"] if e["id"] == ent)
                s["pallets"] = [pl for pl in s["pallets"] if abs(G.rect(pl).distance(Point(x["x"], x["y"])) - R.param(rulebook, "EXT-CLR", "clearance")) >= 0.25]
    return not R.margin_problems(s, rulebook, R.evaluate(s, rulebook))


def move_worker(scene: dict, worker_id: str, x: float, y: float) -> dict:
    s = copy.deepcopy(scene)
    for w in s["workers"]:
        if w["id"] == worker_id:
            w["x"], w["y"] = round(x, 2), round(y, 2)
    return s
