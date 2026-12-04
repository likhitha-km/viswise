"""Photo tests: a team's own site photos, each with questions whose answers a person gives and a second person confirms.

Generated tests prove every answer from a known layout. Real photos have no layout, so the answer comes from people instead:
whoever adds a question records the right answer, and it only counts once someone else confirms it (the two-person rule).
Confirmed photo tasks behave like any other task, so evaluations, verdicts and reports work unchanged.
"""
from __future__ import annotations

import io
import re
import secrets

from fastapi import APIRouter, Depends, Request
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core import storage
from ..core.config import get_settings
from ..engine import catalog as C
from ..models import Blob, Membership, Review, Scene, Suite, Task
from ..services import audit
from ..services import suites as SS
from .deps import ApiError, Ctx, ctx, need
from .library import _rb, _suite, _suite_out, _task_out

router = APIRouter(prefix="/api", tags=["photos"])

PHOTO_VERSION = "photo-1"
MAX_UPLOAD = 12 * 1024 * 1024
MAX_PIXELS = 40_000_000
LONGEST_SIDE = 1600
ACCEPTED = {"JPEG", "PNG", "WEBP"}
MAX_QUESTIONS_PER_PHOTO = 12


def is_photo_suite(s: Suite) -> bool:
    return (s.config or {}).get("kind") == "photos"


def _photo_suite(c: Ctx, sid: str, edit: bool = False) -> Suite:
    s = _suite(c, sid)
    if not is_photo_suite(s):
        raise ApiError(400, "This test is built from generated scenes, so photos cannot be added to it.", "not_photo_test")
    if edit and s.locked_at:
        raise ApiError(400, "This test is locked, so its photos and questions can no longer change.", "locked")
    return s


def _scene(c: Ctx, scene_id: str, edit: bool = False) -> tuple[Scene, Suite]:
    sc = c.db.get(Scene, scene_id)
    if sc is None:
        raise ApiError(404, "Photo not found.", "not_found")
    s = _photo_suite(c, sc.suite_id, edit)
    return sc, s


def clean_image(data: bytes) -> tuple[bytes, int, int]:
    """Decode, check and re-encode an uploaded photo. Re-encoding drops every bit of hidden data, including location."""
    if not data:
        raise ApiError(400, "That file is empty.", "empty_file")
    if len(data) > MAX_UPLOAD:
        raise ApiError(413, "Photos can be up to 12 MB.", "too_large")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            w, h = probe.size
            probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ApiError(400, "That file is not a photo we can read. Use a JPEG, PNG or WebP image.", "bad_image")
    if fmt not in ACCEPTED:
        raise ApiError(400, "Use a JPEG, PNG or WebP image.", "bad_format")
    if w * h > MAX_PIXELS:
        raise ApiError(400, "That photo is too large. Use one under 40 megapixels.", "too_many_pixels")
    if min(w, h) < 200:
        raise ApiError(400, "That photo is too small to judge. Use one at least 200 pixels on each side.", "too_small")
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im)  # keep the photo the right way up once its hidden data is gone
        im = im.convert("RGB")
        scale = LONGEST_SIDE / max(im.size)
        if scale < 1:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88, optimize=True)
        return buf.getvalue(), im.width, im.height


# --------------------------------------------------------------------------------------
# Photo tests
# --------------------------------------------------------------------------------------
class PhotoSuiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    rulebook_id: str


@router.post("/photo-tests")
def create_photo_test(body: PhotoSuiteIn, c: Ctx = Depends(need("build"))):
    rb = _rb(c, body.rulebook_id)
    snap = {"id": rb.id, "name": rb.name, "version": rb.version, "rules": rb.rules, "policy": rb.policy, "template": rb.template}
    s = Suite(workspace_id=c.workspace.id, name=body.name.strip(), rulebook_id=rb.id, rulebook_snapshot=snap,
              config={"kind": "photos", "environments": [], "views": ["photo"], "conditions": ["as_taken"]}, seed=secrets.randbelow(2 ** 31 - 1),
              generator_version=PHOTO_VERSION, created_by=c.user.id, status="ready", progress=1.0, message="")
    c.db.add(s)
    c.db.flush()
    SS._refresh_counts(c.db, s)
    audit.record(c.db, c.workspace.id, c.user.id, "suite.created", f"Started photo test {s.name}", "suite", s.id, c.ip)
    c.db.commit()
    return _suite_out(s, rb.name)


def _photo_out(sc: Scene, tasks: list[Task]) -> dict:
    g = sc.graph or {}
    return {"id": sc.id, "key": sc.key, "name": g.get("name", ""), "width": g.get("width"), "height": g.get("height"),
            "image": f"/api/images/{g.get('sha')}", "added_by": g.get("added_by"),
            "questions": [_question_out(t) for t in sorted(tasks, key=lambda t: t.idx)]}


