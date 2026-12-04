"""Readiness reports: frozen snapshots of an evaluation, printable and shareable by private link."""
from __future__ import annotations

import csv
import io
import json
import re

from fastapi import APIRouter, Depends
from fastapi.responses import Response as HttpResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.security import new_token, token_hash
from ..engine import catalog as C
from ..models import Blob, Evaluation, ModelEntry, Report, Response, Suite, Task
from ..services import audit
from ..services.analytics import compute
from .deps import ApiError, Ctx, ctx, need, rate_limit
from .library import _serve

router = APIRouter(prefix="/api", tags=["reports"])

VERDICT_WORDS = {"ready": "ready for deployment", "oversight": "usable with a person checking alerts", "not_ready": "not ready",
                 "untested": "not yet measurable"}


def _pct(v):
    return "not measured" if v is None else f"{v:.0%}"


def narrative(summary: dict, suite: Suite) -> str:
    models = [m for m in summary.get("models", []) if m["provider"] != "baseline"]
    base = {m["model_id"]: m for m in summary.get("models", []) if m["provider"] == "baseline"}
    n = summary.get("tasks", 0)
    if not models:
        return f"This report covers {n} checked tasks from the test \"{suite.name}\". Only reference models were measured."
    parts = [f"We tested {len(models)} model{'s' if len(models) > 1 else ''} on {n} checked tasks built from the rulebook "
             f"\"{suite.rulebook_snapshot.get('name')}\" (version {suite.rulebook_snapshot.get('version')})."]
    ranked = sorted(models, key=lambda m: (m["acc"] or 0), reverse=True)
    for m in ranked:
        r = m["readiness"]
        misses = [h for h in r["hazards"] if h["status"] == "not_ready"]
        bits = [f"answered {_pct(m['acc'])} correctly"]
        if m.get("recall") is not None:
            bits.append(f"caught {_pct(m['recall'])} of hazards")
        if m.get("false_alarm_rate") is not None:
            bits.append(f"raised false alarms on {_pct(m['false_alarm_rate'])} of safe situations")
        said = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]
        s = f"{m['name']} {said}. Verdict: {VERDICT_WORDS[r['verdict']]}."
        if misses:
            s += " It falls short on " + ", ".join(h["name"].lower() for h in misses[:3]) + "."
        tw = m.get("twins", {}).get("threshold")
        if tw and tw.get("pairs"):
            s += f" When one worker was moved across the separation limit, it stayed right on both versions {_pct(tw['rate'])} of the time."
        if m.get("eyes_gap") is not None:
            s += f" Seeing the image added {m['eyes_gap'] * 100:+.0f} points over a text-only guess."
        parts.append(s)
    rnd = base.get("random")
    if rnd and rnd.get("acc") is not None:
        parts.append(f"For reference, random guessing scored {_pct(rnd['acc'])}.")
    sig = [cp for cp in summary.get("compare", []) if cp["significant"]]
    if sig:
        names = {m["id"]: m["name"] for m in summary["models"]}
        cp = sig[0]
        parts.append(f"The gap between {names[cp['a']]} and {names[cp['b']]} is unlikely to be chance (paired test, p = {cp['p_value']:.3f}).")
    return " ".join(parts)


