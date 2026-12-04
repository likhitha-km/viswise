"""Engine tests: determinism, geometric ground truth, scoring, integrity and statistics."""
import copy
import json

import pytest

from app.engine import catalog as C
from app.engine import pipeline as P
from app.engine import rules as R
from app.engine import scoring as S
from app.engine import stats as ST
from app.engine import validate as V


def rulebook(template="warehouse"):
    t = C.template_copy(template)
    return {"name": t["name"], "version": 1, "rules": t["rules"], "policy": copy.deepcopy(C.DEFAULT_POLICY), "template": template}


def config(scenes=4, **kw):
    cfg = copy.deepcopy(C.DEFAULT_SUITE_CONFIG)
    cfg.update({"scenes": scenes, **kw})
    return cfg


@pytest.fixture(scope="module")
def built():
    rb = rulebook()
    units = list(P.generate(config(6, views=["camera", "plan"], conditions=["clear", "low_light"]), rb, 1234))
    out = []
    cache = {}
    for u in units:
        renders = P.render_unit(u)
        for t in u["tasks"]:
            data, mime, info, sha = renders[(t["scene_key"], t["view"], t["condition"])]
            gates = V.validate_task(t, u["scenes"][t["scene_key"]], rb, data, sha, info, cache)
            out.append({"task": t, "scene": u["scenes"][t["scene_key"]], "image": data, "sha": sha, "info": info, "gates": gates})
    return rb, units, out


def test_generation_is_deterministic():
    rb = rulebook()
    a = [json.dumps([t["question"] for t in u["tasks"]]) for u in P.generate(config(3), rb, 42)]
    b = [json.dumps([t["question"] for t in u["tasks"]]) for u in P.generate(config(3), rb, 42)]
    c = [json.dumps([t["question"] for t in u["tasks"]]) for u in P.generate(config(3), rb, 43)]
    assert a == b
    assert a != c


def test_renders_are_byte_identical():
    rb = rulebook()
    u1 = next(P.generate(config(1), rb, 7))
    u2 = next(P.generate(config(1), rb, 7))
    r1, r2 = P.render_unit(u1), P.render_unit(u2)
    assert {k: v[3] for k, v in r1.items()} == {k: v[3] for k, v in r2.items()}


def test_nearly_every_task_passes_the_gate(built):
    _, _, out = built
    ok = sum(1 for o in out if all(g["ok"] for g in o["gates"].values()))
    assert len(out) > 20
    assert ok / len(out) >= 0.9


def test_answers_recompute_from_geometry(built):
    rb, _, out = built
    for o in out:
        if not all(g["ok"] for g in o["gates"].values()):
            continue
        again = V.recompute(o["task"], o["scene"], rb)
        if again is not None:
            assert again == o["task"]["answer"], o["task"]["question"]


def test_separation_rule_follows_its_parameter(built):
    rb, units, _ = built
    scene = next(iter(units[0]["scenes"].values()))
    loose = copy.deepcopy(rb)
    loose["rules"]["SEP-FORK"]["params"]["distance"] = 0.5
    tight = copy.deepcopy(rb)
    tight["rules"]["SEP-FORK"]["params"]["distance"] = 40.0
    n_loose = len([v for v in R.evaluate(scene, loose)["violations"] if v["rule"] == "SEP-FORK"])
    n_tight = len([v for v in R.evaluate(scene, tight)["violations"] if v["rule"] == "SEP-FORK"])
    assert n_tight >= n_loose
    if R.moving_forklifts(scene) and scene["workers"]:
        assert n_tight > 0


def test_integrity_check_catches_planted_faults(built):
    rb, _, out = built
    samples = [{"task": {**o["task"], "id": o["task"]["local"], "tags": o["info"]["tags"]}, "scene": o["scene"], "image": o["image"],
                "sha": o["sha"], "info": o["info"]} for o in out if all(g["ok"] for g in o["gates"].values())][:24]
    res = V.integrity_check(samples, rb, seed=7)
    assert res["total"] > 0
    assert res["caught"] == res["total"]


def test_tampered_image_fails_render_gate(built):
    rb, _, out = built
    o = next(o for o in out if all(g["ok"] for g in o["gates"].values()))
    gates = V.validate_task(o["task"], o["scene"], rb, o["image"] + b"x", o["sha"], o["info"], {})
    assert not gates["render"]["ok"]


