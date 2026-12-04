"""Other endpoints: connect any OpenAI-compatible service, add its models, check them and evaluate with them."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app.main import app

from .test_api import PW, client, wait

SEEN = []


class FakeOpenAI(BaseHTTPRequestHandler):
    """Behaves like a strict hosted service: refuses the thinking switch and max_tokens, needs a key."""

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer sk-test-123456":
            return self._send(401, {"error": {"message": "bad key"}})
        self._send(200, {"data": [{"id": "acme-vision-1"}, {"id": "gpt-4o-mini"}, {"id": "text-embedding-3-small"}, {"id": "acme-chat"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        if "chat_template_kwargs" in body:
            return self._send(400, {"error": {"message": "Unrecognized request argument supplied: chat_template_kwargs"}})
        if "max_tokens" in body:
            return self._send(400, {"error": {"message": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}})
        has_image = any(isinstance(m["content"], list) for m in body["messages"])
        ans = '{"answer": 3}' if "How many" in json.dumps(body["messages"]) else '{"answer": true, "reason": "looks unsafe"}'
        self._send(200, {"choices": [{"message": {"content": ans if has_image else ""}, "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": 1000, "completion_tokens": 20}})


@pytest.fixture(scope="module")
def fake():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


@pytest.fixture(scope="module")
def team():
    with TestClient(app, base_url="http://localhost") as boot:
        owner = client(boot)
        owner.post("/api/auth/signup", json={"name": "Eve Owner", "email": "eve@example.com", "password": PW, "workspace": "Endpoint Co"})
        inv = owner.post("/api/invites", json={"role": "engineer", "email": "eng-ep@example.com"}).json()
        eng = client(boot)
        eng.post("/api/auth/signup", json={"name": "Eng", "email": "eng-ep@example.com", "password": PW, "invite": inv["path"].split("/")[-1]})
        yield {"owner": owner, "engineer": eng}


def test_connect_add_check_and_evaluate(team, fake):
    o, e = team["owner"], team["engineer"]
    assert e.post("/api/endpoints", json={"preset": "openai", "base_url": fake, "key": "sk-test-123456"}).status_code == 403, "only owners connect services"
    assert o.post("/api/endpoints", json={"preset": "custom", "base_url": "ftp://models.example.com/v1"}).json()["error"]["code"] == "bad_url"
    assert o.post("/api/endpoints", json={"preset": "custom", "base_url": "http://169.254.169.254/v1"}).json()["error"]["code"] == "bad_url"
    assert o.post("/api/endpoints", json={"preset": "openai", "base_url": fake, "key": "wrong-key-000"}).json()["error"]["code"] == "connection_failed"
    ep = o.post("/api/endpoints", json={"preset": "openai", "name": "Acme cloud", "base_url": fake, "key": "sk-test-123456"}).json()
    assert ep["status"] == "ready" and ep["hint"] == "…3456" and "key" not in ep
    kinds = {m["model_id"]: m["kind"] for m in ep["available"]}
    assert kinds == {"acme-vision-1": "vision", "gpt-4o-mini": "vision", "acme-chat": "text"}, "embedding models are left out"

    r = o.post(f"/api/endpoints/{ep['id']}/models", json={"models": [{"model_id": "acme-vision-1", "kind": "vision"}], "price_in": 1.0, "price_out": 2.0}).json()
    assert r["added"] == 1
    models = o.get("/api/models").json()["models"]
    m = next(x for x in models if x["model_id"] == "acme-vision-1")
    assert m["source"] == "Acme cloud" and m["remote"]

    chk = o.post(f"/api/models/{m['id']}/check").json()
    assert chk["ok"], chk
    sent = SEEN[-1]
    assert "chat_template_kwargs" not in sent and "max_completion_tokens" in sent, "the client adapts to what the service accepts"

    rb = next(x for x in o.get("/api/rulebooks").json() if x["template"] == "warehouse")
    s = e.post("/api/suites", json={"name": "EP test", "rulebook_id": rb["id"], "scenes": 4, "seed": 7}).json()
    wait(o, f"/api/suites/{s['id']}", lambda d: d["status"] in ("ready", "failed"))
    ev = e.post("/api/evaluations", json={"suite_id": s["id"], "model_ids": [m["id"]], "thinking": False}).json()
    ev = wait(o, f"/api/evaluations/{ev['id']}", lambda d: d["status"] in ("completed", "failed", "paused"))
    assert ev["status"] == "completed", ev.get("message")
    res = ev["summary"]["models"][0]
    assert res["format_reliability"] > 0.2 and res["n"] > 0, "answers from the other service were received and read"
    assert ev["cost_usd"] > 0, "cost is counted at the prices set for the connection"

    assert o.delete(f"/api/endpoints/{ep['id']}").json()["ok"]
    left = next(x for x in o.get("/api/models").json()["models"] if x["id"] == m["id"])
    assert not left["enabled"], "a model with results is kept but turned off when its connection goes"
