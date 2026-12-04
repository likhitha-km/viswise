"""Command line pipeline.

Runs the complete product workflow headless, through the same HTTP API the web app uses:
rulebook -> test generation -> quality gate -> integrity check -> (eyes-needed check) ->
model evaluation on Nebius AI Factory and reference baselines -> readiness verdicts -> report.
Everything is written to an output folder so it can be inspected without the server.

    python -m app.cli pipeline --out ../samples --templates warehouse dock production
    VISWISE_NEBIUS_API_KEY=... python -m app.cli pipeline --live --max-models 3
"""
from __future__ import annotations

import argparse
import io
import json
import os
import secrets
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path


def _boot(work: Path):
    os.environ["VISWISE_DATA_DIR"] = str(work)
    os.environ["VISWISE_DATABASE_URL"] = f"sqlite:///{work / 'pipeline.db'}"
    os.environ["VISWISE_DEMO_SEED"] = "false"
    os.environ.setdefault("VISWISE_EMBEDDED_WORKER", "true")
    from fastapi.testclient import TestClient

    from .main import app

    import logging

    logging.getLogger("httpx").setLevel(logging.WARNING)
    client = TestClient(app, base_url="http://localhost")
    client.headers["x-viswise"] = "1"
    return client


def _ok(r, what: str):
    if r.status_code >= 400:
        try:
            msg = r.json()["error"]["message"]
        except Exception:  # noqa: BLE001
            msg = r.text[:300]
        raise SystemExit(f"{what} failed ({r.status_code}): {msg}")
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else r


def _wait(client, path: str, done, label: str, timeout: float = 3600):
    t0, last = time.time(), ""
    while True:
        d = _ok(client.get(path), label)
        msg = d.get("message") or d.get("status")
        prog = d.get("progress")
        if prog is None and d.get("total"):
            prog = d["done"] / d["total"]
        line = f"  {label}: {msg}" + (f" ({round((prog or 0) * 100)}%)" if prog is not None else "")
        if line != last:
            print(line, flush=True)
            last = line
        if done(d):
            return d
        if time.time() - t0 > timeout:
            raise SystemExit(f"{label} did not finish within {timeout:.0f} s")
        time.sleep(1.0)


def _log(msg: str):
    print(f"\n== {msg}", flush=True)


PREFERRED = ["qwen3-vl", "qwen2.5-vl-72b", "llama-4", "gemma-3-27b", "mistral-small", "kimi", "nemotron", "pixtral", "qwen2.5-vl", "gemma-3", "llava", "internvl"]


def _rank(m: dict) -> int:
    mid = m["model_id"].lower()
    return next((i for i, p in enumerate(PREFERRED) if p in mid), len(PREFERRED))


def _pick_live(models: list[dict], n: int) -> list[dict]:
    ready = [m for m in models if m["provider"] == "nebius" and m["kind"] == "vision" and m["status"] == "ready"]
    return sorted(ready, key=_rank)[:n]


def _pct(v):
    return "n/a" if v is None else f"{v * 100:.0f}%"


