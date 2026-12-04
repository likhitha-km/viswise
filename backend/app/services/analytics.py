"""Results analytics, head-to-head comparison and the deployment readiness verdict."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select

from ..engine import catalog as C
from ..engine import stats as S
from ..models import Evaluation, ModelEntry, Response, Scene, Suite, Task, now

HAZARD_NAMES = {code: spec["name"] for code, spec in C.RULES.items()}


def _acc(rs: list) -> dict:
    n = len(rs)
    k = sum(1 for r in rs if r.correct)
    lo, hi = S.wilson(k, n)
    return {"n": n, "correct": k, "acc": round(k / n, 4) if n else None, "ci": [round(lo, 4), round(hi, 4)]}


def _hazard_outcomes(task: Task, resp: Response):
    """Yield (rule, positive, flagged) tuples for recall and false-alarm statistics."""
    m = task.meta or {}
    hz = m.get("hazard")
    p = resp.prediction
    at = task.answer_type
    if at == "violation_set":
        for h in (resp.detail or {}).get("hazards", []):
            yield h["rule"], True, bool(h["caught"])
        return
    if not hz or resp.failure in ("format_failure",):
        return
    pos = bool(m.get("positive"))
    flagged = None
    if at == "boolean":
        flagged = p is True
    elif at == "verdict_ids" and isinstance(p, dict):
        flagged = p.get("value") is True
    elif at == "id_set" and isinstance(p, list):
        flagged = len(p) > 0
    elif at == "integer" and isinstance(p, (int, float)) and not isinstance(p, bool):
        flagged = p > 0
    if resp.failure in ("no_response", "refusal"):
        flagged = False
    if flagged is None:
        return
    yield hz, pos, flagged


def compute(db, ev: Evaluation) -> dict:
    suite = db.get(Suite, ev.suite_id)
    rb = suite.rulebook_snapshot
    policy = {**C.DEFAULT_POLICY, **(rb.get("policy") or {})}
    tasks = {t.id: t for t in db.execute(select(Task).where(Task.suite_id == suite.id, Task.status == "valid")).scalars()}
    envs = {sc.id: sc.env for sc in db.execute(select(Scene.id, Scene.env).where(Scene.suite_id == suite.id))}
    by_local = {t.local: t for t in tasks.values()}
    resp = db.execute(select(Response).where(Response.evaluation_id == ev.id)).scalars().all()
    entries = {m.id: m for m in db.execute(select(ModelEntry).where(ModelEntry.id.in_(ev.model_ids))).scalars()}
    per_model: dict[str, list[Response]] = defaultdict(list)
    for r in resp:
        if r.task_id in tasks:
            per_model[r.model_entry_id].append(r)
    blind_acc = None
    for mid, m in entries.items():
        if m.provider == "baseline" and m.model_id == "text_only" and per_model.get(mid):
            rs = [r for r in per_model[mid] if r.failure != "no_response"]
            if rs:
                blind_acc = sum(r.correct for r in rs) / len(rs)
    models_out = []
    for mid in ev.model_ids:
        m = entries.get(mid)
        if m is None:
            continue
        rs = per_model.get(mid, [])
        out = {"id": mid, "name": m.display_name, "provider": m.provider, "model_id": m.model_id, "kind": m.kind}
        out.update(_acc(rs))
        out["mean_score"] = round(sum(r.score for r in rs) / len(rs), 4) if rs else None
        groups = {"by_category": lambda t: t.category, "by_capability": lambda t: C.CATEGORIES[t.category]["capability"], "by_band": lambda t: t.band,
                  "by_view": lambda t: t.view, "by_condition": lambda t: t.condition, "by_env": lambda t: envs.get(t.scene_id, "warehouse")}
        for gname, fn in groups.items():
            g: dict[str, list] = defaultdict(list)
            for r in rs:
                g[fn(tasks[r.task_id])].append(r)
            out[gname] = {k: _acc(v) for k, v in g.items()}
        heat: dict = defaultdict(dict)
        hg: dict = defaultdict(list)
        for r in rs:
            t = tasks[r.task_id]
            hg[(C.CATEGORIES[t.category]["capability"], t.band)].append(r)
        for (cap, band), v in hg.items():
            heat[cap][band] = _acc(v)
        out["heat"] = heat
        # hazards
        hz: dict = defaultdict(lambda: {"positives": 0, "caught": 0, "negatives": 0, "false_alarms": 0})
        for r in rs:
            for rule, pos, flagged in _hazard_outcomes(tasks[r.task_id], r):
                h = hz[rule]
                if pos:
                    h["positives"] += 1
                    h["caught"] += int(flagged)
                else:
                    h["negatives"] += 1
                    h["false_alarms"] += int(flagged)
        hazards = {}
        tp = tpos = fa = fneg = 0
        for rule, h in hz.items():
            lo, hi = S.wilson(h["caught"], h["positives"])
            hazards[rule] = {**h, "name": HAZARD_NAMES.get(rule, rule), "severity": rb["rules"].get(rule, {}).get("severity", "medium"),
                             "recall": round(h["caught"] / h["positives"], 4) if h["positives"] else None, "ci": [round(lo, 4), round(hi, 4)],
                             "false_alarm_rate": round(h["false_alarms"] / h["negatives"], 4) if h["negatives"] else None}
            tp += h["caught"]
            tpos += h["positives"]
            fa += h["false_alarms"]
            fneg += h["negatives"]
        out["hazards"] = hazards
        out["recall"] = round(tp / tpos, 4) if tpos else None
        out["false_alarm_rate"] = round(fa / fneg, 4) if fneg else None
        # twins
        rmap = {r.task_id: r for r in rs}
        tw: dict = defaultdict(lambda: {"pairs": 0, "consistent": 0})
        for t in tasks.values():
            if not t.twin_of or t.twin_kind in (None, "base"):
                continue
            base = by_local.get(t.twin_of)
            if base is None or base.id not in rmap or t.id not in rmap:
                continue
            tw[t.twin_kind]["pairs"] += 1
            tw[t.twin_kind]["consistent"] += int(rmap[base.id].correct and rmap[t.id].correct)
        out["twins"] = {k: {**v, "rate": round(v["consistent"] / v["pairs"], 4) if v["pairs"] else None} for k, v in tw.items()}
        pairs = sum(v["pairs"] for v in tw.values())
        out["twin_consistency"] = round(sum(v["consistent"] for v in tw.values()) / pairs, 4) if pairs else None
        fails: dict = defaultdict(int)
        for r in rs:
            if r.failure:
                fails[r.failure] += 1
        out["failures"] = dict(sorted(fails.items(), key=lambda kv: -kv[1]))
        usable = [r for r in rs if r.failure not in ("format_failure", "no_response", "refusal")]
        out["format_reliability"] = round(len(usable) / len(rs), 4) if rs else None
        traps = [r for r in rs if tasks[r.task_id].category == "route" and tasks[r.task_id].meta.get("trap")]
        out["route_traps"] = {"n": len(traps), "fell": sum(1 for r in traps if r.failure == "route_shortcut")}
        errs = [abs(tasks[r.task_id].answer["value"] - r.prediction) for r in rs if tasks[r.task_id].answer_type == "number" and isinstance(r.prediction, (int, float)) and not isinstance(r.prediction, bool)]
        out["measurement_mae"] = round(sum(errs) / len(errs), 3) if errs else None
        lat = [r.latency_ms for r in rs if r.latency_ms]
        out["latency_p50"] = S.percentile(lat, 0.5)
        out["latency_p95"] = S.percentile(lat, 0.95)
        out["cost"] = round(sum(r.cost_usd for r in rs), 5)
        out["cost_per_correct"] = round(out["cost"] / out["correct"], 6) if out.get("correct") else None
        out["tokens"] = sum(r.tokens_in + r.tokens_out for r in rs)
        out["eyes_gap"] = round(out["acc"] - blind_acc, 4) if (blind_acc is not None and out["acc"] is not None and not (m.provider == "baseline")) else None
        out["readiness"] = readiness(out, rb, policy)
        models_out.append(out)
    compare = []
    for i, a in enumerate(models_out):
        for b in models_out[i + 1:]:
            ra = {r.task_id: r.correct for r in per_model.get(a["id"], [])}
            rbm = {r.task_id: r.correct for r in per_model.get(b["id"], [])}
            shared = set(ra) & set(rbm)
            bb = sum(1 for t in shared if ra[t] and not rbm[t])
            cc = sum(1 for t in shared if rbm[t] and not ra[t])
            p = S.mcnemar_exact(bb, cc)
            compare.append({"a": a["id"], "b": b["id"], "shared": len(shared), "a_only": bb, "b_only": cc, "p_value": round(p, 5),
                            "significant": p < 0.05 and len(shared) >= 10, "leader": a["id"] if bb > cc else (b["id"] if cc > bb else None)})
    return {"models": models_out, "compare": compare, "blind_accuracy": round(blind_acc, 4) if blind_acc is not None else None,
            "tasks": len(tasks), "policy": policy, "generated_at": now().isoformat()}


def readiness(m: dict, rb: dict, policy: dict) -> dict:
    margin = float(policy.get("oversight_margin", 0.15))
    items = []
    for code, cfg in rb["rules"].items():
        if not cfg.get("enabled"):
            continue
        sev = cfg["severity"]
        h = m["hazards"].get(code)
        if sev not in ("critical", "high"):
            continue
        target = float(policy["critical_min_recall"] if sev == "critical" else policy["high_min_recall"])
        if not h or not h["positives"]:
            items.append({"rule": code, "name": HAZARD_NAMES[code], "severity": sev, "status": "untested", "target": target, "recall": None, "ci": None, "n": 0,
                          "reason": f"No {HAZARD_NAMES[code].lower()} hazards were in this test, so it was not measured."})
            continue
        rec, lo = h["recall"], h["ci"][0]
        if lo >= target:
            st = "ready"
        elif rec >= target - margin:
            st = "oversight"
        else:
            st = "not_ready"
        limited = h["positives"] < 8
        reason = f"Caught {h['caught']} of {h['positives']} {HAZARD_NAMES[code].lower()} hazards ({rec:.0%}); the target is {target:.0%}."
        if limited:
            reason += " Few examples, so treat this as early evidence."
        items.append({"rule": code, "name": HAZARD_NAMES[code], "severity": sev, "status": st, "target": target, "recall": rec, "ci": h["ci"], "n": h["positives"],
                      "limited": limited, "reason": reason})
    checks = []

    def chk(key, label, value, target, higher=True, fmt="{:.0%}"):
        if value is None:
            checks.append({"key": key, "label": label, "status": "untested", "value": None, "target": target,
                           "reason": f"{label} was not measured in this test."})
            return
        good = value >= target if higher else value <= target
        near = (value >= target - margin) if higher else (value <= target + margin)
        st = "ready" if good else ("oversight" if near else "not_ready")
        reason = f"{label}: {fmt.format(value)} (target {'at least' if higher else 'at most'} {fmt.format(target)})."
        checks.append({"key": key, "label": label, "status": st, "value": value, "target": target, "reason": reason})

    chk("false_alarms", "False alarms on safe scenes", m.get("false_alarm_rate"), float(policy["max_false_alarm_rate"]), higher=False)
    chk("twins", "Consistency across twins", m.get("twin_consistency"), float(policy["min_twin_consistency"]))
    chk("format", "Usable answers", m.get("format_reliability"), float(policy["min_format_reliability"]))
    statuses = [i["status"] for i in items] + [c["status"] for c in checks]
    critical_bad = any(i["status"] == "not_ready" and i["severity"] == "critical" for i in items)
    if critical_bad or "not_ready" in statuses:
        verdict = "not_ready"
    elif "oversight" in statuses:
        verdict = "oversight"
    elif all(s == "untested" for s in statuses):
        verdict = "untested"
    else:
        verdict = "ready"
    headline = {
        "ready": "Ready for deployment against this rulebook.",
        "oversight": "Usable only with a person checking its alerts.",
        "not_ready": ("Not ready. It misses hazards your policy cannot accept." if any(i["status"] == "not_ready" for i in items)
                      else "Not ready. It falls short on a reliability check your policy requires."),
        "untested": "Not enough evidence to decide.",
    }[verdict]
    return {"verdict": verdict, "headline": headline, "hazards": items, "checks": checks}