def _examples(db, ev: Evaluation, limit: int = 12) -> list[dict]:
    names = {m.id: m.display_name for m in db.execute(select(ModelEntry).where(ModelEntry.id.in_(ev.model_ids))).scalars()}
    real = [m.id for m in db.execute(select(ModelEntry).where(ModelEntry.id.in_(ev.model_ids), ModelEntry.provider != "baseline")).scalars()]
    if not real:
        real = ev.model_ids
    rows = db.execute(select(Response, Task).join(Task, Task.id == Response.task_id)
                      .where(Response.evaluation_id == ev.id, Response.correct == False, Response.model_entry_id.in_(real),  # noqa: E712
                             Response.failure.in_(["missed_hazard", "route_shortcut", "false_alarm", "wrong_object", "invented_object", "incomplete_audit", "measurement_error", "miscount"]))
                      .order_by(Task.difficulty.desc())).all()
    out, seen_fail = [], {}
    for r, t in rows:
        if seen_fail.get(r.failure, 0) >= 3 or len(out) >= limit:
            continue
        seen_fail[r.failure] = seen_fail.get(r.failure, 0) + 1
        out.append({"code": t.code, "model": names.get(r.model_entry_id), "question": t.question, "answer_type": t.answer_type, "expected": t.answer, "prediction": r.prediction,
                    "failure": r.failure, "failure_name": C.FAILURES.get(r.failure, {}).get("name"), "category": C.CATEGORIES[t.category]["name"],
                    "image_sha": t.image_sha, "evidence": t.evidence, "frame": t.frame, "reason": (r.parsed or {}).get("reason", "")[:300]})
    return out


# --------------------------------------------------------------------------------------
# Layout: what a report shows and downloads. Stored with the report; the frozen results never change.
# --------------------------------------------------------------------------------------
SECTIONS = ("verdicts", "summary", "recommendation", "scorecard", "charts", "readiness", "examples", "method", "rules", "cost", "notes")
COLUMNS = {"right": "Right", "range": "Likely range", "hazards": "Hazards caught", "false_alarms": "False alarms", "twins": "Twin consistency",
           "usable": "Usable answers", "gain": "Gain from seeing", "cost": "Cost", "cost_per_correct": "Cost per right answer",
           "latency": "Typical reply time", "verdict": "Verdict"}
DEFAULT_LAYOUT = {
    "details": {"prepared_for": "", "prepared_by": "", "site": "", "reference": ""},
    "custom": [],
    "sections": {k: k not in ("recommendation", "notes", "cost") for k in SECTIONS},
    "columns": ["right", "hazards", "false_alarms", "twins", "verdict"],
    "models": [],
    "include_reference": True,
    "max_examples": 6,
    "recommendation": "",
    "notes": "",
    "footer": "",
}


class Custom(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    value: str = Field(default="", max_length=200)


class Details(BaseModel):
    prepared_for: str = Field(default="", max_length=120)
    prepared_by: str = Field(default="", max_length=120)
    site: str = Field(default="", max_length=120)
    reference: str = Field(default="", max_length=60)


class Layout(BaseModel):
    details: Details = Details()
    custom: list[Custom] = Field(default_factory=list, max_length=10)
    sections: dict[str, bool] = Field(default_factory=dict)
    columns: list[str] = Field(default_factory=list, max_length=len(COLUMNS))
    models: list[str] = Field(default_factory=list, max_length=40)
    include_reference: bool = True
    max_examples: int = Field(default=6, ge=0, le=12)
    recommendation: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=4000)
    footer: str = Field(default="", max_length=200)


CHART_METRICS = {"acc": "Right answers", "recall": "Hazards caught", "twin_consistency": "Twins right on both", "format_reliability": "Usable answers"}
BAND_WORDS = {"easy": "Easy", "medium": "Medium", "hard": "Hard", "expert": "Expert"}


