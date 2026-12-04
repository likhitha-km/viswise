"""Suite generation: scenes, questions, twins and renders, fully determined by a seed."""
from __future__ import annotations

import copy
import hashlib
import math
import random
from typing import Iterator

from shapely.geometry import Point, box
from shapely.ops import nearest_points

from . import geometry as G
from . import questions as Q
from . import render as RR
from . import rules as R
from .catalog import BANDS, CATEGORIES, GENERATOR_VERSION
from .scene import SceneBuildError, build_scene

HARSH = ["low_light", "glare", "noise", "blur", "haze", "dirty_lens", "compression"]
CAMERA_VIEWS = ("camera", "angled")


def scene_seed(suite_seed: int, idx: int, attempt: int = 0) -> int:
    h = hashlib.sha256(f"{suite_seed}:{idx}:{attempt}".encode()).hexdigest()
    return int(h[:8], 16)


def _pick_band(rng: random.Random, mix: dict) -> str:
    total = sum(max(0, mix.get(b, 0)) for b in BANDS) or 1
    r = rng.uniform(0, total)
    acc = 0.0
    for b in BANDS:
        acc += max(0, mix.get(b, 0))
        if r <= acc:
            return b
    return BANDS[-1]


def _pick_condition(rng: random.Random, band: str, allowed: list[str], view: str = "camera") -> str:
    harsh = [c for c in allowed if c != "clear"]
    clear_ok = "clear" in allowed
    if view == "angled":  # the viewpoint is already a source of difficulty, so it takes fewer harsh conditions
        p_harsh = {"easy": 0.0, "medium": 0.15, "hard": 0.45, "expert": 0.85}[band]
    else:
        p_harsh = {"easy": 0.1, "medium": 0.4, "hard": 0.7, "expert": 0.9}[band]
    if harsh and (not clear_ok or rng.random() < p_harsh):
        return rng.choice(harsh)
    return "clear" if clear_ok else rng.choice(allowed)


def threshold_variant(scene: dict, rulebook: dict, rng: random.Random) -> dict | None:
    """Move one worker across the forklift separation limit, so the rule answer flips."""
    if not R.rule_cfg(rulebook, "SEP-FORK"):
        return None
    moving = R.moving_forklifts(scene)
    if not moving or not scene["workers"]:
        return None
    d = R.param(rulebook, "SEP-FORK", "distance")
    base = R.evaluate(scene, rulebook)
    viol = [v["id"] for v in base["violations"] if v["rule"] == "SEP-FORK"]
    if viol:
        target_ids = viol
        wid = rng.choice(viol)
        goal = d + 1.1
    else:
        best = min(((R.worker_fork_distance(w, f), w["id"]) for w in scene["workers"] for f in moving))
        wid = best[1]
        goal = max(0.6, d - 1.1)
    w = next(x for x in scene["workers"] if x["id"] == wid)
    f = min(moving, key=lambda ff: R.worker_fork_distance(w, ff))
    fp = G.forklift_footprint(f)
    on_fp, _ = nearest_points(fp, Point(w["x"], w["y"]))
    dx, dy = w["x"] - on_fp.x, w["y"] - on_fp.y
    n = math.hypot(dx, dy)
    if n < 1e-6:
        dx, dy, n = w["x"] - f["x"], w["y"] - f["y"], math.hypot(w["x"] - f["x"], w["y"] - f["y"]) or 1.0
    base_ang = math.atan2(dy, dx)
    floor = box(0.6, 0.6, scene["w"] - 0.6, scene["h"] - 0.6)
    solids = [G.rect(r).buffer(0.35) for r in scene["racks"]] + [G.rect(p).buffer(0.3) for p in scene["pallets"]]
    solids += [G.forklift_footprint(o).buffer(0.3) for o in scene["forklifts"]]
    for delta in (0, 25, -25, 50, -50, 80, -80, 120, -120, 180):
        a = base_ang + math.radians(delta)
        px, py = on_fp.x + math.cos(a) * goal, on_fp.y + math.sin(a) * goal
        pt = Point(px, py)
        if not floor.contains(pt) or any(sld.contains(pt) for sld in solids):
            continue
        if any(o["id"] != wid and G.dist((o["x"], o["y"]), (px, py)) < 1.2 for o in scene["workers"]):
            continue
        cand = copy.deepcopy(scene)
        for cw in cand["workers"]:
            if cw["id"] == wid:
                cw["x"], cw["y"] = round(px, 2), round(py, 2)
        res = R.evaluate(cand, rulebook)
        if R.margin_problems(cand, rulebook, res):
            continue
        now = {v["id"] for v in res["violations"] if v["rule"] == "SEP-FORK"}
        if bool(now) == bool(viol):
            continue
        cand["variant_of"] = scene.get("seed")
        cand["moved"] = {"worker": wid, "from": [w["x"], w["y"]], "to": [round(px, 2), round(py, 2)]}
        return cand
    return None


