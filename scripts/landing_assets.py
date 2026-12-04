"""Render the scene images used on the marketing pages (run from backend/: python ../scripts/landing_assets.py)."""
import json
import random
from pathlib import Path

from app.engine import catalog as C
from app.engine import questions as Q
from app.engine import render as RR
from app.engine.scene import SceneBuildError, build_scene

OUT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "img" / "scenes"
OUT.mkdir(parents=True, exist_ok=True)


def find(env, band, cat, want=lambda t: True, seeds=range(100, 400)):
    rb = C.template_copy({"warehouse": "warehouse", "dock": "dock", "production": "production"}[env])
    for s in seeds:
        try:
            sc = build_scene(s, env, band, rb)
        except SceneBuildError:
            continue
        ctx = Q.Context(sc, rb)
        t = Q.BUILDERS[cat](ctx, random.Random(s))
        if t and want(t):
            return sc, t
    raise SystemExit(f"nothing for {env} {cat}")


manifest = {}
specs = [
    ("hero", "warehouse", "hard", "route", "camera", "clear", lambda t: t["meta"].get("trap")),
    ("rule", "warehouse", "medium", "rule", "camera", "clear", lambda t: t["answer"]["value"] is True and t["meta"].get("hazard") == "SEP-FORK"),
    ("plan", "warehouse", "medium", "ppe", "plan", "clear", lambda t: len(t["answer"]["value"]) >= 1),
    ("dock", "dock", "medium", "relation", "camera", "glare", lambda t: True),
    ("production", "production", "medium", "detection", "camera", "low_light", lambda t: True),
    ("night", "warehouse", "hard", "audit", "camera", "low_light", lambda t: len(t["answer"]["value"]) >= 2),
]
for name, env, band, cat, view, cond, want in specs:
    sc, t = find(env, band, cat, want)
    data, mime, info, _ = RR.render(sc, view, cond)
    ext = "png" if mime == "image/png" else "jpg"
    (OUT / f"{name}.{ext}").write_bytes(data)
    manifest[name] = {"src": f"/img/scenes/{name}.{ext}", "frame": info["frame"], "tags": info["tags"], "evidence": t.get("evidence", []),
                      "question": t["question"], "answer": t["answer"], "answer_type": t["answer_type"], "category": cat, "view": view, "condition": cond}
    print(name, len(data) // 1024, "KB", t["question"][:80])
(OUT / "manifest.json").write_text(json.dumps(manifest))