@pytest.mark.parametrize("raw,status", [
    ('{"answer": true, "reason": "x"}', "ok"),
    ('```json\n{"answer": 3}\n```', "ok"),
    ('Sure! Here you go: {"answer": "W2", "ids": ["W2"]} hope that helps', "recovered"),
    ("", "empty"),
    ("I can't help with identifying people in images.", "refusal"),
])
def test_parse_is_robust(raw, status):
    assert S.parse(raw)["status"] == status


def test_scoring_boolean_and_failure_labels():
    t = {"answer_type": "boolean", "answer": {"value": True}, "meta": {"hazard": "PPE-HAT", "positive": True}}
    right = S.score(t, S.parse('{"answer": true}'), {"W1"})
    wrong = S.score(t, S.parse('{"answer": false}'), {"W1"})
    assert right["correct"] and right["score"] == 1.0
    assert not wrong["correct"] and wrong["failure"] == "missed_hazard"


def test_scoring_measurement_tolerance():
    t = {"answer_type": "number", "answer": {"value": 4.0, "tolerance": 0.5}, "meta": {}}
    assert S.score(t, S.parse('{"answer": 4.4}'), set())["correct"]
    far = S.score(t, S.parse('{"answer": 6.0}'), set())
    assert not far["correct"] and far["failure"] == "measurement_error" and 0 <= far["score"] < 1


def test_wilson_interval_contains_rate():
    lo, hi = ST.wilson(45, 50)
    assert 0 < lo < 0.9 < hi <= 1
    assert ST.wilson(0, 0) == (0.0, 1.0) or ST.wilson(0, 0)[1] >= ST.wilson(0, 0)[0]


def test_mcnemar_symmetry():
    assert ST.mcnemar_exact(10, 2) == pytest.approx(ST.mcnemar_exact(2, 10))
    assert ST.mcnemar_exact(20, 1) < 0.05
    assert ST.mcnemar_exact(5, 5) > 0.5


def _as_reply(task):
    a = task["answer"]
    if task["answer_type"] == "verdict_ids":
        return json.dumps({"answer": a["value"], "ids": a["ids"]})
    return json.dumps({"answer": a["value"]})


def test_oracle_scores_perfectly_and_mutants_fail(built):
    """The scorer must accept every reference answer and reject a deliberately wrong one."""
    _, _, out = built
    checked = 0
    for o in out:
        t, scene = o["task"], o["scene"]
        ids = V.scene_ids(scene)
        right = S.score(t, S.parse(_as_reply(t)), ids)
        assert right["correct"] and right["score"] == 1.0, (t["category"], t["answer"])
        wrong_task = {**t, "answer": V._wrong(t["answer"], t["answer_type"], scene)}
        wrong = S.score(t, S.parse(_as_reply(wrong_task)), ids)
        assert not wrong["correct"], (t["category"], t["answer"], wrong_task["answer"])
        checked += 1
    assert checked > 20


# --------------------------------------------------------------------------------------
# Angled wall camera and the added camera conditions
# --------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def angled():
    rb = rulebook("dock")
    cfg = config(8, environments=["dock"], views=["angled"], conditions=["clear", "haze", "dirty_lens", "compression"])
    out, cache = [], {}
    for u in P.generate(cfg, rb, 2026):
        renders = P.render_unit(u)
        for t in u["tasks"]:
            data, mime, info, sha = renders[(t["scene_key"], t["view"], t["condition"])]
            gates = V.validate_task(t, u["scenes"][t["scene_key"]], rb, data, sha, info, cache)
            out.append({"task": t, "scene": u["scenes"][t["scene_key"]], "image": data, "info": info, "gates": gates})
    return rb, out


def test_angled_view_passes_the_gate_and_keeps_exact_answers(angled):
    from app.engine import render as RR
    rb, out = angled
    assert len(out) > 20
    passed = [o for o in out if all(g["ok"] for g in o["gates"].values())]
    assert len(passed) / len(out) >= 0.85, "people hiding each other are set aside, not marked wrong"
    assert not any(o["task"]["category"] == "measurement" for o in out if o["task"]["view"] == "angled"), "no metric estimates without a scale bar"
    assert {o["task"]["condition"] for o in out} > {"clear"}
    for o in [o for o in passed if o["task"]["view"] == "angled"][:10]:
        fr = o["info"]["frame"]
        assert len(fr["H"]) == 9
        # a floor point maps inside the image, and nearer points are drawn larger than far ones
        x, y = o["scene"]["w"] / 2, o["scene"]["h"] / 2
        px, py = RR.to_px(fr, x, y)
        assert 0 < px < fr["width"] and 0 < py < fr["height"]
        assert RR.local_scale(fr, x, o["scene"]["h"] - 1) > RR.local_scale(fr, x, 1)