def _choose_categories(rng: random.Random, enabled: list[str], n: int) -> list[str]:
    order = enabled[:]
    rng.shuffle(order)
    # keep rarer, harder categories present in most scenes
    return order


def generate(config: dict, rulebook: dict, seed: int) -> Iterator[dict]:
    """Yield one unit per scene: scene graphs, render requests and tasks."""
    rng = random.Random(seed)
    cats = [c for c in config["categories"] if c in CATEGORIES] or list(CATEGORIES)
    views = config.get("views") or ["camera"]
    conds = config.get("conditions") or ["clear"]
    envs = config.get("environments") or ["warehouse"]
    twins = config.get("twins", [])
    twin_rate = float(config.get("twin_rate", 0.3))
    per_scene = int(config.get("questions_per_scene", 4))
    for idx in range(int(config["scenes"])):
        band = _pick_band(rng, config.get("difficulty_mix", {}))
        env = envs[idx % len(envs)] if len(envs) > 1 else envs[0]
        scene = None
        for attempt in range(4):
            sseed = scene_seed(seed, idx, attempt)
            try:
                scene = build_scene(sseed, env, band, rulebook)
                break
            except SceneBuildError:
                continue
        if scene is None:
            continue
        srng = random.Random(scene["seed"] + 1)
        view = views[idx % len(views)] if len(views) > 1 else views[0]
        if view == "angled" and band == "easy" and len(views) > 1:
            view = next(v for v in views[idx % len(views) + 1:] + views if v != "angled")  # easy scenes stay easy
        cond = _pick_condition(srng, band, conds, view) if view in CAMERA_VIEWS else ("clear" if "clear" in conds or srng.random() < 0.7 else _pick_condition(srng, band, conds))
        ctx = Q.Context(scene, rulebook)
        scenes = {f"{idx}": scene}
        tasks: list[dict] = []
        seen: set[str] = set()
        want_threshold = "threshold" in twins and R.rule_cfg(rulebook, "SEP-FORK") and R.moving_forklifts(scene) and srng.random() < min(0.9, twin_rate * 1.6)
        if want_threshold:
            t = Q.q_rule(ctx, srng, code="SEP-FORK")
            if t:
                tasks.append(t)
                seen.add(t["question"])
        # Draft one question of every type for this scene, then keep those whose difficulty is closest to the
        # band this scene was asked for, so the test follows the requested easy-to-expert mix.
        drafts = []
        for cat in _choose_categories(srng, cats, per_scene):
            if view == "angled" and cat == "measurement":
                continue  # metric estimates need a straight-down view with a scale bar
            t = Q.BUILDERS[cat](ctx, srng)
            if t is None or t["question"] in seen:
                continue
            seen.add(t["question"])
            drafts.append(t)
        want = BANDS.index(band)
        fit = [abs(BANDS.index(Q.band_of(Q.difficulty(scene, t, view, cond)[0])) - want) for t in drafts]
        keep = sorted(sorted(range(len(drafts)), key=lambda i: (fit[i], i))[: max(0, per_scene - len(tasks))])
        tasks += [drafts[i] for i in keep]
        out_tasks = []
        for k, t in enumerate(tasks):
            t = dict(t)
            t.update({"local": f"{idx}-{k}", "scene_key": f"{idx}", "view": view, "condition": cond, "twin_kind": None, "twin_of": None})
            out_tasks.append(t)
        # twins
        twin_tasks = []
        for t in list(out_tasks):
            kinds = []
            if "threshold" in twins and t["category"] == "rule" and t["meta"].get("hazard") == "SEP-FORK":
                kinds.append("threshold")
            if "condition" in twins and t["view"] in CAMERA_VIEWS and len(conds) > 1:
                kinds.append("condition")
            if "depiction" in twins:
                kinds.append("depiction")
            if not kinds:
                continue
            force = "threshold" in kinds and want_threshold and t is out_tasks[0]
            if not force and srng.random() > twin_rate:
                continue
            kind = "threshold" if force else srng.choice(kinds)
            tw = None
            if kind == "threshold":
                var = threshold_variant(scene, rulebook, srng)
                if var is None:
                    continue
                key = f"{idx}t"
                scenes[key] = var
                ctx2 = Q.Context(var, rulebook)
                tw = Q.q_rule(ctx2, srng, code="SEP-FORK")
                if tw is None or tw["answer"]["value"] == t["answer"]["value"]:
                    continue
                tw = dict(tw)
                tw.update({"scene_key": key, "view": t["view"], "condition": t["condition"]})
            elif kind == "condition":
                other = [c for c in conds if c != t["condition"]]
                if t["condition"] != "clear" and "clear" in conds:
                    new_c = "clear"
                else:
                    pool = [c for c in other if c in HARSH] or other
                    new_c = srng.choice(pool)
                tw = copy.deepcopy(t)
                tw.update({"condition": new_c})
            else:
                tw = copy.deepcopy(t)
                if t["view"] == "camera":
                    # the same scene seen another way: a drafted plan, or (when chosen) the angled wall camera
                    new_v = srng.choice(["plan", "angled"]) if "angled" in views and t["category"] != "measurement" else "plan"
                else:
                    new_v = "camera"
                tw.update({"view": new_v, "condition": "clear" if new_v == "plan" else t["condition"]})
            tw.update({"local": f"{t['local']}-{kind[0]}", "twin_kind": kind, "twin_of": t["local"]})
            twin_tasks.append(tw)
            t["twin_kind"] = t["twin_kind"] or "base"
        out_tasks += twin_tasks
        for t in out_tasks:
            sc = scenes[t["scene_key"]]
            score, factors = Q.difficulty(sc, t, t["view"], t["condition"])
            if t["twin_kind"] == "threshold":
                score = min(1.0, score + 0.05)
            t["difficulty"] = score
            t["difficulty_factors"] = factors
            t["band"] = Q.band_of(score)
        renders = sorted({(t["scene_key"], t["view"], t["condition"]) for t in out_tasks})
        yield {"idx": idx, "band": band, "env": env, "scenes": scenes, "tasks": out_tasks, "renders": renders}


def render_unit(unit: dict) -> dict:
    """Render every image a unit needs. Returns {(scene_key, view, cond): (bytes, mime, info, sha256)}."""
    out = {}
    for key, view, cond in unit["renders"]:
        data, mime, info, _clean = RR.render(unit["scenes"][key], view, cond)
        out[(key, view, cond)] = (data, mime, info, hashlib.sha256(data).hexdigest())
    return out


def fingerprint(task_signatures: list[str]) -> str:
    h = hashlib.sha256()
    h.update(GENERATOR_VERSION.encode())
    for s in task_signatures:
        h.update(s.encode())
    return h.hexdigest()


def task_signature(task: dict, image_sha: str) -> str:
    import json

    return hashlib.sha256(json.dumps({"q": task["question"], "a": task["answer"], "img": image_sha, "t": task["answer_type"]}, sort_keys=True).encode()).hexdigest()
