"""Photo tests: uploads are cleaned, answers need a second person, and confirmed photo tasks evaluate like any other."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

from .test_api import PW, client, wait


def photo_bytes(color=(120, 130, 140), size=(900, 600), fmt="JPEG", gps=False) -> bytes:
    im = Image.new("RGB", size, color)
    for x in range(0, size[0], 50):  # some structure so images differ
        im.putpixel((x, x % size[1]), (255, 0, 0))
    buf = io.BytesIO()
    if gps and fmt == "JPEG":
        exif = Image.Exif()
        exif[0x010F] = "Camera maker"
        exif[0x8825] = {2: (51.0, 30.0, 0.0), 4: (0.0, 7.0, 0.0)}  # GPS block
        im.save(buf, fmt, exif=exif)
    else:
        im.save(buf, fmt)
    return buf.getvalue()


def upload(c, sid, data, name="dock.jpg"):
    return c.post(f"/api/suites/{sid}/photos?name={name}", content=data, headers={"Content-Type": "application/octet-stream"})


@pytest.fixture(scope="module")
def team():
    with TestClient(app, base_url="http://localhost") as boot:
        owner = client(boot)
        assert owner.post("/api/auth/signup", json={"name": "Pat Owner", "email": "pat@example.com", "password": PW, "workspace": "Photo Co"}).status_code == 200
        members = {}
        for role in ("engineer", "reviewer", "viewer"):
            inv = owner.post("/api/invites", json={"role": role, "email": f"p-{role}@example.com"}).json()
            c = client(boot)
            assert c.post("/api/auth/signup", json={"name": role.title(), "email": f"p-{role}@example.com", "password": PW,
                                                    "invite": inv["path"].split("/")[-1]}).status_code == 200
            members[role] = c
        rb = next(x for x in owner.get("/api/rulebooks").json() if x["template"] == "warehouse")
        yield {"owner": owner, **members, "rulebook": rb}


def test_photo_test_full_flow(team):
    eng, rev, owner, viewer = team["engineer"], team["reviewer"], team["owner"], team["viewer"]
    assert viewer.post("/api/photo-tests", json={"name": "Nope", "rulebook_id": team["rulebook"]["id"]}).status_code == 403
    s = eng.post("/api/photo-tests", json={"name": "Our dock photos", "rulebook_id": team["rulebook"]["id"]}).json()
    assert s["status"] == "ready" and s["config"]["kind"] == "photos"
    sid = s["id"]

    # uploads: hidden data removed, bad and duplicate files refused
    r = upload(eng, sid, photo_bytes(gps=True))
    assert r.status_code == 200, r.text
    p1 = r.json()
    img = eng.get(p1["image"]).content
    assert not Image.open(io.BytesIO(img)).getexif(), "location and camera data are stripped"
    assert upload(eng, sid, photo_bytes(gps=True)).status_code == 409, "the same photo twice is refused"
    assert upload(eng, sid, b"not an image").json()["error"]["code"] == "bad_image"
    assert upload(eng, sid, photo_bytes(size=(120, 120))).json()["error"]["code"] == "too_small"
    assert upload(viewer, sid, photo_bytes(color=(1, 2, 3))).status_code == 403
    big = upload(eng, sid, photo_bytes(color=(10, 200, 30), size=(3200, 2000), fmt="PNG"))
    assert big.status_code == 200 and max(big.json()["width"], big.json()["height"]) == 1600, "large photos are scaled down"
    p2 = big.json()

    # questions of each kind
    q1 = eng.post(f"/api/photos/{p1['id']}/questions", json={"kind": "rule", "rule": "SEP-FORK", "answer": True}).json()
    assert q1["status"] == "pending" and q1["answer_type"] == "boolean"
    q2 = eng.post(f"/api/photos/{p1['id']}/questions", json={"kind": "count", "thing": "people", "answer": 3}).json()
    q3 = eng.post(f"/api/photos/{p2['id']}/questions", json={"kind": "yesno", "text": "Is the fire exit blocked", "answer": False}).json()
    assert q3["question"].endswith("?")
    assert eng.post(f"/api/photos/{p1['id']}/questions", json={"kind": "rule", "rule": "NOPE", "answer": True}).status_code == 400
    assert eng.post(f"/api/photos/{p1['id']}/questions", json={"kind": "count", "thing": "people", "answer": 3}).status_code == 409
    assert eng.post(f"/api/photos/{p1['id']}/questions", json={"kind": "count", "thing": "carts", "answer": -1}).status_code == 400
    st = eng.get(f"/api/suites/{sid}").json()["counts"]
    assert st["pending"] == 3 and st["valid"] == 0 and st["quarantined"] == 0

    # nothing counts until a second person confirms it
    assert eng.post(f"/api/suites/{sid}/lock").status_code == 400, "an empty photo test cannot be locked"
    assert eng.post(f"/api/tasks/{q1['id']}/review", json={"verdict": "confirm"}).json()["error"]["code"] == "same_person"
    for q in (q1, q2):
        r = rev.post(f"/api/tasks/{q['id']}/review", json={"verdict": "confirm"})
        assert r.status_code == 200 and r.json()["status"] == "valid", r.text
    assert rev.post(f"/api/tasks/{q3['id']}/review", json={"verdict": "flag", "note": "The exit is out of frame"}).json()["status"] == "quarantined"
    st = eng.get(f"/api/suites/{sid}").json()["counts"]
    assert st["valid"] == 2 and st["quarantined"] == 1 and st["pending"] == 0

    # generator-only actions do not apply to photo tests
    assert eng.post(f"/api/suites/{sid}/rerun").json()["error"]["code"] == "photo_test"

    # evaluations run on confirmed photo tasks and lock the test with a fingerprint
    models = owner.get("/api/models").json()["models"]
    base = [m["id"] for m in models if m["model_id"] in ("random", "always_safe")]
    ev = eng.post("/api/evaluations", json={"suite_id": sid, "model_ids": base}).json()
    ev = wait(owner, f"/api/evaluations/{ev['id']}", lambda d: d["status"] in ("completed", "failed"))
    assert ev["status"] == "completed"
    safe = next(m for m in ev["summary"]["models"] if m["model_id"] == "always_safe")
    assert safe["n"] == 2, "only confirmed answers are used"
    assert "SEP-FORK" in safe["hazards"] and safe["hazards"]["SEP-FORK"]["caught"] == 0, "a missed hazard in a photo counts against the model"
    real = owner.get(f"/api/evaluations/{ev['id']}/realism").json()
    assert real["kind"] == "photos" and real["result"] is None, "reference models alone give nothing to compare with"
    s = eng.get(f"/api/suites/{sid}").json()
    assert s["locked"] and s["fingerprint"]
    assert upload(eng, sid, photo_bytes(color=(9, 9, 9))).json()["error"]["code"] == "locked"
    assert eng.delete(f"/api/photos/{p1['id']}").json()["error"]["code"] == "locked"


def test_photo_isolation(team):
    s = team["engineer"].post("/api/photo-tests", json={"name": "Private", "rulebook_id": team["rulebook"]["id"]}).json()
    p = upload(team["engineer"], s["id"], photo_bytes(color=(44, 55, 66))).json()
    with TestClient(app, base_url="http://localhost") as boot:
        other = client(boot)
        other.post("/api/auth/signup", json={"name": "Ola", "email": "ola@example.com", "password": PW, "workspace": "Elsewhere"})
        assert other.get(f"/api/suites/{s['id']}/photos").status_code == 404
        assert other.get(p["image"]).status_code == 404
        assert other.post(f"/api/photos/{p['id']}/questions", json={"kind": "count", "thing": "people", "answer": 1}).status_code == 404