def _question_out(t: Task) -> dict:
    d = _task_out(t)
    d["kind"] = (t.meta or {}).get("photo_kind")
    d["labeled_by"] = (t.meta or {}).get("labeled_by")
    return d


@router.get("/suites/{sid}/photos")
def list_photos(sid: str, c: Ctx = Depends(ctx)):
    s = _photo_suite(c, sid)
    scenes = c.db.execute(select(Scene).where(Scene.suite_id == s.id).order_by(Scene.key)).scalars().all()
    by_scene: dict[str, list[Task]] = {}
    for t in c.db.execute(select(Task).where(Task.suite_id == s.id)).scalars():
        by_scene.setdefault(t.scene_id, []).append(t)
    solo = _member_count(c) <= 1
    rb = s.rulebook_snapshot.get("rules", {})
    rules = [{"code": k, "name": C.RULES[k]["name"], "severity": rb[k]["severity"], "statement": C.rule_statement(k, rb[k]["params"])}
             for k in C.RULE_ORDER if k in rb and rb[k].get("enabled")]
    return {"photos": [_photo_out(sc, by_scene.get(sc.id, [])) for sc in scenes], "limit": get_settings().max_suite_scenes,
            "solo": solo, "rules": rules, "max_questions": MAX_QUESTIONS_PER_PHOTO}


@router.post("/suites/{sid}/photos")
async def upload_photo(sid: str, request: Request, name: str = "", c: Ctx = Depends(need("build"))):
    s = _photo_suite(c, sid, edit=True)
    n = c.db.execute(select(func.count()).select_from(Scene).where(Scene.suite_id == s.id)).scalar()
    if n >= get_settings().max_suite_scenes:
        raise ApiError(400, f"A test can have at most {get_settings().max_suite_scenes} photos.", "too_many")
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_UPLOAD:
            raise ApiError(413, "Photos can be up to 12 MB.", "too_large")
    data, w, h = clean_image(bytes(raw))
    sha = storage.put(data)
    for sc in c.db.execute(select(Scene).where(Scene.suite_id == s.id)).scalars():
        if (sc.graph or {}).get("sha") == sha:
            raise ApiError(409, "This photo is already in the test.", "duplicate")
    if not c.db.execute(select(Blob.id).where(Blob.workspace_id == c.workspace.id, Blob.sha256 == sha)).first():
        c.db.add(Blob(workspace_id=c.workspace.id, sha256=sha, mime="image/jpeg", size=len(data), width=w, height=h))
    last = c.db.execute(select(func.max(Scene.key)).where(Scene.suite_id == s.id)).scalar()
    idx = int(last[1:]) + 1 if last and last[1:].isdigit() else 1
    label = re.sub(r"[^\w .,()-]+", "", name).strip()[:80] or f"Photo {idx}"
    sc = Scene(suite_id=s.id, key=f"p{idx:04d}", env="photo", graph={"kind": "photo", "name": label, "sha": sha, "width": w, "height": h, "added_by": c.user.id})
    c.db.add(sc)
    c.db.flush()
    SS._refresh_counts(c.db, s)
    audit.record(c.db, c.workspace.id, c.user.id, "photo.added", f"Added a photo to {s.name}", "suite", s.id, c.ip)
    c.db.commit()
    return _photo_out(sc, [])


@router.delete("/photos/{scene_id}")
def delete_photo(scene_id: str, c: Ctx = Depends(need("build"))):
    sc, s = _scene(c, scene_id, edit=True)
    for t in c.db.execute(select(Task).where(Task.scene_id == sc.id)).scalars():
        c.db.delete(t)
    c.db.delete(sc)
    c.db.flush()
    SS._refresh_counts(c.db, s)
    audit.record(c.db, c.workspace.id, c.user.id, "photo.removed", f"Removed a photo from {s.name}", "suite", s.id, c.ip)
    c.db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------------------
# Questions
# --------------------------------------------------------------------------------------
class QuestionIn(BaseModel):
    kind: str  # rule | count | yesno
    rule: str | None = None
    thing: str = Field(default="", max_length=80)
    text: str = Field(default="", max_length=300)
    answer: bool | int