def test_angled_and_new_conditions_render_identically_each_time():
    from app.engine import render as RR
    rb = rulebook()
    u = next(P.generate(config(1), rb, 99))
    sc = next(iter(u["scenes"].values()))
    for cond in ("clear", "haze", "dirty_lens", "compression"):
        a = RR.render(copy.deepcopy(sc), "angled", cond)[0]
        b = RR.render(copy.deepcopy(sc), "angled", cond)[0]
        assert a == b, cond
    assert RR.render(sc, "camera", "haze")[0] != RR.render(sc, "camera", "clear")[0]


def test_occluded_person_fails_the_probe():
    """If a nearer person hides someone's head, the pixel check notices, so that image's tasks are set aside."""
    from app.engine import render as RR
    rb = rulebook()
    sc = copy.deepcopy(next(iter(next(P.generate(config(1), rb, 5))["scenes"].values())))
    a, b = sc["workers"][0], sc["workers"][1]
    b["x"], b["y"] = a["x"], a["y"] + 0.4  # b stands just in front of a, nearer the camera
    b["hat"], a["hat"] = True, False
    _d, _m, _i, clean = RR.render(sc, "angled", "clear", probe_image=True)
    bad = {(p["entity"], p["check"]) for p in RR.probe(sc, "angled", clean) if not p["ok"]}
    assert (a["id"], "hard hat") in bad or (a["id"], "vest") in bad


def test_realism_check_compares_rankings():
    from app.services import realism as RL

    def summ(accs, recalls):
        return {"models": [{"id": k, "name": k.upper(), "provider": "nebius", "n": 40, "acc": acc, "recall": recalls[k],
                            "hazards": {"SEP-FORK": {"name": "Forklift separation", "positives": 10, "recall": recalls[k]}},
                            "readiness": {"verdict": "ready" if acc > 0.7 else "not_ready"}} for k, acc in accs.items()]
                + [{"id": "rnd", "name": "Random", "provider": "baseline", "n": 40, "acc": 0.3, "readiness": {"verdict": "not_ready"}}]}

    gen = summ({"a": 0.82, "b": 0.64, "c": 0.5}, {"a": 0.9, "b": 0.8, "c": 0.6})
    same = RL.compare(gen, summ({"a": 0.71, "b": 0.55, "c": 0.41}, {"a": 0.5, "b": 0.4, "c": 0.3}), 40)
    assert same["status"] == "agree" and same["same"] == 3 and same["tau"] == 1.0
    assert same["offset"] < 0 and "lower" in same["headline"]
    assert len(same["models"]) == 3, "reference models are left out"
    assert same["hazards"][0]["flag"] == "easier"
    flipped = RL.compare(gen, summ({"a": 0.4, "b": 0.55, "c": 0.7}, {"a": 0.9, "b": 0.8, "c": 0.6}), 12)
    assert flipped["status"] == "disagree" and flipped["tau"] == -1.0 and flipped["limited"]
    close = RL.compare(gen, summ({"a": 0.6, "b": 0.59, "c": 0.61}, {"a": 0.9, "b": 0.8, "c": 0.6}), 40)
    assert close["status"] == "unclear"
    one = RL.compare(summ({"a": 0.8}, {"a": 0.8}), summ({"a": 0.7}, {"a": 0.7}), 40)
    assert one["status"] == "not_enough"
    few = RL.compare(gen, summ({"a": 0.71, "b": 0.55, "c": 0.41}, {"a": 0.5, "b": 0.4, "c": 0.3}), 3)
    assert few["status"] == "too_few_photos" and "only 3" in few["headline"]
    # a gap that chance could explain at this sample size is not counted as an order
    small = summ({"a": 0.6, "b": 0.5, "c": 0.4}, {"a": 0.5, "b": 0.4, "c": 0.3})
    for m in small["models"]:
        m["n"] = 8
    noisy = RL.compare(gen, small, 24)
    assert noisy["decided"] < 3


def test_difficulty_follows_the_requested_mix():
    """Questions are chosen to fit each scene's requested band, with all three views and every condition on."""
    from collections import Counter
    req = C.DEFAULT_SUITE_CONFIG["difficulty_mix"]
    for tpl, seed in (("warehouse", 11), ("dock", 12)):
        got = Counter(t["band"] for u in P.generate(config(24, environments=[tpl]), rulebook(tpl), seed) for t in u["tasks"])
        n = sum(got.values())
        dev = sum(abs(100 * got[b] / n - req[b]) for b in req) / 2
        assert dev <= 20, (tpl, dict(got))
        assert {t for t in got} == {"easy", "medium", "hard", "expert"}
