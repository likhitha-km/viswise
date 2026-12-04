"""Geometry helpers over the scene graph (all units in metres, y grows downward)."""
from __future__ import annotations

import math
from functools import lru_cache

import networkx as nx
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.prepared import prep

FORK_BODY_L = 2.3
FORK_BODY_W = 1.2
FORK_TINE_L = 1.1
WALK_CLEARANCE = 0.35  # half shoulder width plus a little room


def rect(r: dict) -> Polygon:
    return box(r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"])


def _oriented(cx: float, cy: float, length: float, width: float, heading: float, offset: float = 0.0) -> Polygon:
    a = math.radians(heading)
    ux, uy = math.cos(a), math.sin(a)
    vx, vy = -uy, ux
    cx2, cy2 = cx + ux * offset, cy + uy * offset
    hl, hw = length / 2, width / 2
    pts = [
        (cx2 + ux * hl + vx * hw, cy2 + uy * hl + vy * hw),
        (cx2 + ux * hl - vx * hw, cy2 + uy * hl - vy * hw),
        (cx2 - ux * hl - vx * hw, cy2 - uy * hl - vy * hw),
        (cx2 - ux * hl + vx * hw, cy2 - uy * hl + vy * hw),
    ]
    return Polygon(pts)


def forklift_body(f: dict) -> Polygon:
    return _oriented(f["x"], f["y"], FORK_BODY_L, FORK_BODY_W, f["heading"])


def forklift_footprint(f: dict) -> Polygon:
    body = forklift_body(f)
    tines = _oriented(f["x"], f["y"], FORK_TINE_L, FORK_BODY_W * 0.8, f["heading"], offset=FORK_BODY_L / 2 + FORK_TINE_L / 2)
    return unary_union([body, tines]).convex_hull


def forklift_front(f: dict, ahead: float) -> tuple[float, float]:
    a = math.radians(f["heading"])
    d = FORK_BODY_L / 2 + FORK_TINE_L + ahead
    return f["x"] + math.cos(a) * d, f["y"] + math.sin(a) * d


def exit_zone(e: dict, depth: float) -> Polygon:
    half = e["width"] / 2 + 0.25
    x, y = e["x"], e["y"]
    if e["side"] == "top":
        return box(x - half, y, x + half, y + depth)
    if e["side"] == "bottom":
        return box(x - half, y - depth, x + half, y)
    if e["side"] == "left":
        return box(x, y - half, x + depth, y + half)
    return box(x - depth, y - half, x, y + half)


def exit_inside_point(e: dict, inset: float = 0.5) -> tuple[float, float]:
    x, y = e["x"], e["y"]
    return {
        "top": (x, y + inset),
        "bottom": (x, y - inset),
        "left": (x + inset, y),
        "right": (x - inset, y),
    }[e["side"]]


def worker_point(w: dict) -> Point:
    return Point(w["x"], w["y"])


def dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def blockers(scene: dict) -> list[Polygon]:
    out = [rect(r) for r in scene["racks"]]
    out += [rect(p) for p in scene["pallets"]]
    out += [forklift_footprint(f) for f in scene["forklifts"] if not f["moving"]]
    return out


class RouteFinder:
    """Exact shortest walking routes on a visibility graph around buffered obstacles."""

    def __init__(self, scene: dict):
        self.scene = scene
        floor = box(0, 0, scene["w"], scene["h"])
        obs = [b.buffer(WALK_CLEARANCE, join_style=2) for b in blockers(scene)]
        obs_union = unary_union(obs) if obs else Polygon()
        self.free = floor.buffer(-0.3, join_style=2).difference(obs_union)
        self._free_p = prep(self.free)
        node_src = [b.buffer(WALK_CLEARANCE + 0.06, join_style=2) for b in blockers(scene)]
        nodes: list[tuple[float, float]] = []
        for poly in node_src:
            for c in list(poly.exterior.coords)[:-1]:
                if self._free_p.contains(Point(c)):
                    nodes.append((round(c[0], 3), round(c[1], 3)))
        self.base_nodes = list(dict.fromkeys(nodes))
        self.graph = nx.Graph()
        for n in self.base_nodes:
            self.graph.add_node(n)
        for i, a in enumerate(self.base_nodes):
            for b in self.base_nodes[i + 1:]:
                if self._visible(a, b):
                    self.graph.add_edge(a, b, weight=dist(a, b))
        self.exit_points = {e["id"]: exit_inside_point(e) for e in scene["exits"]}
        for eid, p in self.exit_points.items():
            self._attach(("exit", eid), p)

    def _visible(self, a, b) -> bool:
        if a == b:
            return True
        return self._free_p.contains(LineString([a, b]))

    def _attach(self, key, p) -> None:
        self.graph.add_node(key, pos=p)
        for n in self.base_nodes:
            if self._visible(p, n):
                self.graph.add_edge(key, n, weight=dist(p, n))

    def walkable(self, p: tuple[float, float]) -> bool:
        return self._free_p.contains(Point(p))

    def routes_from(self, p: tuple[float, float]) -> dict[str, dict]:
        """Walking distance and path from point p to every exit."""
        key = ("probe", p)
        g = self.graph
        g.add_node(key, pos=p)
        for n in self.base_nodes:
            if self._visible(p, n):
                g.add_edge(key, n, weight=dist(p, n))
        for eid, ep in self.exit_points.items():
            if self._visible(p, ep):
                g.add_edge(key, ("exit", eid), weight=dist(p, ep))
        out: dict[str, dict] = {}
        try:
            lengths, paths = nx.single_source_dijkstra(g, key, weight="weight")
        finally:
            g.remove_node(key)
        for eid, ep in self.exit_points.items():
            k = ("exit", eid)
            if k in lengths:
                pts = [p] + [n if isinstance(n, tuple) and not isinstance(n[0], str) else None for n in paths[k][1:-1]] + [ep]
                pts = [q for q in pts if q is not None]
                out[eid] = {"distance": round(lengths[k], 3), "path": [[round(x, 3), round(y, 3)] for x, y in pts]}
            else:
                out[eid] = {"distance": math.inf, "path": []}
        return out


@lru_cache(maxsize=64)
def _cached_finder(key: str, scene_json: str) -> RouteFinder:  # pragma: no cover - thin cache
    import json

    return RouteFinder(json.loads(scene_json))


def route_finder(scene: dict) -> RouteFinder:
    import json

    s = json.dumps({k: scene[k] for k in ("w", "h", "racks", "pallets", "forklifts", "exits")}, sort_keys=True)
    return _cached_finder(str(hash(s)), s)