def _build_question(body: QuestionIn, s: Suite) -> dict:
    rules = s.rulebook_snapshot.get("rules", {})
    if body.kind == "rule":
        if not body.rule or body.rule not in rules or not rules[body.rule].get("enabled"):
            raise ApiError(400, "Choose one of the site rules that is switched on in this rulebook.", "bad_rule", "rule")
        if not isinstance(body.answer, bool):
            raise ApiError(400, "Say whether the photo breaks the rule.", "bad_answer", "answer")
        name = C.RULES[body.rule]["name"]
        return {"category": "rule", "answer_type": "boolean", "answer": {"value": body.answer}, "rules": [body.rule],
                "question": f"Does anything in this photo break site rule {body.rule} ({name.lower()})?",
                "meta": {"hazard": body.rule, "positive": body.answer}}
    if body.kind == "count":
        thing = re.sub(r"\s+", " ", body.thing).strip()
        if len(thing) < 2:
            raise ApiError(400, "Say what to count, for example people or forklifts.", "bad_thing", "thing")
        if isinstance(body.answer, bool) or not isinstance(body.answer, int) or not 0 <= body.answer <= 200:
            raise ApiError(400, "Enter how many there are, from 0 to 200.", "bad_answer", "answer")
        return {"category": "counting", "answer_type": "integer", "answer": {"value": body.answer}, "rules": [],
                "question": f"How many {thing} can you see in this photo?", "meta": {"thing": thing}}
    if body.kind == "yesno":
        text = re.sub(r"\s+", " ", body.text).strip()
        if len(text) < 8:
            raise ApiError(400, "Write the question in a few words, for example: Is the fire exit blocked?", "bad_text", "text")
        if not isinstance(body.answer, bool):
            raise ApiError(400, "Choose yes or no as the right answer.", "bad_answer", "answer")
        if not text.endswith("?"):
            text += "?"
        return {"category": "detection", "answer_type": "boolean", "answer": {"value": body.answer}, "rules": [], "question": text,
                "meta": {"custom": True}}
    raise ApiError(400, "Choose a kind of question.", "bad_kind", "kind")


@router.post("/photos/{scene_id}/questions")
def add_question(scene_id: str, body: QuestionIn, c: Ctx = Depends(need("build"))):
    sc, s = _scene(c, scene_id, edit=True)
    existing = c.db.execute(select(Task).where(Task.scene_id == sc.id)).scalars().all()
    if len(existing) >= MAX_QUESTIONS_PER_PHOTO:
        raise ApiError(400, f"A photo can have at most {MAX_QUESTIONS_PER_PHOTO} questions.", "too_many")
    q = _build_question(body, s)
    if any(t.question.lower() == q["question"].lower() for t in existing):
        raise ApiError(409, "This photo already has that question.", "duplicate")
    g = sc.graph or {}
    idx = (c.db.execute(select(func.max(Task.idx)).where(Task.suite_id == s.id)).scalar() or 0) + 1
    t = Task(suite_id=s.id, scene_id=sc.id, idx=idx, local=f"{sc.key}-{idx}", code=f"PH{idx:04d}", view="photo", condition="as_taken",
             category=q["category"], question=q["question"], answer_type=q["answer_type"], answer=q["answer"], rules=q["rules"],
             meta={**q["meta"], "photo_kind": body.kind, "labeled_by": c.user.id}, evidence=[],
             frame={"width": g.get("width"), "height": g.get("height")}, tags=[], difficulty=0.5, difficulty_factors={}, band="photo",
             blob_id=_blob_id(c, g.get("sha")), image_sha=g.get("sha"), status="pending", review="unreviewed",
             gates={"answer": {"ok": True, "detail": "Answer given by a person; waiting for a second person to confirm it."}})
    c.db.add(t)
    c.db.flush()
    SS._refresh_counts(c.db, s)
    audit.record(c.db, c.workspace.id, c.user.id, "task.added", f"Added a question to a photo in {s.name}", "task", t.id, c.ip)
    c.db.commit()
    return _question_out(t)


def _blob_id(c: Ctx, sha: str | None) -> str:
    b = c.db.execute(select(Blob.id).where(Blob.workspace_id == c.workspace.id, Blob.sha256 == sha)).scalar()
    if not b:
        raise ApiError(404, "Photo not found.", "not_found")
    return b


@router.delete("/photo-questions/{tid}")
def delete_question(tid: str, c: Ctx = Depends(need("build"))):
    t = c.db.get(Task, tid)
    if t is None:
        raise ApiError(404, "Question not found.", "not_found")
    s = _photo_suite(c, t.suite_id, edit=True)
    for r in c.db.execute(select(Review).where(Review.task_id == t.id)).scalars():
        c.db.delete(r)
    c.db.delete(t)
    c.db.flush()
    SS._refresh_counts(c.db, s)
    c.db.commit()
    return {"ok": True}


def _member_count(c: Ctx) -> int:
    return c.db.execute(select(func.count()).select_from(Membership).where(Membership.workspace_id == c.workspace.id)).scalar() or 0


def confirm_photo_task(c: Ctx, t: Task) -> None:
    """The two-person rule: whoever gave the answer cannot also be the one who confirms it, unless they work alone."""
    if (t.meta or {}).get("labeled_by") == c.user.id and _member_count(c) > 1:
        raise ApiError(403, "You gave this answer, so someone else needs to confirm it.", "same_person")
    t.status = "valid"
    g = dict(t.gates or {})
    g["answer"] = {"ok": True, "detail": "Answer given by one person and confirmed by another."}
    t.gates = g
