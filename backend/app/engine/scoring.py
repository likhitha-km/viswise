"""Deterministic answer parsing and scoring. No model is ever used to grade another model."""
from __future__ import annotations

import json
import re

from .catalog import RULES

ID_RE = re.compile(r"\b([WFPSXE])\s*-?\s*(\d{1,2})\b", re.I)
REFUSAL_RE = re.compile(r"\b(i can(no|')t|i am unable|i'm unable|unable to (help|assist|analy[sz]e)|i won't|as an ai)\b", re.I)


def _strip_fences(text: str) -> str:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*```$", "", t)
    return t.strip()


def _first_object(text: str) -> str | None:
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
        start = text.find("{", start + 1)
    return None


def parse(raw: str | None) -> dict:
    if raw is None or not str(raw).strip():
        return {"status": "empty", "answer": None, "ids": [], "reason": ""}
    text = _strip_fences(str(raw))
    obj = None
    status = "ok"
    try:
        obj = json.loads(text)
    except Exception:
        frag = _first_object(text)
        if frag:
            try:
                obj = json.loads(frag)
                status = "recovered"
            except Exception:
                try:
                    obj = json.loads(re.sub(r",\s*([}\]])", r"\1", frag.replace("'", '"')))
                    status = "recovered"
                except Exception:
                    obj = None
    if isinstance(obj, dict):
        ans = obj.get("answer", obj.get("verdict", obj.get("value")))
        ids = obj.get("ids", [])
        return {"status": status, "answer": ans, "ids": ids if isinstance(ids, list) else [ids], "reason": str(obj.get("reason", ""))[:600]}
    if REFUSAL_RE.search(text):
        return {"status": "refusal", "answer": None, "ids": [], "reason": text[:300]}
    return {"status": "unreadable", "answer": text[:200], "ids": [], "reason": text[:300]}


def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "y", "violation", "present", "1"):
            return True
        if s in ("false", "no", "n", "compliant", "none", "absent", "0"):
            return False
    return None


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:\.\d+)?", v)
        return float(m.group()) if m else None
    return None


def _norm_id(v) -> str | None:
    if v is None:
        return None
    m = ID_RE.search(str(v))
    return f"{m.group(1).upper()}{int(m.group(2))}" if m else None


def _id_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        if v.strip().lower() in ("", "none", "[]", "no one", "nobody"):
            return []
        return sorted({f"{a.upper()}{int(b)}" for a, b in ID_RE.findall(v)})
    if isinstance(v, (list, tuple)):
        out = set()
        for item in v:
            nid = _norm_id(item)
            if nid:
                out.add(nid)
        return sorted(out)
    return []


def _rule(v) -> str | None:
    if v is None:
        return None
    s = re.sub(r"[^A-Z]", "", str(v).upper())
    for code in RULES:
        if re.sub(r"[^A-Z]", "", code) == s:
            return code
    for code in RULES:
        if re.sub(r"[^A-Z]", "", code) in s:
            return code
    return None


def _pairs(v) -> list[tuple[str, str]]:
    out = set()
    if not isinstance(v, list):
        return []
    for item in v:
        rule = nid = None
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            rule, nid = _rule(item[0]), _norm_id(item[1])
        elif isinstance(item, dict):
            rule = _rule(item.get("rule") or item.get("code"))
            nid = _norm_id(item.get("id") or item.get("subject"))
        elif isinstance(item, str):
            rule, nid = _rule(item), _norm_id(item)
        if rule and nid:
            out.add((rule, nid))
    return sorted(out)


def _f1(gold: set, pred: set) -> float:
    if not gold and not pred:
        return 1.0
    if not gold or not pred:
        return 0.0
    tp = len(gold & pred)
    if tp == 0:
        return 0.0
    p, r = tp / len(pred), tp / len(gold)
    return 2 * p * r / (p + r)


def score(task: dict, parsed: dict, scene_ids: set[str]) -> dict:
    """Return correct, score in [0, 1], failure key, normalised prediction and hazard outcomes."""
    at = task["answer_type"]
    gold = task["answer"]
    status = parsed["status"]
    if status in ("empty",):
        return {"correct": False, "score": 0.0, "failure": "no_response", "prediction": None, "hazards": []}
    if status == "refusal":
        return {"correct": False, "score": 0.0, "failure": "refusal", "prediction": None, "hazards": []}
    a = parsed["answer"]
    meta = task.get("meta", {})
    res = {"correct": False, "score": 0.0, "failure": None, "prediction": None, "hazards": []}

    def fail(key):
        res["failure"] = key
        return res

    if at == "boolean":
        p = _bool(a)
        res["prediction"] = p
        if p is None:
            return fail("format_failure")
        res["correct"] = p == gold["value"]
        res["score"] = 1.0 if res["correct"] else 0.0
        if not res["correct"]:
            return fail("missed_hazard" if gold["value"] else "false_alarm")
        return res
    if at == "integer":
        p = _num(a)
        res["prediction"] = None if p is None else int(round(p))
        if p is None:
            return fail("format_failure")
        res["correct"] = int(round(p)) == gold["value"]
        res["score"] = 1.0 if res["correct"] else max(0.0, 1 - abs(round(p) - gold["value"]) / max(2, gold["value"] + 1))
        if not res["correct"]:
            return fail("missed_hazard" if gold["value"] > 0 and round(p) == 0 else "miscount")
        return res
    if at == "id":
        p = _norm_id(a)
        res["prediction"] = p
        if p is None:
            return fail("format_failure")
        res["correct"] = p == gold["value"]
        res["score"] = 1.0 if res["correct"] else 0.0
        if not res["correct"]:
            if p not in scene_ids:
                return fail("invented_object")
            if task["category"] == "route" and p == meta.get("straight_line_choice"):
                return fail("route_shortcut")
            return fail("wrong_object")
        return res
    if at == "id_set":
        if a is not None and not isinstance(a, (list, str)):
            return fail("format_failure")
        p = set(_id_list(a))
        g = set(gold["value"])
        res["prediction"] = sorted(p)
        res["score"] = round(_f1(g, p), 4)
        res["correct"] = p == g
        if not res["correct"]:
            if p - scene_ids:
                return fail("invented_object")
            if g and not p:
                return fail("missed_hazard")
            if p and not g:
                return fail("false_alarm")
            return fail("wrong_object")
        return res
    if at == "number":
        p = _num(a)
        res["prediction"] = p
        if p is None:
            return fail("format_failure")
        err = abs(p - gold["value"])
        tol = gold["tolerance"]
        res["correct"] = err <= tol
        res["score"] = round(max(0.0, 1 - max(0.0, err - tol) / (2 * tol)), 4) if not res["correct"] else 1.0
        res["error"] = round(err, 3)
        if not res["correct"]:
            return fail("measurement_error")
        return res
    if at == "verdict_ids":
        p = _bool(a)
        ids = set(_id_list(parsed.get("ids"))) | (set(_id_list(a)) if isinstance(a, list) else set())
        if p is None and ids:
            p = True
        res["prediction"] = {"value": p, "ids": sorted(ids)}
        if p is None:
            return fail("format_failure")
        g = set(gold["ids"])
        if p != gold["value"]:
            res["score"] = 0.0
            return fail("missed_hazard" if gold["value"] else "false_alarm")
        if not gold["value"]:
            res["correct"] = True
            res["score"] = 1.0
            return res
        res["correct"] = ids == g
        res["score"] = 1.0 if res["correct"] else round(0.5 + 0.5 * _f1(g, ids), 4)
        if not res["correct"]:
            if ids - scene_ids:
                return fail("invented_object")
            return fail("wrong_object")
        return res
    if at == "rule_code":
        p = _rule(a)
        res["prediction"] = p
        if p is None:
            return fail("format_failure")
        res["correct"] = p == gold["value"]
        res["score"] = 1.0 if res["correct"] else 0.0
        if not res["correct"]:
            return fail("wrong_priority" if p in meta.get("present", []) else "false_alarm")
        return res
    if at == "violation_set":
        if not isinstance(a, list):
            if isinstance(a, str) and a.strip().lower() in ("none", "compliant", "[]"):
                a = []
            else:
                return fail("format_failure")
        p = set(_pairs(a))
        g = {tuple(x) for x in gold["value"]}
        res["prediction"] = [list(x) for x in sorted(p)]
        res["score"] = round(_f1(g, p), 4)
        res["correct"] = p == g
        res["hazards"] = [{"rule": r, "id": i, "caught": (r, i) in p} for r, i in sorted(g)]
        res["false_pairs"] = [list(x) for x in sorted(p - g)]
        if not res["correct"]:
            if {i for _, i in p} - scene_ids:
                return fail("invented_object")
            if g and not p:
                return fail("missed_hazard")
            if p and not g:
                return fail("false_alarm")
            return fail("incomplete_audit")
        return res
    return fail("format_failure")