def findings_markdown(suite: dict, ev: dict, catalog: dict, examples: list[dict], images: dict | None = None) -> str:
    images = images or {}
    s = ev["summary"]
    cats = catalog["categories"]
    out = [f"# Findings: {suite['name']}", "",
           f"Rulebook **{suite['rulebook_name']}** (version {suite['rulebook_version']}), repeat code `{suite['seed']}`, "
           f"fingerprint `{(suite.get('fingerprint') or '')[:16]}`.", "",
           f"* {suite['counts']['valid']} checked tasks from {suite['counts']['scenes']} scenes; {suite['counts']['quarantined']} set aside by the quality gate.",
           f"* Integrity check: {suite['integrity'].get('caught')} of {suite['integrity'].get('total')} planted faults caught.",
           ]
    eyes = suite.get("eyes") or {}
    if eyes.get("status") == "done":
        out.append(f"* Eyes-needed check: a text-only model ({eyes.get('model')}) scored {_pct(eyes.get('blind_accuracy'))} without the image; "
                   f"{eyes.get('removed')} answerable-blind tasks were removed.")
    out += ["", "## Verdicts", "", "| Model | Right | 95% range | Hazards caught | False alarms | Twin consistency | Usable answers | Verdict |",
            "|---|---|---|---|---|---|---|---|"]
    for m in s["models"]:
        ci = m.get("ci") or [None, None]
        out.append(f"| {m['name']} | {_pct(m['acc'])} | {_pct(ci[0])} to {_pct(ci[1])} | {_pct(m['recall'])} | {_pct(m['false_alarm_rate'])} | "
                   f"{_pct(m['twin_consistency'])} | {_pct(m['format_reliability'])} | **{m['readiness']['verdict'].replace('_', ' ')}** |")
    for m in s["models"]:
        out += ["", f"## {m['name']}", "", f"> {m['readiness']['headline']}", ""]
        weak = sorted([(cats[k]['name'], v['acc'], v['n']) for k, v in m["by_category"].items() if v.get("n")], key=lambda x: x[1])
        if weak:
            out.append("**By question type** (weakest first): " + "; ".join(f"{n} {_pct(a)} of {k}" for n, a, k in weak))
        conds = [(k, v["acc"]) for k, v in m["by_condition"].items() if v.get("n")]
        if conds:
            out.append("")
            out.append("**By camera condition**: " + "; ".join(f"{k.replace('_', ' ')} {_pct(a)}" for k, a in conds))
        tw = [(catalog["twin_kinds"][k]["name"], v) for k, v in (m.get("twins") or {}).items() if v.get("pairs")]
        if tw:
            out.append("")
            out.append("**Twins**: " + "; ".join(f"{n} {_pct(v['rate'])} of {v['pairs']} pairs" for n, v in tw))
        hz = [h for h in m["readiness"]["hazards"]]
        if hz:
            out += ["", "| Hazard | Severity | Caught | Target | Status |", "|---|---|---|---|---|"]
            for h in hz:
                out.append(f"| {h['name']} | {h['severity']} | {_pct(h['recall'])} of {h['n']} | {_pct(h['target'])} | {h['status'].replace('_', ' ')} |")
        fails = sorted((m.get("failures") or {}).items(), key=lambda x: -x[1])
        if fails:
            out += ["", "**Most common mistakes**: " + "; ".join(f"{catalog['failures'].get(k, {}).get('name', k)} ({n})" for k, n in fails[:6])]
        if m.get("cost"):
            out.append("")
            out.append(f"Cost {m['cost']:.4f} USD, {m['tokens']} tokens, typical reply {((m.get('latency_p50') or 0) / 1000):.1f} s.")
    if s.get("compare"):
        names = {m["id"]: m["name"] for m in s["models"]}
        out += ["", "## Head to head (exact McNemar test on disagreements)", "", "| Pair | Only first right | Only second right | p | Verdict |", "|---|---|---|---|---|"]
        for c in s["compare"]:
            out.append(f"| {names[c['a']]} vs {names[c['b']]} | {c['a_only']} | {c['b_only']} | {c['p_value']:.3g} | "
                       f"{('real difference, ' + names[c['leader']] + ' better') if c['significant'] else 'could be chance'} |")
    if examples:
        out += ["", "## Failure examples", ""]
        for ex in examples:
            out.append(f"* `{ex['code']}` {ex['model']}, {ex['failure_name']} ({ex['category']}): {ex['question']}  ")
            out.append(f"  expected `{json.dumps(ex['expected'].get('value', ex['expected']))}`, answered `{json.dumps(ex['prediction'])}`. Image `test/{images.get(ex['code'], 'images/')}`")
    return "\n".join(out) + "\n"


