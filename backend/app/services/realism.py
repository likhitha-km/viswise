"""Real-world check: do generated tests rank models the way the site's own photos do?

Both results come from the same scoring code. Only models tested on both are compared, and reference
models are left out, because their order (random guessing last) would agree trivially.
"""
from __future__ import annotations

import math

CLOSE = 0.03  # score differences smaller than this are always treated as a tie
GAP = 0.15  # a hazard is flagged when the two tests differ by more than this
MIN_PHOTO_TASKS = 10  # below this, one question moves a score by over ten points: no verdict


def _beyond_chance(pa: float, na: int, pb: float, nb: int) -> bool:
    """True when the gap between two scores is larger than one standard error of the difference."""
    se = math.sqrt(pa * (1 - pa) / max(na, 1) + pb * (1 - pb) / max(nb, 1))
    return abs(pa - pb) >= max(CLOSE, se)


def _real(summary: dict) -> dict:
    return {m["id"]: m for m in (summary or {}).get("models", []) if m.get("provider") not in ("baseline", "human") and m.get("n")}


def shared_models(a: dict, b: dict) -> list[str]:
    ra, rb = _real(a), _real(b)
    return [k for k in ra if k in rb]


def compare(gen: dict, photo: dict, photo_tasks: int) -> dict:
    """gen and photo are evaluation summaries; photo_tasks is the number of checked photo questions."""
    g, p = _real(gen), _real(photo)
    ids = [k for k in g if k in p]
    models = []
    for k in ids:
        a, b = g[k], p[k]
        models.append({"id": k, "name": a["name"], "generated": a["acc"], "photos": b["acc"], "gap": round(b["acc"] - a["acc"], 4),
                       "generated_n": a["n"], "photos_n": b["n"], "generated_hazards": a.get("recall"), "photos_hazards": b.get("recall"),
                       "generated_verdict": a["readiness"]["verdict"], "photos_verdict": b["readiness"]["verdict"]})
    pairs = []
    for i, a in enumerate(models):
        for b in models[i + 1:]:
            dg, dp = a["generated"] - b["generated"], a["photos"] - b["photos"]
            if not (_beyond_chance(a["generated"], a["generated_n"], b["generated"], b["generated_n"])
                    and _beyond_chance(a["photos"], a["photos_n"], b["photos"], b["photos_n"])):
                state = "close"
            else:
                state = "same" if (dg > 0) == (dp > 0) else "different"
            pairs.append({"a": a["id"], "b": b["id"], "state": state,
                          "generated_leader": a["id"] if dg > 0 else b["id"], "photos_leader": a["id"] if dp > 0 else b["id"]})
    decided = [x for x in pairs if x["state"] != "close"]
    same = sum(1 for x in decided if x["state"] == "same")
    # rank correlation over decided pairs (Kendall's tau, ties left out)
    tau = round((same - (len(decided) - same)) / len(decided), 3) if decided else None
    hazards = []
    for code in sorted(set().union(*[set(m.get("hazards", {})) for m in g.values()] or [set()])):
        gr = [g[k]["hazards"][code]["recall"] for k in ids if (g[k].get("hazards", {}).get(code) or {}).get("positives")]
        pr = [p[k]["hazards"][code]["recall"] for k in ids if (p[k].get("hazards", {}).get(code) or {}).get("positives")]
        if not gr or not pr:
            continue
        mg, mp = sum(gr) / len(gr), sum(pr) / len(pr)
        n_photo = max(p[k]["hazards"][code]["positives"] for k in ids if (p[k].get("hazards", {}).get(code) or {}).get("positives"))
        hazards.append({"rule": code, "name": g[ids[0]]["hazards"][code]["name"] if code in g[ids[0]].get("hazards", {}) else code,
                        "generated": round(mg, 4), "photos": round(mp, 4), "gap": round(mp - mg, 4), "photo_examples": n_photo,
                        "flag": "easier" if mg - mp > GAP else ("harder" if mp - mg > GAP else None)})
    offset = round(sum(m["gap"] for m in models) / len(models), 4) if models else None
    if len(models) < 2:
        status = "not_enough"
    elif photo_tasks < MIN_PHOTO_TASKS:
        status = "too_few_photos"
    elif not decided:
        status = "unclear"
    elif same == len(decided):
        status = "agree"
    elif same / len(decided) >= 2 / 3:
        status = "mostly"
    else:
        status = "disagree"
    verdicts_match = sum(1 for m in models if m["generated_verdict"] == m["photos_verdict"])
    return {"status": status, "models": models, "pairs": pairs, "decided": len(decided), "same": same, "tau": tau, "offset": offset,
            "hazards": hazards, "verdicts_match": verdicts_match, "photo_tasks": photo_tasks, "limited": photo_tasks < 30,
            "headline": _headline(status, same, len(decided), offset, photo_tasks)}


def _headline(status: str, same: int, decided: int, offset: float | None, photo_tasks: int) -> str:
    if status == "not_enough":
        return "Run at least two of the same models on both tests to compare them."
    if status == "too_few_photos":
        return (f"The photo test has only {photo_tasks} checked {'question' if photo_tasks == 1 else 'questions'}, too few to judge the order of models. "
                f"Confirm answers for at least {MIN_PHOTO_TASKS}; the numbers below are shown for reference.")
    if status == "unclear":
        return "The models scored too close together, given the number of questions, to tell whether the two tests agree."
    shift = ""
    if offset is not None and abs(offset) >= CLOSE:
        shift = f" Scores on your photos were {abs(offset) * 100:.0f} points {'lower' if offset < 0 else 'higher'} on average, so read generated scores with that in mind."
    if status == "agree":
        return f"The generated test ranks these models the same way your site photos do ({same} of {decided} {'pair' if decided == 1 else 'pairs'}).{shift}"
    if status == "mostly":
        return f"The generated test mostly ranks these models the way your site photos do ({same} of {decided} {'pair' if decided == 1 else 'pairs'}).{shift}"
    return f"The generated test ranks these models differently from your site photos ({same} of {decided} pairs agree). Rely on the photo results for this site.{shift}"

