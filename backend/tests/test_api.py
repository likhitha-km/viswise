"""End-to-end API tests: the full workflow, roles, workspace isolation and request security."""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app

PW = "correct-horse-42"


def client(app_ctx) -> TestClient:
    c = TestClient(app, base_url="http://localhost")
    c.headers["x-viswise"] = "1"
    return c


def wait(c, path, done, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = c.get(path).json()
        if done(d):
            return d
        time.sleep(0.5)
    raise AssertionError(f"timed out waiting for {path}")


@pytest.fixture(scope="module")
def world():
    with TestClient(app, base_url="http://localhost") as boot:
        owner = client(boot)
        r = owner.post("/api/auth/signup", json={"name": "Olive Owner", "email": "olive@example.com", "password": PW, "workspace": "Acme Logistics"})
        assert r.status_code == 200, r.text
        members = {}
        for role in ("engineer", "reviewer", "viewer"):
            inv = owner.post("/api/invites", json={"role": role, "email": f"{role}@example.com"}).json()
            tok = inv["path"].split("/")[-1]
            c = client(boot)
            r = c.post("/api/auth/signup", json={"name": role.title(), "email": f"{role}@example.com", "password": PW, "invite": tok})
            assert r.status_code == 200, r.text
            assert r.json()["role"] == role
            members[role] = c
        rb = next(x for x in owner.get("/api/rulebooks").json() if x["template"] == "warehouse")
        s = members["engineer"].post("/api/suites", json={"name": "CI test", "rulebook_id": rb["id"], "scenes": 6, "seed": 99}).json()
        suite = wait(owner, f"/api/suites/{s['id']}", lambda d: d["status"] in ("ready", "failed"))
        models = owner.get("/api/models").json()["models"]
        base = [m["id"] for m in models if m["model_id"] in ("random", "always_safe")]
        ev = members["engineer"].post("/api/evaluations", json={"suite_id": suite["id"], "model_ids": base}).json()
        ev = wait(owner, f"/api/evaluations/{ev['id']}", lambda d: d["status"] in ("completed", "failed"))
        suite = owner.get(f"/api/suites/{suite['id']}").json()
        stranger = client(boot)
        stranger.post("/api/auth/signup", json={"name": "Sam", "email": "sam@example.com", "password": PW, "workspace": "Other Co"})
        yield {"owner": owner, **members, "stranger": stranger, "suite": suite, "ev": ev, "rulebook": rb, "boot": boot}


def test_new_workspace_is_ready_to_use(world):
    assert len(world["owner"].get("/api/rulebooks").json()) == 3
    names = {m["model_id"] for m in world["owner"].get("/api/models").json()["models"]}
    assert {"random", "always_safe"} <= names


def test_suite_passes_quality_gate_and_integrity(world):
    s = world["suite"]
    assert s["status"] == "ready"
    assert s["counts"]["valid"] > 20
    assert s["integrity"]["total"] > 0 and s["integrity"]["caught"] == s["integrity"]["total"]
    assert all(g["passed"] == g["total"] for g in s["quality"]["gates"].values())
    assert s["locked"], "a test locks itself when its first evaluation starts"


def test_same_seed_gives_same_fingerprint(world):
    e = world["engineer"]
    s2 = e.post("/api/suites", json={"name": "CI repeat", "rulebook_id": world["rulebook"]["id"], "scenes": 6, "seed": 99}).json()
    s2 = wait(e, f"/api/suites/{s2['id']}", lambda d: d["status"] in ("ready", "failed"))
    assert s2["fingerprint"] == world["suite"]["fingerprint"]


def test_evaluation_summary_and_verdicts(world):
    ev = world["ev"]
    assert ev["status"] == "completed"
    models = ev["summary"]["models"]
    assert len(models) == 2
    for m in models:
        assert m["readiness"]["verdict"] == "not_ready", "a guesser must never be judged ready"
        assert 0 <= m["acc"] <= 1 and m["ci"][0] <= m["acc"] <= m["ci"][1]
    safe = next(m for m in models if m["model_id"] == "always_safe")
    assert safe["recall"] == 0 and safe["false_alarm_rate"] == 0
    assert ev["summary"]["compare"], "two models give a head-to-head comparison"


def test_exports_and_reports(world):
    o, ev, s = world["owner"], world["ev"], world["suite"]
    z = o.get(f"/api/suites/{s['id']}/export")
    assert z.status_code == 200 and z.content[:2] == b"PK"
    csv = o.get(f"/api/evaluations/{ev['id']}/export?fmt=csv")
    assert csv.status_code == 200 and csv.text.count("\n") > 10
    rep = o.post("/api/reports", json={"evaluation_id": ev["id"]}).json()
    path = o.post(f"/api/reports/{rep['id']}/share").json()["path"]
    anon = TestClient(app, base_url="http://localhost")
    tok = path.split("/")[-1]
    pub = anon.get(f"/api/public/reports/{tok}")
    assert pub.status_code == 200
    sha = pub.json()["snapshot"]["examples"][0]["image_sha"]
    assert anon.get(f"/api/public/reports/{tok}/images/{sha}").status_code == 200
    o.delete(f"/api/reports/{rep['id']}/share")
    assert anon.get(f"/api/public/reports/{tok}").status_code == 404


@pytest.mark.parametrize("role,method,path,body,expected", [
    ("viewer", "post", "/api/suites", {"name": "x", "rulebook_id": "x"}, 403),
    ("viewer", "get", "/api/workspace", None, 200),
    ("reviewer", "put", "/api/workspace/connection", {"key": "abcdefghijkl"}, 403),
    ("engineer", "put", "/api/workspace/connection", {"key": "abcdefghijkl"}, 403),
    ("engineer", "patch", "/api/workspace", {"spend_limit_usd": 1000}, 403),
    ("reviewer", "post", "/api/invites", {"role": "owner"}, 403),
])
def test_role_permissions(world, role, method, path, body, expected):
    c = world[role]
    r = getattr(c, method)(path, json=body) if body is not None else getattr(c, method)(path)
    assert r.status_code == expected, r.text


def test_reviewer_can_review_unlocked_test(world):
    e, rv = world["engineer"], world["reviewer"]
    s = e.post("/api/suites", json={"name": "CI review", "rulebook_id": world["rulebook"]["id"], "scenes": 4, "seed": 5}).json()
    s = wait(e, f"/api/suites/{s['id']}", lambda d: d["status"] == "ready")
    t = rv.get(f"/api/suites/{s['id']}/tasks?limit=2").json()["items"]
    assert rv.post(f"/api/tasks/{t[0]['id']}/review", json={"verdict": "confirm"}).status_code == 200
    assert rv.post(f"/api/tasks/{t[1]['id']}/review", json={"verdict": "flag"}).status_code == 400, "a flag needs a note"
    assert rv.post(f"/api/tasks/{t[1]['id']}/review", json={"verdict": "flag", "note": "label unclear"}).status_code == 200
    assert rv.get(f"/api/tasks/{t[1]['id']}").json()["status"] == "quarantined"
    locked = world["suite"]["id"]
    lt = rv.get(f"/api/suites/{locked}/tasks?limit=1").json()["items"][0]
    assert rv.post(f"/api/tasks/{lt['id']}/review", json={"verdict": "confirm"}).status_code >= 400, "locked tests cannot change"


def test_inspector_mode(world):
    rv, s = world["reviewer"], world["suite"]
    ins = rv.post("/api/inspector", json={"suite_id": s["id"], "size": 5}).json()
    res = None
    for _ in range(5):
        tk = rv.get(f"/api/inspector/{ins['id']}").json()["task"]
        assert "answer" not in tk, "the reference answer is never sent before answering"
        ans = {"boolean": True, "integer": 1, "id": tk["tags"][0], "id_set": [], "number": 5, "verdict_ids": False,
               "rule_code": (tk["rules"] or ["PPE-HAT"])[0], "violation_set": []}[tk["answer_type"]]
        res = rv.post(f"/api/inspector/{ins['id']}/answer", json={"task_id": tk["id"], "answer": ans, "latency_ms": 3000}).json()
    assert res["finished"]


def test_workspace_isolation(world):
    st, s = world["stranger"], world["suite"]
    assert st.get("/api/suites").json() == []
    assert st.get(f"/api/suites/{s['id']}").status_code == 404
    t = world["owner"].get(f"/api/suites/{s['id']}/tasks?limit=1").json()["items"][0]
    assert st.get(t["image"]).status_code == 404
    assert st.get(f"/api/evaluations/{world['ev']['id']}").status_code == 404


def test_request_security(world):
    o = world["owner"]
    raw = TestClient(app, base_url="http://localhost", cookies=o.cookies)
    assert raw.post("/api/suites", json={}).status_code == 403, "writes without the app header are refused"
    anon = TestClient(app, base_url="http://localhost")
    assert anon.get("/api/overview").status_code == 401
    st = anon.get("/api/auth/state").json()
    assert st["signed_in"] is False and st["live_demo"] is False, "visitors see no account data; no key means no live demo"
    r = o.get("/api/health")
    assert "default-src 'self'" in r.headers.get("content-security-policy", "")
    assert r.headers.get("x-content-type-options") == "nosniff"


def test_password_rules_and_lockout(world):
    anon = client(world["boot"])
    assert anon.post("/api/auth/signup", json={"name": "W", "email": "weak@example.com", "password": "short"}).status_code == 400
    codes = [anon.post("/api/auth/login", json={"email": "olive@example.com", "password": "wrong-password-1"}).status_code for _ in range(7)]
    assert codes[:6] == [401] * 6, "wrong passwords get one generic answer"
    assert codes[6] == 423, "locked after six failures"
    assert anon.post("/api/auth/login", json={"email": "olive@example.com", "password": PW}).status_code == 423, "even the right password waits out the lock"


def test_last_owner_is_protected(world):
    o = world["owner"]
    me = next(m for m in o.get("/api/members").json()["members"] if m["you"])
    assert o.patch(f"/api/members/{me['id']}", json={"role": "viewer"}).status_code == 400


def test_parameter_validation(world):
    o, rb = world["owner"], world["rulebook"]
    bad = {k: {**v, "params": {p: 999 for p in v["params"]}} for k, v in rb["rules"].items()}
    assert o.patch(f"/api/rulebooks/{rb['id']}", json={"rules": bad}).status_code == 400


def test_help_needs_a_connection_and_validates(world):
    r = world["viewer"].post("/api/help", json={"question": "What can I do?", "history": [{"role": "user", "text": "hi"}]})
    assert r.status_code == 503 and r.json()["error"]["code"] == "no_connection", "every answer comes from a Nebius model"
    assert world["engineer"].post("/api/help", json={"question": "x" * 600}).status_code in (400, 422)
    assert world["engineer"].post("/api/help", json={"question": "hi", "history": [{"role": "system", "text": "x"}]}).status_code in (400, 422)


def test_report_layout_and_downloads(world):
    o, ev, v = world["owner"], world["ev"], world["viewer"]
    rep = o.post("/api/reports", json={"evaluation_id": ev["id"], "title": "Board pack"}).json()
    assert rep["layout"]["sections"]["scorecard"] and "verdict" in rep["layout"]["columns"]
    keep = next(m["id"] for m in ev["summary"]["models"] if m["model_id"] == "random")
    lay = {"details": {"prepared_for": "Safety board", "site": "North dock"}, "custom": [{"label": "Budget code", "value": "SB-42"}],
           "sections": {"examples": False, "recommendation": True}, "columns": ["right", "cost", "nonsense"], "models": [keep, "not-a-model"],
           "include_reference": True, "recommendation": "Do not deploy yet.", "footer": "Confidential"}
    assert v.patch(f"/api/reports/{rep['id']}", json={"layout": lay}).status_code == 403, "viewers cannot change reports"
    r = o.patch(f"/api/reports/{rep['id']}", json={"layout": lay}).json()
    assert r["layout"]["columns"] == ["right", "cost"] and r["layout"]["models"] == [keep], "unknown columns and models are dropped"
    assert r["layout"]["sections"]["examples"] is False and r["layout"]["sections"]["scorecard"] is True
    csv = v.get(f"/api/reports/{rep['id']}/export?fmt=csv")
    assert csv.status_code == 200 and "attachment" in csv.headers["content-disposition"]
    text = csv.content.decode("utf-8-sig")
    assert "Prepared for,Safety board" in text and "Budget code,SB-42" in text and "Do not deploy yet." in text and "Confidential" in text
    assert "Model,Source,Right,Cost" in text and "Always says safe" not in text, "only chosen models and columns are exported"
    js = v.get(f"/api/reports/{rep['id']}/export?fmt=json").json()
    assert js["fields"] == {"Budget code": "SB-42"} and "examples" not in js and js["scorecard"][0]["model"] == "Random guesser"
    assert o.patch(f"/api/reports/{rep['id']}", json={"layout": {"custom": [{"label": "x" * 41}]}}).status_code in (400, 422)


def test_rename_evaluation_charts_section_and_home_verdicts(world):
    o, ev, v = world["owner"], world["ev"], world["viewer"]
    assert v.patch(f"/api/evaluations/{ev['id']}", json={"name": "Board shortlist"}).status_code == 403, "viewers cannot rename"
    assert o.patch(f"/api/evaluations/{ev['id']}", json={"name": "  Board shortlist "}).json()["name"] == "Board shortlist"
    assert o.get(f"/api/evaluations/{ev['id']}").json()["name"] == "Board shortlist"
    assert o.patch(f"/api/evaluations/{ev['id']}", json={"name": ""}).status_code in (400, 422)
    rep = o.post("/api/reports", json={"evaluation_id": ev["id"]}).json()
    assert rep["layout"]["sections"]["charts"] is True, "reports open with charts"
    assert "not measured of" not in rep["narrative"], "missing measures are left out of the summary, not printed as words"
    assert isinstance(o.get("/api/overview").json()["verdicts"], list)


def test_downloads_carry_chart_numbers_and_old_layouts_get_charts(world):
    o, ev = world["owner"], world["ev"]
    rep = o.post("/api/reports", json={"evaluation_id": ev["id"]}).json()
    js = o.get(f"/api/reports/{rep['id']}/export?fmt=json").json()
    assert "at_a_glance" in js and js["at_a_glance"]["models"], "the chart numbers travel with the download"
    assert "At a glance" in o.get(f"/api/reports/{rep['id']}/export?fmt=csv").content.decode("utf-8-sig")
    off = {k: True for k in ("verdicts", "summary", "scorecard")}
    o.patch(f"/api/reports/{rep['id']}", json={"layout": {"sections": {**off, "charts": False}}})
    assert "at_a_glance" not in o.get(f"/api/reports/{rep['id']}/export?fmt=json").json(), "turning charts off leaves them out"
    # a report saved before charts existed has no 'charts' choice stored, and opens with charts on
    from app.api.reports import layout_of
    from app.models import Report
    assert layout_of(Report(snapshot={"layout": {"sections": {"scorecard": True}}}))["sections"]["charts"] is True
    assert layout_of(Report(snapshot={}))["sections"]["charts"] is True


def test_text_only_check_updates_counts_and_reasons(world, monkeypatch):
    from app.providers import CallResult
    from app.services import suites as SU
    o = world["owner"]
    s = o.post("/api/suites", json={"name": "Needs the image", "rulebook_id": world["rulebook"]["id"], "scenes": 4, "seed": 5}).json()
    s = wait(o, f"/api/suites/{s['id']}", lambda d: d["status"] in ("ready", "failed"))
    before = s["counts"]

    class Blind:
        def __init__(self, key):
            pass

        async def chat(self, *a, **k):
            return CallResult(raw='{"answer": 1}')

    monkeypatch.setattr(SU, "NebiusClient", Blind)
    monkeypatch.setattr(SU, "get_key", lambda db, ws: "key")
    monkeypatch.setattr(SU, "pick_text_model", lambda db, ws: "text-model")
    monkeypatch.setattr(SU, "score", lambda *a, **k: {"correct": True})
    SU.run_eyes("job", s["id"], {})
    after = o.get(f"/api/suites/{s['id']}").json()
    removed = after["eyes"]["removed"]
    assert removed > 0
    assert after["counts"]["valid"] == before["valid"] - removed, "the ready count drops by the tasks set aside"
    assert after["counts"]["quarantined"] == before["quarantined"] + removed
    assert any(r["gate"] == "eyes" and r["count"] == removed for r in after["quality"]["fail_reasons"])