def run_pipeline(args) -> int:
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="viswise-pipeline-"))
    if work.exists() and args.work:
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    client = _boot(work)
    with client:
        _log("Creating a private workspace")
        email = f"pipeline-{secrets.token_hex(4)}@example.com"
        _ok(client.post("/api/auth/signup", json={"name": "Pipeline", "email": email, "password": secrets.token_urlsafe(16) + "a1", "workspace": "Pipeline"}), "sign up")
        _ok(client.patch("/api/workspace", json={"spend_limit_usd": args.spend_limit}), "spending limit")
        catalog = _ok(client.get("/api/catalog"), "catalog")
        live = []
        from .core.config import get_settings

        key = get_settings().nebius_api_key
        if args.live:
            if not key:
                raise SystemExit("--live needs VISWISE_NEBIUS_API_KEY in .env or the environment")
            _log("Discovering models on Nebius AI Factory")
            _ok(client.put("/api/workspace/connection", json={"key": key}), "connect")
            models = _ok(client.get("/api/models"), "models")["models"]
            cands = [m for m in models if m["provider"] == "nebius" and m["kind"] == "vision"]
            print(f"  {len(cands)} vision models found")
            for m in sorted(cands, key=_rank)[: max(args.max_models * 2, 4)]:
                r = client.post(f"/api/models/{m['id']}/check")
                print(f"  check {m['model_id']}: {r.json().get('message', r.status_code)}")
            models = _ok(client.get("/api/models"), "models")["models"]
            live = _pick_live(models, args.max_models)
            print("  using: " + ", ".join(m["model_id"] for m in live))
        if key and not args.live:  # the "needs the image" check uses a text-only model on Nebius
            _ok(client.put("/api/workspace/connection", json={"key": key}), "connect")
        models = _ok(client.get("/api/models"), "models")["models"]
        baselines = [m for m in models if m["provider"] == "baseline" and m["model_id"] in ("random", "always_safe")]
        rulebooks = _ok(client.get("/api/rulebooks"), "rulebooks")
        index = []
        for i, tpl in enumerate(args.templates):
            rb = next((r for r in rulebooks if r["template"] == tpl), None)
            if rb is None:
                raise SystemExit(f"unknown template {tpl}")
            seed = args.seed + i
            folder = out / tpl
            _log(f"Building test '{rb['name']}' with {args.scenes} scenes (repeat code {seed})")
            env = catalog["templates"][tpl]["environments"]
            suite = _ok(client.post("/api/suites", json={"name": f"{rb['name']} sample", "rulebook_id": rb["id"], "scenes": args.scenes,
                                                         "environments": env, "seed": seed}), "create test")
            suite = _wait(client, f"/api/suites/{suite['id']}", lambda d: d["status"] in ("ready", "failed"), "build")
            if suite["status"] != "ready":
                raise SystemExit(f"build failed: {suite['message']}")
            if key:
                _log("Checking which tasks need the image (text-only model on Nebius AI Factory)")
                _ok(client.post(f"/api/suites/{suite['id']}/eyes"), "eyes check")
                suite = _wait(client, f"/api/suites/{suite['id']}", lambda d: (d.get("eyes") or {}).get("status") in ("done", "failed", "unavailable"), "eyes check")
            _log("Evaluating models")
            ids = [m["id"] for m in live] + [m["id"] for m in baselines]
            est = _ok(client.get(f"/api/evaluations/estimate?suite_id={suite['id']}&model_ids={','.join(ids)}"), "estimate")
            print(f"  {est['answers']} answers, estimated {est['estimate_usd']:.2f} USD")
            ev = _ok(client.post("/api/evaluations", json={"suite_id": suite["id"], "model_ids": ids, "name": f"{rb['name']} sample run",
                                                           "temperature": 0.0, "concurrency": args.concurrency}), "start evaluation")
            ev = _wait(client, f"/api/evaluations/{ev['id']}", lambda d: d["status"] in ("completed", "failed", "cancelled", "paused"), "evaluation")
            if ev["status"] == "paused":
                print(f"  paused: {ev['message']}; results so far are reported")
                ev = _ok(client.post(f"/api/evaluations/{ev['id']}/cancel"), "stop")
                ev = _wait(client, f"/api/evaluations/{ev['id']}", lambda d: d.get("summary") is not None, "summary")
            suite = _ok(client.get(f"/api/suites/{suite['id']}"), "test")
            if folder.exists():  # replace old outputs only once the new ones are ready
                shutil.rmtree(folder)
            folder.mkdir(parents=True)
            _log(f"Writing outputs to {folder}")
            z = client.get(f"/api/suites/{suite['id']}/export")
            with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
                zf.extractall(folder / "test")
            (folder / "results.csv").write_bytes(client.get(f"/api/evaluations/{ev['id']}/export?fmt=csv").content)
            (folder / "results.json").write_bytes(client.get(f"/api/evaluations/{ev['id']}/export?fmt=json").content)
            rep = _ok(client.post("/api/reports", json={"evaluation_id": ev["id"]}), "report")
            rep = _ok(client.get(f"/api/reports/{rep['id']}"), "report")
            (folder / "report.json").write_text(json.dumps(rep, indent=2, default=str))
            (folder / "summary.json").write_text(json.dumps(ev["summary"], indent=2, default=str))
            images = {}
            for line in (folder / "test" / "tasks.jsonl").read_text().splitlines():
                if line.strip():
                    t = json.loads(line)
                    images[t["code"]] = t["image"]
            md = findings_markdown(suite, ev, catalog, rep["snapshot"].get("examples", []), images)
            (folder / "FINDINGS.md").write_text(md)
            index.append({"template": tpl, "suite": suite["name"], "tasks": suite["counts"]["valid"], "quarantined": suite["counts"]["quarantined"],
                          "integrity": f"{suite['integrity']['caught']}/{suite['integrity']['total']}", "cost_usd": ev["cost_usd"],
                          "verdicts": {m["name"]: m["readiness"]["verdict"] for m in ev["summary"]["models"]},
                          "accuracy": {m["name"]: m["acc"] for m in ev["summary"]["models"]}})
            print(f"  {suite['counts']['valid']} tasks, integrity {index[-1]['integrity']}, cost {ev['cost_usd']:.4f} USD")
        (out / "index.json").write_text(json.dumps(index, indent=2))
        lines = ["# Sample outputs", "", "Produced by `make pipeline` (`python -m app.cli pipeline`). Each folder holds one generated test and its evaluation.", "",
                 "| Folder | Tasks | Set aside | Integrity | Cost (USD) | Verdicts |", "|---|---|---|---|---|---|"]
        for r in index:
            v = "; ".join(f"{k}: {x.replace('_', ' ')} ({_pct(r['accuracy'][k])} right)" for k, x in r["verdicts"].items())
            lines.append(f"| [{r['template']}]({r['template']}/FINDINGS.md) | {r['tasks']} | {r['quarantined']} | {r['integrity']} | {r['cost_usd']:.4f} | {v} |")
        lines += ["", "Inside each folder:", "", "* `test/tasks.jsonl` every task with its reference answer, evidence and quality-gate result",
                  "* `test/images/` the rendered scenes, `test/scenes.json` the scene graphs the answers are proven from",
                  "* `test/quality.json` quality gate, dataset checks and integrity check", "* `results.csv`, `results.json` every model answer, score and failure label",
                  "* `summary.json` all metrics, `report.json` the frozen readiness report, `FINDINGS.md` a readable summary"]
        (out / "README.md").write_text("\n".join(lines) + "\n")
    if not args.work:
        shutil.rmtree(work, ignore_errors=True)
    print(f"\nDone. Open {out / 'README.md'}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="viswise")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("pipeline", help="build tests, evaluate models and write findings")
    q.add_argument("--out", default="../samples")
    q.add_argument("--templates", nargs="+", default=["warehouse", "dock", "production"], choices=["warehouse", "dock", "production"])
    q.add_argument("--scenes", type=int, default=30)
    q.add_argument("--seed", type=int, default=20261203)
    q.add_argument("--live", action="store_true", help="also evaluate vision models on Nebius AI Factory")
    q.add_argument("--max-models", type=int, default=3)
    q.add_argument("--concurrency", type=int, default=6)
    q.add_argument("--spend-limit", type=float, default=25.0)
    q.add_argument("--work", default=None, help="keep the working database in this folder")
    args = p.parse_args(argv)
    if args.cmd == "pipeline":
        return run_pipeline(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