def chart_data(snap: dict, models: list[dict]) -> dict:
    """The numbers behind the report's charts, so downloads carry what the page shows."""
    pct = lambda v: "" if v is None else f"{v * 100:.0f}%"
    metrics = {k: v for k, v in CHART_METRICS.items() if any(m.get(k) is not None for m in models)}
    compare = [{"model": m["name"], **{CHART_METRICS[k]: pct(m.get(k)) for k in CHART_METRICS}} for m in models]
    for row in compare:
        for k, v in CHART_METRICS.items():
            if k not in metrics:
                row.pop(v)
    real = [m for m in models if m["provider"] != "baseline"]
    hazards, seen = [], {}
    for m in real:
        for h in (m.get("readiness") or {}).get("hazards", []):
            if h["status"] != "untested":
                seen.setdefault(h["rule"], {"hazard": h["name"], "target": pct(h.get("target")), "caught": {}})
    for m in real:
        for h in (m.get("readiness") or {}).get("hazards", []):
            if h["rule"] in seen:
                seen[h["rule"]]["caught"][m["name"]] = pct(h.get("recall"))
    hazards = list(seen.values())
    photo = snap.get("suite", {}).get("kind") == "photos"
    bands = [] if photo else [b for b in BAND_WORDS if any(((m.get("by_band") or {}).get(b) or {}).get("n") for m in models)]
    by_diff = [{"model": m["name"], **{BAND_WORDS[b]: pct(((m.get("by_band") or {}).get(b) or {}).get("acc")) for b in bands}} for m in models] if len(bands) > 1 else []
    return {"compare": compare, "hazards": hazards, "by_difficulty": by_diff, "bands": bands if by_diff else []}


def layout_of(r: Report) -> dict:
    lay = {**DEFAULT_LAYOUT, **((r.snapshot or {}).get("layout") or {})}
    lay["sections"] = {**DEFAULT_LAYOUT["sections"], **(lay.get("sections") or {})}
    lay["details"] = {**DEFAULT_LAYOUT["details"], **(lay.get("details") or {})}
    return lay


def _clean_layout(body: Layout, snap: dict) -> dict:
    ids = {m["id"] for m in snap["summary"]["models"]}
    d = body.model_dump()
    d["sections"] = {k: bool(d["sections"].get(k, DEFAULT_LAYOUT["sections"][k])) for k in SECTIONS}
    d["columns"] = [c for c in dict.fromkeys(d["columns"]) if c in COLUMNS]
    d["models"] = [m for m in d["models"] if m in ids]
    d["custom"] = [c for c in d["custom"] if c["label"].strip()]
    return d


def _cell(m: dict, col: str):
    pct = lambda v: "" if v is None else f"{v * 100:.0f}%"
    return {"right": pct(m.get("acc")), "range": f"{pct((m.get('ci') or [None, None])[0])} to {pct((m.get('ci') or [None, None])[1])}" if m.get("ci") else "",
            "hazards": pct(m.get("recall")), "false_alarms": pct(m.get("false_alarm_rate")), "twins": pct(m.get("twin_consistency")),
            "usable": pct(m.get("format_reliability")), "gain": "" if m.get("eyes_gap") is None else f"{m['eyes_gap'] * 100:+.0f} pts",
            "cost": "" if m.get("cost") is None else f"${m['cost']:.4f}", "cost_per_correct": "" if m.get("cost_per_correct") is None else f"${m['cost_per_correct']:.4f}",
            "latency": "" if not m.get("latency_p50") else f"{m['latency_p50'] / 1000:.1f} s",
            "verdict": VERDICT_WORDS.get(m["readiness"]["verdict"], "")}[col]


def _chosen_models(snap: dict, lay: dict) -> list[dict]:
    """A chosen list is exactly what was picked; with no list, every model, references only if they are included."""
    ms = snap["summary"]["models"]
    if lay["models"]:
        return [m for m in ms if m["id"] in lay["models"]]
    return ms if lay["include_reference"] else [m for m in ms if m["provider"] != "baseline"]


def export_csv(r: Report) -> str:
    snap, lay = r.snapshot, layout_of(r)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Report", r.title])
    for k, label in (("prepared_for", "Prepared for"), ("prepared_by", "Prepared by"), ("site", "Site"), ("reference", "Reference")):
        if lay["details"].get(k):
            w.writerow([label, lay["details"][k]])
    for c in lay["custom"]:
        w.writerow([c["label"], c["value"]])
    w.writerow(["Test", snap["suite"]["name"]])
    w.writerow(["Rulebook", f"{snap['suite']['rulebook']['name']} version {snap['suite']['rulebook']['version']}"])
    w.writerow(["Finished", snap["evaluation"]["finished_at"][:16]])
    models = _chosen_models(snap, lay)
    cols = lay["columns"] or list(COLUMNS)
    if lay["sections"].get("scorecard", True):
        w.writerow([])
        w.writerow(["Model", "Source"] + [COLUMNS[c] for c in cols])
        for m in models:
            w.writerow([m["name"], "Reference" if m["provider"] == "baseline" else ("Inspector" if m["provider"] == "human" else "Model")] + [_cell(m, c) for c in cols])
    if lay["sections"].get("readiness", True):
        w.writerow([])
        w.writerow(["Model", "Rule", "Severity", "Caught", "Target", "Examples", "Status"])
        for m in models:
            if m["provider"] == "baseline":
                continue
            for h in m["readiness"]["hazards"]:
                w.writerow([m["name"], h["name"], h["severity"], "" if h.get("recall") is None else f"{h['recall'] * 100:.0f}%",
                            f"{h['target'] * 100:.0f}%", h.get("n", ""), h["status"].replace("_", " ")])
    if lay["sections"].get("charts", True):
        ch = chart_data(snap, models)
        w.writerow([])
        w.writerow(["At a glance"])
        heads = [k for k in (ch["compare"][0] if ch["compare"] else {}) if k != "model"]
        w.writerow(["Model"] + heads)
        for row in ch["compare"]:
            w.writerow([row["model"]] + [row[v] for v in heads])
        if ch["hazards"]:
            w.writerow([])
            w.writerow(["Hazard", "Target"] + [m["name"] for m in models if m["provider"] != "baseline"])
            for h in ch["hazards"]:
                w.writerow([h["hazard"], h["target"]] + [h["caught"].get(m["name"], "") for m in models if m["provider"] != "baseline"])
        if ch["by_difficulty"]:
            w.writerow([])
            w.writerow(["Model"] + [BAND_WORDS[b] for b in ch["bands"]])
            for row in ch["by_difficulty"]:
                w.writerow([row["model"]] + [row[BAND_WORDS[b]] for b in ch["bands"]])
    for key, label in (("summary", "Summary"), ("recommendation", "Recommendation"), ("notes", "Notes")):
        text = r.narrative if key == "summary" else lay[key]
        if lay["sections"].get(key) and text:
            w.writerow([])
            w.writerow([label, text])
    if lay["footer"]:
        w.writerow([])
        w.writerow([lay["footer"]])
    return buf.getvalue()


def export_json(r: Report) -> dict:
    snap, lay = r.snapshot, layout_of(r)
    models = _chosen_models(snap, lay)
    out = {"title": r.title, "details": lay["details"], "fields": {c["label"]: c["value"] for c in lay["custom"]},
           "test": snap["suite"]["name"], "rulebook": snap["suite"]["rulebook"]["name"], "rulebook_version": snap["suite"]["rulebook"]["version"],
           "finished_at": snap["evaluation"]["finished_at"], "fingerprint": snap["suite"].get("fingerprint")}
    if lay["sections"].get("summary"):
        out["summary"] = r.narrative
    for key in ("recommendation", "notes"):
        if lay["sections"].get(key) and lay[key]:
            out[key] = lay[key]
    if lay["sections"].get("scorecard", True):
        cols = lay["columns"] or list(COLUMNS)
        out["scorecard"] = [{"model": m["name"], **{COLUMNS[c]: _cell(m, c) for c in cols}} for m in models]
    if lay["sections"].get("readiness", True):
        out["readiness"] = {m["name"]: {"verdict": m["readiness"]["verdict"], "hazards": m["readiness"]["hazards"]} for m in models if m["provider"] != "baseline"}
    if lay["sections"].get("charts", True):
        ch = chart_data(snap, models)
        out["at_a_glance"] = {"models": ch["compare"], "hazards_against_target": ch["hazards"],
                              "right_answers_by_difficulty": ch["by_difficulty"]}
    if lay["sections"].get("examples"):
        out["examples"] = [{k: e[k] for k in ("model", "question", "expected", "prediction", "failure_name")} for e in snap.get("examples", [])[:lay["max_examples"]]]
    if lay["footer"]:
        out["footer"] = lay["footer"]
    return out


def _download(r: Report, fmt: str):
    name = re.sub(r"[^A-Za-z0-9 _-]+", "", r.title).strip().replace(" ", "-")[:80] or "report"
    if fmt == "csv":
        return HttpResponse("\ufeff" + export_csv(r), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    if fmt == "json":
        return HttpResponse(json.dumps(export_json(r), indent=2, default=str), media_type="application/json",
                            headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    raise ApiError(400, "Choose CSV or JSON.", "bad_format")


def _report_out(r: Report, full: bool = True) -> dict:
    d = {"id": r.id, "title": r.title, "evaluation_id": r.evaluation_id, "shared": r.share_enabled, "created_at": r.created_at}
    if full:
        d.update({"snapshot": r.snapshot, "narrative": r.narrative, "layout": layout_of(r), "columns": COLUMNS})
    else:
        d["verdicts"] = [{"name": m["name"], "verdict": m["readiness"]["verdict"]} for m in r.snapshot["summary"]["models"] if m["provider"] != "baseline"]
        d["suite"] = r.snapshot["suite"]["name"]
    return d


class ReportIn(BaseModel):
    evaluation_id: str
    title: str = Field(default="", max_length=160)


@router.post("/reports")
def create_report(body: ReportIn, c: Ctx = Depends(need("share"))):
    ev = c.db.get(Evaluation, body.evaluation_id)
    if ev is None or ev.workspace_id != c.workspace.id:
        raise ApiError(404, "Evaluation not found.", "not_found")
    if ev.status not in ("completed", "cancelled"):
        raise ApiError(400, "Wait until the run has finished.", "not_finished")
    summary = ev.summary or compute(c.db, ev)
    s = c.db.get(Suite, ev.suite_id)
    snap = {"summary": summary, "examples": _examples(c.db, ev),
            "suite": {"name": s.name, "kind": (s.config or {}).get("kind", "generated"), "fingerprint": s.fingerprint, "seed": s.seed, "generator_version": s.generator_version, "counts": s.counts,
                      "integrity": {k: v for k, v in (s.integrity or {}).items() if k != "results"}, "quality": s.quality, "eyes": s.eyes,
                      "rulebook": {k: s.rulebook_snapshot.get(k) for k in ("name", "version", "rules", "policy")},
                      "statements": {k: C.rule_statement(k, v["params"]) for k, v in s.rulebook_snapshot["rules"].items() if v.get("enabled")}},
            "evaluation": {"name": ev.name, "finished_at": str(ev.finished_at), "prompt_version": ev.prompt_version, "settings": {k: v for k, v in ev.settings.items() if k != "task_ids"},
                           "cost_usd": ev.cost_usd, "kind": ev.kind}}
    rep = Report(workspace_id=c.workspace.id, evaluation_id=ev.id, title=(body.title.strip() or f"Readiness report · {ev.name}")[:160], snapshot=snap,
                 narrative=narrative(summary, s), created_by=c.user.id)
    c.db.add(rep)
    c.db.flush()
    audit.record(c.db, c.workspace.id, c.user.id, "report.created", f"Created report {rep.title}", "report", rep.id, c.ip)
    c.db.commit()
    return _report_out(rep)


@router.get("/reports")
def list_reports(c: Ctx = Depends(ctx)):
    rows = c.db.execute(select(Report).where(Report.workspace_id == c.workspace.id).order_by(Report.created_at.desc())).scalars().all()
    return [_report_out(r, full=False) for r in rows]


def _rep(c: Ctx, rid: str) -> Report:
    r = c.db.get(Report, rid)
    if r is None or r.workspace_id != c.workspace.id:
        raise ApiError(404, "Report not found.", "not_found")
    return r


@router.get("/reports/{rid}")
def get_report(rid: str, c: Ctx = Depends(ctx)):
    return _report_out(_rep(c, rid))


class ReportPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    narrative: str | None = Field(default=None, max_length=6000)
    layout: Layout | None = None


@router.patch("/reports/{rid}")
def patch_report(rid: str, body: ReportPatch, c: Ctx = Depends(need("share"))):
    r = _rep(c, rid)
    if body.title is not None:
        r.title = body.title.strip()
    if body.narrative is not None:
        r.narrative = body.narrative.strip()
    if body.layout is not None:
        r.snapshot = {**r.snapshot, "layout": _clean_layout(body.layout, r.snapshot)}  # reassigned so the change is saved
        audit.record(c.db, c.workspace.id, c.user.id, "report.customised", f"Customised report {r.title}", "report", r.id, c.ip)
    c.db.commit()
    return _report_out(r)


@router.get("/reports/{rid}/export")
def export_report(rid: str, fmt: str = "csv", c: Ctx = Depends(ctx)):
    return _download(_rep(c, rid), fmt)


@router.post("/reports/{rid}/share")
def share(rid: str, c: Ctx = Depends(need("share"))):
    r = _rep(c, rid)
    tok = new_token(24)
    r.share_hash = token_hash(tok)
    r.share_enabled = True
    audit.record(c.db, c.workspace.id, c.user.id, "report.shared", f"Created a share link for {r.title}", "report", r.id, c.ip)
    c.db.commit()
    return {"path": f"/r/{tok}", "shared": True}


@router.delete("/reports/{rid}/share")
def unshare(rid: str, c: Ctx = Depends(need("share"))):
    r = _rep(c, rid)
    r.share_enabled = False
    r.share_hash = None
    audit.record(c.db, c.workspace.id, c.user.id, "report.unshared", f"Turned off the share link for {r.title}", "report", r.id, c.ip)
    c.db.commit()
    return {"shared": False}


@router.delete("/reports/{rid}")
def delete_report(rid: str, c: Ctx = Depends(need("share"))):
    r = _rep(c, rid)
    audit.record(c.db, c.workspace.id, c.user.id, "report.deleted", f"Deleted report {r.title}", "report", r.id, c.ip)
    c.db.delete(r)
    c.db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------------------
# Public share links (no sign-in)
# --------------------------------------------------------------------------------------
def _public(db: Session, token: str) -> Report:
    r = db.execute(select(Report).where(Report.share_hash == token_hash(token), Report.share_enabled == True)).scalar_one_or_none()  # noqa: E712
    if r is None:
        raise ApiError(404, "This link is no longer active.", "not_found")
    return r


@router.get("/public/reports/{token}", dependencies=[Depends(rate_limit("public", 120, 60))])
def public_report(token: str, db: Session = Depends(get_db)):
    r = _public(db, token)
    d = _report_out(r)
    d.pop("evaluation_id", None)
    return d


@router.get("/public/reports/{token}/export", dependencies=[Depends(rate_limit("public", 120, 60))])
def public_export(token: str, fmt: str = "csv", db: Session = Depends(get_db)):
    return _download(_public(db, token), fmt)


@router.get("/public/reports/{token}/images/{sha}", dependencies=[Depends(rate_limit("public_img", 240, 60))])
def public_image(token: str, sha: str, w: int | None = None, db: Session = Depends(get_db)):
    r = _public(db, token)
    if sha not in {e["image_sha"] for e in r.snapshot.get("examples", [])}:
        raise ApiError(404, "Image not found.", "not_found")
    b = db.execute(select(Blob).where(Blob.workspace_id == r.workspace_id, Blob.sha256 == sha)).scalars().first()
    if b is None:
        raise ApiError(404, "Image not found.", "not_found")
    return _serve(b, w)
