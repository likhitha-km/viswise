"""Deterministic raster renderer: overhead camera view and drafted safety plan.

Both depictions use the same frame (pixels per metre and offsets) so evidence
overlays line up with either image.
"""
from __future__ import annotations

import io
import math
import random
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import geometry as G

SS = 2  # supersampling factor
PPM = 38  # final pixels per metre
MARGIN = 32
FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _homography(src: list, dst: list) -> np.ndarray:
    """3x3 projective map taking the four src points onto the four dst points."""
    a, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    h = np.linalg.solve(np.array(a, dtype=float), np.array(b, dtype=float))
    return np.append(h, 1.0).reshape(3, 3)


ANGLED_TOP = 46  # pixels kept above the far wall for the camera caption and labels


def frame(scene: dict, view: str) -> dict:
    if view == "angled":
        # A camera high on the near wall looking across the floor. The floor is a plane, so a single
        # projective map gives the exact pixel of every floor point; answers do not change.
        cam = frame(scene, "camera")
        rng = random.Random(scene["seed"] * 31 + 5)
        w0, h0 = cam["width"], cam["height"]
        out_h = int(h0 * rng.uniform(0.66, 0.76)) + ANGLED_TOP
        sl, sr = rng.uniform(0.12, 0.24), rng.uniform(0.12, 0.24)
        dst = [(w0 * sl, ANGLED_TOP), (w0 * (1 - sr), ANGLED_TOP), (w0, out_h), (0, out_h)]
        src = [(-MARGIN / PPM, -MARGIN / PPM), (scene["w"] + MARGIN / PPM, -MARGIN / PPM),
               (scene["w"] + MARGIN / PPM, scene["h"] + MARGIN / PPM), (-MARGIN / PPM, scene["h"] + MARGIN / PPM)]
        H = _homography(src, dst)
        return {**cam, "height": out_h + 12, "H": [round(float(v), 9) for v in H.flatten()], "view": "angled"}
    w = int(scene["w"] * PPM + 2 * MARGIN)
    h = int(scene["h"] * PPM + 2 * MARGIN)
    legend = 124 if view == "plan" else 0
    return {"ppm": PPM, "ox": MARGIN, "oy": MARGIN, "width": w, "height": h + legend, "floor_w": scene["w"], "floor_h": scene["h"]}


def to_px(fr: dict, x: float, y: float) -> tuple[float, float]:
    """Floor position in metres to image pixels, for straight-down and angled views alike."""
    h = fr.get("H")
    if h:
        d = h[6] * x + h[7] * y + h[8]
        return (h[0] * x + h[1] * y + h[2]) / d, (h[3] * x + h[4] * y + h[5]) / d
    return fr["ox"] + x * fr["ppm"], fr["oy"] + y * fr["ppm"]


def local_scale(fr: dict, x: float, y: float) -> float:
    """Pixels per metre across the image at a floor position."""
    a, b = to_px(fr, x - 0.5, y), to_px(fr, x + 0.5, y)
    return math.hypot(b[0] - a[0], b[1] - a[1])


@lru_cache(maxsize=64)
def font(size: int, weight: str = "Regular", mono: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_DIR / ("JetBrainsMono.ttf" if mono else "Inter.ttf")
    f = ImageFont.truetype(str(path), size)
    try:
        f.set_variation_by_name(weight)
    except Exception:  # pragma: no cover - static font fallback
        pass
    return f


class Canvas:
    def __init__(self, fr: dict, bg: tuple):
        self.fr = fr
        self.img = Image.new("RGB", (fr["width"] * SS, fr["height"] * SS), bg[:3])
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def P(self, x: float, y: float) -> tuple[float, float]:
        return ((self.fr["ox"] + x * self.fr["ppm"]) * SS, (self.fr["oy"] + y * self.fr["ppm"]) * SS)

    def L(self, m: float) -> float:
        return m * self.fr["ppm"] * SS

    def rect(self, x, y, w, h, fill=None, outline=None, width=1, radius=0):
        a, b = self.P(x, y)
        c, d = self.P(x + w, y + h)
        if radius:
            self.d.rounded_rectangle([a, b, c, d], radius=self.L(radius), fill=fill, outline=outline, width=int(width * SS))
        else:
            self.d.rectangle([a, b, c, d], fill=fill, outline=outline, width=int(width * SS))

    def circle(self, x, y, r, fill=None, outline=None, width=1):
        cx, cy = self.P(x, y)
        rr = self.L(r)
        self.d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=fill, outline=outline, width=int(width * SS))

    def poly(self, pts, fill=None, outline=None, width=1):
        self.d.polygon([self.P(*p) for p in pts], fill=fill, outline=outline, width=int(width * SS) if outline else 0)

    def line(self, pts, fill, width=1.0):
        self.d.line([self.P(*p) for p in pts], fill=fill, width=max(1, int(width * SS)), joint="curve")

    def text(self, x, y, s, size, fill, weight="Medium", anchor="mm", mono=False):
        self.d.text(self.P(x, y), s, font=font(int(size * SS), weight, mono), fill=fill, anchor=anchor)

    def text_px(self, px, py, s, size, fill, weight="Medium", anchor="la", mono=False):
        self.d.text((px * SS, py * SS), s, font=font(int(size * SS), weight, mono), fill=fill, anchor=anchor)

    def finish(self) -> Image.Image:
        return self.img.resize((self.fr["width"], self.fr["height"]), Image.LANCZOS)


def _oriented_pts(cx, cy, length, width, heading, offset=0.0):
    poly = G._oriented(cx, cy, length, width, heading, offset)
    return list(poly.exterior.coords)[:-1]


def _blob(x, y, r, seed, n=28):
    rng = random.Random(seed)
    k = [rng.uniform(0.0, 0.35) for _ in range(4)]
    ph = [rng.uniform(0, 2 * math.pi) for _ in range(4)]
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        rr = r * (1 + k[0] * math.sin(2 * a + ph[0]) * 0.6 + k[1] * math.sin(3 * a + ph[1]) * 0.5 + k[2] * math.sin(5 * a + ph[2]) * 0.3)
        pts.append((x + math.cos(a) * rr * 1.15, y + math.sin(a) * rr * 0.85))
    return pts


# --------------------------------------------------------------------------------------
# Camera view
# --------------------------------------------------------------------------------------
def _concrete(fr: dict, seed: int, base=(150, 151, 145)) -> Image.Image:
    rng = np.random.default_rng(seed)
    w, h = fr["width"] * SS, fr["height"] * SS
    low = rng.normal(0, 1, (h // 64 + 2, w // 64 + 2)).astype(np.float32)
    low_img = Image.fromarray(((low - low.min()) / (np.ptp(low) + 1e-6) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    mid = rng.normal(0, 1, (h // 12 + 2, w // 12 + 2)).astype(np.float32)
    mid_img = Image.fromarray(((mid - mid.min()) / (np.ptp(mid) + 1e-6) * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)
    grain = rng.normal(0, 1, (h, w)).astype(np.float32)
    lo = np.asarray(low_img, dtype=np.float32) / 255.0 - 0.5
    mi = np.asarray(mid_img, dtype=np.float32) / 255.0 - 0.5
    v = lo * 26 + mi * 10 + grain * 5
    arr = np.stack([np.clip(base[i] + v, 0, 255) for i in range(3)], axis=-1).astype(np.uint8)
    return Image.fromarray(np.ascontiguousarray(arr, dtype=np.uint8))


def _shadow(c: Canvas, pts, off=0.12, alpha=70):
    c.poly([(x + off, y + off) for x, y in pts], fill=(0, 0, 0, alpha))


def _cam_rack(c: Canvas, r: dict, rng: random.Random):
    x, y, w, h = r["x"], r["y"], r["w"], r["h"]
    if r["kind"] == "machine":
        _shadow(c, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], 0.18, 90)
        c.rect(x, y, w, h, fill=(112, 122, 133, 255), radius=0.12)
        # hazard stripe frame
        step = 0.3
        for i in range(int((w + h) * 2 / step)):
            pass
        c.rect(x, y, w, h, outline=(235, 190, 40, 255), width=4, radius=0.12)
        c.rect(x + 0.25, y + 0.25, w - 0.5, h - 0.5, fill=(86, 96, 106, 255), radius=0.08)
        c.rect(x + w * 0.55, y + 0.35, w * 0.3, h * 0.25, fill=(52, 60, 68, 255), radius=0.05)
        c.circle(x + w * 0.25, y + h * 0.7, 0.22, fill=(60, 66, 72, 255), outline=(160, 168, 176, 255), width=2)
        c.text(x + w / 2, y + h - 0.32, r.get("label", "")[:9], 11, (230, 234, 238, 255), "SemiBold")
        return
    if r["kind"] == "conveyor":
        _shadow(c, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], 0.1, 70)
        c.rect(x, y, w, h, fill=(52, 55, 60, 255))
        n = int(w / 0.35)
        for i in range(n):
            xx = x + 0.1 + i * 0.35
            c.line([(xx, y + 0.06), (xx, y + h - 0.06)], (92, 96, 102, 255), 2)
        c.rect(x, y, w, 0.08, fill=(200, 205, 210, 255))
        c.rect(x, y + h - 0.08, w, 0.08, fill=(200, 205, 210, 255))
        for i in range(int(w / 2.2)):
            bx = x + 0.6 + i * 2.2 + rng.uniform(0, 0.8)
            c.rect(bx, y + 0.14, 0.55, h - 0.28, fill=(196, 152, 98, 255), outline=(150, 112, 70, 255), width=1)
        return
    _shadow(c, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], 0.16, 80)
    if r["kind"] == "staging":
        c.rect(x, y, w, h, fill=(84, 78, 70, 255))
        yy = y + 0.08
        while yy + 1.0 < y + h:
            c.rect(x + 0.06, yy, w - 0.12, 1.0, fill=(172, 134, 84, 255))
            if rng.random() < 0.85:
                c.rect(x + 0.12, yy + 0.06, w - 0.24, 0.88, fill=(205, 214, 220, 235), outline=(160, 172, 182, 255), width=1)
                c.line([(x + 0.15, yy + 0.2), (x + w - 0.2, yy + 0.75)], (235, 240, 244, 150), 2)
            yy += 1.12
        return
    c.rect(x, y, w, h, fill=(46, 48, 52, 255))
    slot = 1.3
    yy = y + 0.05
    while yy + 0.5 < y + h:
        sh = min(slot - 0.1, y + h - yy - 0.05)
        if rng.random() < 0.88:
            tone = rng.choice([(196, 152, 98), (184, 140, 88), (206, 166, 112), (176, 132, 82)])
            c.rect(x + 0.08, yy + 0.04, w - 0.16, sh - 0.08, fill=tone + (255,))
            c.line([(x + w / 2, yy + 0.06), (x + w / 2, yy + sh - 0.1)], (226, 200, 150, 255), 2)
            c.line([(x + 0.1, yy + sh / 2), (x + w - 0.1, yy + sh / 2)], (150, 110, 66, 180), 1)
        yy += slot
    c.rect(x, y, w, h, outline=(214, 88, 30, 255), width=3)
    yy = y
    while yy <= y + h + 0.01:
        c.rect(x - 0.04, yy - 0.05, 0.12, 0.1, fill=(30, 78, 156, 255))
        c.rect(x + w - 0.08, yy - 0.05, 0.12, 0.1, fill=(30, 78, 156, 255))
        yy += slot * 2


def _cam_pallet(c: Canvas, p: dict, rng: random.Random):
    x, y, w, h = p["x"], p["y"], p["w"], p["h"]
    _shadow(c, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], 0.14, 90)
    c.rect(x, y, w, h, fill=(172, 132, 82, 255))
    for i in range(5):
        yy = y + 0.04 + i * (h - 0.08) / 4.6
        c.rect(x + 0.03, yy, w - 0.06, 0.1, fill=(194, 152, 98, 255))
    m = 0.1
    c.rect(x + m, y + m, w - 2 * m, h - 2 * m, fill=(198, 156, 102, 255), outline=(140, 102, 60, 255), width=2)
    c.line([(x + w / 2, y + m), (x + w / 2, y + h - m)], (150, 112, 70, 255), 2)
    c.line([(x + m, y + h / 2), (x + w - m, y + h / 2)], (150, 112, 70, 255), 2)
    c.rect(x + m + 0.04, y + m + 0.04, (w - 2 * m) / 2 - 0.08, 0.14, fill=(240, 232, 214, 255))


def _cam_forklift(c: Canvas, f: dict):
    hx = f["heading"]
    a = math.radians(hx)
    ux, uy = math.cos(a), math.sin(a)
    if f["moving"]:
        sx, sy = G.forklift_front(f, 1.6)
        for k, alpha in ((0.95, 45), (0.75, 70), (0.55, 110), (0.35, 160)):
            pts = []
            for t in np.linspace(0, 2 * math.pi, 36):
                lx, ly = math.cos(t) * k * 1.15, math.sin(t) * k * 0.8
                pts.append((sx + ux * lx - uy * ly, sy + uy * lx + ux * ly))
            c.poly(pts, fill=(40, 110, 255, alpha))
        c.circle(sx, sy, 0.16, fill=(190, 220, 255, 230))
        for j in (-0.35, 0.0, 0.35):
            bx = f["x"] - ux * 1.5 - uy * j
            by = f["y"] - uy * 1.5 + ux * j
            c.line([(bx, by), (bx - ux * 1.4, by - uy * 1.4)], (235, 235, 235, 55), 3)
    body = _oriented_pts(f["x"], f["y"], G.FORK_BODY_L, G.FORK_BODY_W, hx)
    _shadow(c, body, 0.16, 100)
    # wheels
    for dl in (-0.75, 0.75):
        for dw in (-0.62, 0.62):
            wx = f["x"] + ux * dl - uy * dw
            wy = f["y"] + uy * dl + ux * dw
            c.poly(_oriented_pts(wx, wy, 0.5, 0.18, hx), fill=(20, 20, 20, 255))
    c.poly(body, fill=(244, 180, 0, 255), outline=(120, 86, 0, 255), width=2)
    c.poly(_oriented_pts(f["x"], f["y"], 0.62, G.FORK_BODY_W - 0.08, hx, offset=-G.FORK_BODY_L / 2 + 0.34), fill=(58, 58, 60, 255))
    c.poly(_oriented_pts(f["x"], f["y"], 1.0, 0.95, hx, offset=0.15), fill=(36, 38, 42, 235))
    for t in (-0.25, 0.25):
        p = _oriented_pts(f["x"] - uy * t, f["y"] + ux * t, 1.0, 0.05, hx, offset=0.15)
        c.poly(p, fill=(140, 140, 140, 255))
    c.circle(f["x"] - ux * 0.05, f["y"] - uy * 0.05, 0.18, fill=(20, 20, 22, 255))
    c.poly(_oriented_pts(f["x"], f["y"], 0.16, G.FORK_BODY_W + 0.1, hx, offset=G.FORK_BODY_L / 2 + 0.05), fill=(50, 52, 56, 255))
    for t in (-0.32, 0.32):
        c.poly(_oriented_pts(f["x"] - uy * t, f["y"] + ux * t, G.FORK_TINE_L, 0.12, hx, offset=G.FORK_BODY_L / 2 + 0.12 + G.FORK_TINE_L / 2),
               fill=(150, 152, 156, 255), outline=(80, 80, 84, 255), width=1)
    c.circle(f["x"] - ux * 0.7, f["y"] - uy * 0.7, 0.09, fill=(255, 140, 0, 255))


def _cam_worker(c: Canvas, w: dict):
    a = math.radians(w["heading"])
    ux, uy = math.cos(a), math.sin(a)
    x, y = w["x"], w["y"]
    c.poly(_oriented_pts(x + 0.14, y + 0.14, 0.42, 0.76, w["heading"]), fill=(0, 0, 0, 80))
    for side in (-1, 1):
        ax, ay = x - uy * side * 0.38 + ux * 0.06, y + ux * side * 0.38 + uy * 0.06
        c.circle(ax, ay, 0.105, fill=_hex(w["vest_color"]) if w["vest"] else _hex(w["shirt"]))
        c.circle(ax + ux * 0.12, ay + uy * 0.12, 0.07, fill=(206, 160, 128, 255))
    torso = _oriented_pts(x, y, 0.42, 0.72, w["heading"])
    c.poly(torso, fill=_hex(w["vest_color"]) if w["vest"] else _hex(w["shirt"]), outline=(30, 30, 30, 140), width=1)
    if w["vest"]:
        for t in (-0.27, 0.27):
            c.poly(_oriented_pts(x - uy * t, y + ux * t, 0.4, 0.07, w["heading"]), fill=(226, 230, 234, 255))
    if w["hat"]:
        c.circle(x, y, 0.245, fill=_shade(_hex(w["hat_color"]), 0.8))
        c.circle(x, y, 0.2, fill=_hex(w["hat_color"]))
        c.line([(x - ux * 0.17, y - uy * 0.17), (x + ux * 0.17, y + uy * 0.17)], _shade(_hex(w["hat_color"]), 0.8), 2)
    else:
        c.circle(x + ux * 0.05, y + uy * 0.05, 0.17, fill=(206, 160, 128, 255))
        c.circle(x - ux * 0.03, y - uy * 0.03, 0.16, fill=_hex(w["hair"]))


def _hex(h: str, alpha: int = 255) -> tuple:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _shade(col: tuple, k: float) -> tuple:
    return (int(col[0] * k), int(col[1] * k), int(col[2] * k), col[3] if len(col) > 3 else 255)


def _cam_spill(c: Canvas, s: dict):
    pts = _blob(s["x"], s["y"], s["r"], s["shape_seed"])
    c.poly(pts, fill=(40, 52, 60, 150))
    inner = _blob(s["x"] - 0.08, s["y"] - 0.06, s["r"] * 0.55, s["shape_seed"] + 1)
    c.poly(inner, fill=(30, 40, 48, 90))
    c.poly(_blob(s["x"] - s["r"] * 0.3, s["y"] - s["r"] * 0.25, s["r"] * 0.2, s["shape_seed"] + 2, 16), fill=(255, 255, 255, 70))
    for cx, cy in s["cones"]:
        c.rect(cx - 0.17, cy - 0.17, 0.34, 0.34, fill=(30, 30, 30, 255), radius=0.04)
        c.circle(cx, cy, 0.15, fill=(255, 102, 0, 255))
        c.circle(cx, cy, 0.09, fill=(250, 250, 250, 255))
        c.circle(cx, cy, 0.05, fill=(255, 102, 0, 255))


def _cam_exit(c: Canvas, e: dict):
    half = e["width"] / 2
    x, y = e["x"], e["y"]
    t = 0.3
    if e["side"] in ("top", "bottom"):
        yy = y - t if e["side"] == "top" else y
        c.rect(x - half, yy, e["width"], t, fill=(26, 140, 74, 255))
        c.rect(x - half + 0.06, yy + 0.06, e["width"] - 0.12, t - 0.12, fill=(40, 170, 96, 255))
        sy = y + 0.45 if e["side"] == "top" else y - 0.45
        sx = x + half + 0.75
    else:
        xx = x - t if e["side"] == "left" else x
        c.rect(xx, y - half, t, e["width"], fill=(26, 140, 74, 255))
        c.rect(xx + 0.06, y - half + 0.06, t - 0.12, e["width"] - 0.12, fill=(40, 170, 96, 255))
        sx = x + 0.75 if e["side"] == "left" else x - 0.75
        sy = y - half - 0.45
    c.rect(sx - 0.52, sy - 0.2, 1.04, 0.4, fill=(16, 150, 70, 255), radius=0.05)
    c.text(sx, sy, "EXIT", 10.5, (255, 255, 255, 255), "Bold")
    e["_sign"] = (sx, sy)


def _cam_extinguisher(c: Canvas, x: dict):
    c.rect(x["x"] - 0.2, x["y"] - 0.2, 0.4, 0.4, fill=(200, 28, 28, 255), radius=0.04)
    c.circle(x["x"], x["y"], 0.13, fill=(236, 46, 40, 255), outline=(120, 10, 10, 255), width=2)
    c.circle(x["x"], x["y"], 0.05, fill=(30, 30, 30, 255))


def render_camera_base(scene: dict, with_tags: bool = True, floor_only: bool = False) -> tuple[Image.Image, dict]:
    fr = frame(scene, "camera")
    seed = scene["seed"]
    rng = random.Random(seed * 7 + 3)
    c = Canvas(fr, (44, 46, 48, 255))
    floor = _concrete(fr, seed)
    c.img.paste(floor, (0, 0))
    # outside the walls
    W, H = scene["w"], scene["h"]
    c.d.rectangle([0, 0, c.img.width, c.P(0, 0)[1] - 1], fill=(40, 42, 45, 255))
    c.d.rectangle([0, c.P(0, H)[1], c.img.width, c.img.height], fill=(40, 42, 45, 255))
    c.d.rectangle([0, 0, c.P(0, 0)[0] - 1, c.img.height], fill=(40, 42, 45, 255))
    c.d.rectangle([c.P(W, 0)[0], 0, c.img.width, c.img.height], fill=(40, 42, 45, 255))
    # slab joints
    for gx in range(6, int(W), 6):
        c.line([(gx, 0), (gx, H)], (120, 121, 116, 160), 1)
    for gy in range(6, int(H), 6):
        c.line([(0, gy), (W, gy)], (120, 121, 116, 160), 1)
    # faint tyre marks only (never blob-shaped, so they cannot be mistaken for spills)
    for _ in range(5):
        ty = rng.uniform(1, H - 1)
        tx = rng.uniform(1, W - 8)
        c.line([(tx, ty), (tx + rng.uniform(3, 7), ty + rng.uniform(-0.4, 0.4))], (110, 110, 104, 40), 3)

    for lane in scene["lanes"]:
        c.rect(lane["x"], lane["y"], lane["w"], lane["h"], fill=(70, 72, 70, 40))
        c.rect(lane["x"], lane["y"], lane["w"], 0.12, fill=(240, 196, 25, 255))
        c.rect(lane["x"], lane["y"] + lane["h"] - 0.12, lane["w"], 0.12, fill=(240, 196, 25, 255))
        mid = lane["y"] + lane["h"] / 2
        xx = 1.0
        while xx < lane["w"] - 1.0:
            c.rect(xx, mid - 0.04, 1.0, 0.08, fill=(236, 236, 228, 180))
            xx += 2.2
        for ax, d in ((4.0, 1), (lane["w"] - 4.0, -1)):
            ay = mid - 0.65 if d == 1 else mid + 0.65
            c.poly([(ax - 0.6 * d, ay - 0.18), (ax + 0.2 * d, ay - 0.18), (ax + 0.2 * d, ay - 0.36), (ax + 0.7 * d, ay),
                    (ax + 0.2 * d, ay + 0.36), (ax + 0.2 * d, ay + 0.18), (ax - 0.6 * d, ay + 0.18)], fill=(236, 236, 228, 190))
    for cr in scene["crossings"]:
        n = int(cr["h"] / 0.5)
        for i in range(n):
            c.rect(cr["x"], cr["y"] + 0.15 + i * 0.5, cr["w"], 0.26, fill=(244, 244, 238, 235))
    for wk in scene["walkways"]:
        c.rect(wk["x"], wk["y"], wk["w"], wk["h"], fill=(58, 150, 84, 220))
        c.rect(wk["x"], wk["y"], wk["w"], wk["h"], outline=(240, 240, 232, 230), width=3)
        horiz = wk["w"] > wk["h"]
        n = int((wk["w"] if horiz else wk["h"]) / 4.5)
        for i in range(n):
            px = wk["x"] + 2.2 + i * 4.5 if horiz else wk["x"] + wk["w"] / 2
            py = wk["y"] + wk["h"] / 2 if horiz else wk["y"] + 2.2 + i * 4.5
            c.circle(px, py - 0.22, 0.1, fill=(240, 244, 236, 200))
            c.rect(px - 0.08, py - 0.1, 0.16, 0.36, fill=(240, 244, 236, 200), radius=0.05)
    for b in scene["bays"]:
        c.rect(b["x"], b["y"], b["w"], b["h"], outline=(240, 240, 232, 220), width=3)
        c.text(b["x"] + b["w"] / 2, b["y"] + b["h"] - 0.3, "PARK", 9, (240, 240, 232, 220), "Bold")
    for dk in scene.get("docks", []):
        c.rect(dk["x"], -0.3, dk["w"], 0.3, fill=(110, 116, 122, 255))
        for i in range(6):
            c.line([(dk["x"] + 0.1, -0.27 + i * 0.05), (dk["x"] + dk["w"] - 0.1, -0.27 + i * 0.05)], (80, 84, 90, 255), 1)
        c.rect(dk["x"] - 0.25, 0.0, 0.22, 0.3, fill=(30, 30, 30, 255))
        c.rect(dk["x"] + dk["w"] + 0.03, 0.0, 0.22, 0.3, fill=(30, 30, 30, 255))
        c.text(dk["x"] + dk["w"] / 2, 1.05, dk["id"], 13, (236, 236, 228, 210), "Bold")
        c.rect(dk["x"], 0.0, dk["w"], 0.12, fill=(240, 196, 25, 255))
    for s in scene["spills"]:
        _cam_spill(c, s)
    for r in scene["racks"]:
        _cam_rack(c, r, rng)
    for p in scene["pallets"]:
        _cam_pallet(c, p, rng)
    # walls
    wt = 0.3
    wall = (78, 82, 88, 255)
    c.rect(-wt, -wt, W + 2 * wt, wt, fill=wall)
    c.rect(-wt, H, W + 2 * wt, wt, fill=wall)
    c.rect(-wt, 0, wt, H, fill=wall)
    c.rect(W, 0, wt, H, fill=wall)
    for dk in scene.get("docks", []):
        c.rect(dk["x"], -0.3, dk["w"], 0.3, fill=(110, 116, 122, 255))
    for e in scene["exits"]:
        _cam_exit(c, e)
    for x in scene["extinguishers"]:
        _cam_extinguisher(c, x)
    for f in scene["forklifts"]:
        _cam_forklift(c, f)
    if floor_only:  # full resolution, no people, labels or captions
        for e in scene["exits"]:
            e.pop("_sign", None)
        return c.img, {"frame": fr}
    for w in scene["workers"]:
        _cam_worker(c, w)
    tags = _tags(c, scene, style="camera") if with_tags else []
    _scale_bar(c, scene, dark=False)
    cam = f"CAM {(scene['seed'] % 17) + 1:02d}"
    c.text_px(MARGIN + 6, 9, f"{cam}  ·  {scene['env'].upper()}", 12, (230, 232, 226, 255), "SemiBold", mono=True)
    ts = f"2026-11-{(scene['seed'] % 27) + 1:02d}  {(scene['seed'] % 12) + 7:02d}:{(scene['seed'] * 7) % 60:02d}:{(scene['seed'] * 13) % 60:02d}"
    c.text_px(fr["width"] - MARGIN - 6, 9, ts, 12, (230, 232, 226, 255), "Medium", anchor="ra", mono=True)
    img = c.finish()
    for e in scene["exits"]:
        e.pop("_sign", None)
    return img, {"frame": fr, "tags": tags}


# --------------------------------------------------------------------------------------
# Safety plan
# --------------------------------------------------------------------------------------
INK = (24, 26, 34, 255)
PAPER = (248, 247, 240, 255)


def render_plan(scene: dict, with_tags: bool = True) -> tuple[Image.Image, dict]:
    fr = frame(scene, "plan")
    c = Canvas(fr, PAPER)
    W, H = scene["w"], scene["h"]
    for gx in range(0, int(W) + 1):
        c.line([(gx, 0), (gx, H)], (226, 224, 212, 255) if gx % 5 else (204, 202, 188, 255), 1)
    for gy in range(0, int(H) + 1):
        c.line([(0, gy), (W, gy)], (226, 224, 212, 255) if gy % 5 else (204, 202, 188, 255), 1)
    for lane in scene["lanes"]:
        c.rect(lane["x"], lane["y"], lane["w"], lane["h"], fill=(255, 240, 170, 255))
        for yy in (lane["y"], lane["y"] + lane["h"]):
            xx = 0.0
            while xx < lane["w"]:
                c.line([(xx, yy), (min(lane["w"], xx + 0.8), yy)], INK, 2)
                xx += 1.2
        c.text(lane["w"] / 2, lane["y"] + lane["h"] / 2, "VEHICLE LANE", 11, (120, 100, 30, 255), "SemiBold")
    for cr in scene["crossings"]:
        c.rect(cr["x"], cr["y"], cr["w"], cr["h"], fill=PAPER, outline=INK, width=1)
        for i in range(int(cr["h"] / 0.5)):
            c.rect(cr["x"] + 0.1, cr["y"] + 0.15 + i * 0.5, cr["w"] - 0.2, 0.22, fill=(60, 62, 70, 255))
    for wk in scene["walkways"]:
        c.rect(wk["x"], wk["y"], wk["w"], wk["h"], fill=(214, 238, 214, 255), outline=(40, 120, 60, 255), width=2)
        horiz = wk["w"] > wk["h"]
        if horiz:
            c.text(wk["x"] + wk["w"] / 2, wk["y"] + wk["h"] / 2, "WALKWAY", 10, (40, 110, 60, 255), "SemiBold")
    for b in scene["bays"]:
        c.rect(b["x"], b["y"], b["w"], b["h"], outline=INK, width=1)
    for r in scene["racks"]:
        x, y, w, h = r["x"], r["y"], r["w"], r["h"]
        if r["kind"] == "machine":
            c.rect(x, y, w, h, fill=(206, 210, 216, 255), outline=INK, width=2)
            c.text(x + w / 2, y + h / 2, r.get("label", ""), 10, INK, "SemiBold")
            continue
        c.rect(x, y, w, h, fill=(236, 233, 222, 255), outline=INK, width=2)
        if r["kind"] == "conveyor":
            for i in range(int(w / 0.5)):
                c.line([(x + 0.2 + i * 0.5, y), (x + 0.2 + i * 0.5, y + h)], INK, 1)
            continue
        k = 0.0
        while k < w + h:
            p1 = (x + min(k, w), y + max(0.0, k - w))
            p2 = (x + max(0.0, k - h), y + min(k, h))
            c.line([p1, p2], (110, 110, 116, 255), 1)
            k += 0.45
    for p in scene["pallets"]:
        c.rect(p["x"], p["y"], p["w"], p["h"], fill=(222, 196, 150, 255), outline=INK, width=2)
        c.line([(p["x"], p["y"]), (p["x"] + p["w"], p["y"] + p["h"])], INK, 1.5)
        c.line([(p["x"] + p["w"], p["y"]), (p["x"], p["y"] + p["h"])], INK, 1.5)
    for s in scene["spills"]:
        c.poly(_blob(s["x"], s["y"], s["r"], s["shape_seed"]), fill=(150, 196, 226, 255), outline=(30, 80, 130, 255), width=2)
        for cx, cy in s["cones"]:
            c.poly([(cx, cy - 0.22), (cx + 0.2, cy + 0.15), (cx - 0.2, cy + 0.15)], fill=(255, 112, 0, 255), outline=INK, width=1)
    # walls with openings
    wt = 0.25
    c.rect(-wt, -wt, W + 2 * wt, wt, fill=INK)
    c.rect(-wt, H, W + 2 * wt, wt, fill=INK)
    c.rect(-wt, 0, wt, H, fill=INK)
    c.rect(W, 0, wt, H, fill=INK)
    for dk in scene.get("docks", []):
        c.rect(dk["x"], -wt, dk["w"], wt, fill=PAPER)
        c.line([(dk["x"], -wt / 2), (dk["x"] + dk["w"], -wt / 2)], INK, 1)
        c.text(dk["x"] + dk["w"] / 2, 0.7, dk["id"], 11, INK, "SemiBold")
    for e in scene["exits"]:
        half = e["width"] / 2
        if e["side"] in ("top", "bottom"):
            yy = -wt if e["side"] == "top" else H
            c.rect(e["x"] - half, yy, e["width"], wt, fill=PAPER)
            sgn = 1 if e["side"] == "top" else -1
            c.line([(e["x"] - half, e["y"]), (e["x"] - half, e["y"] + sgn * e["width"])], (20, 130, 70, 255), 2)
            arc = [(e["x"] - half + math.sin(t) * e["width"], e["y"] + sgn * math.cos(t) * e["width"]) for t in np.linspace(0, math.pi / 2, 12)]
            c.line(arc, (20, 130, 70, 255), 1)
            lx, ly = e["x"] + half + 0.7, e["y"] + sgn * 0.55
        else:
            xx = -wt if e["side"] == "left" else W
            c.rect(xx, e["y"] - half, wt, e["width"], fill=PAPER)
            sgn = 1 if e["side"] == "left" else -1
            c.line([(e["x"], e["y"] - half), (e["x"] + sgn * e["width"], e["y"] - half)], (20, 130, 70, 255), 2)
            arc = [(e["x"] + sgn * math.cos(t) * e["width"], e["y"] - half + math.sin(t) * e["width"]) for t in np.linspace(0, math.pi / 2, 12)]
            c.line(arc, (20, 130, 70, 255), 1)
            lx, ly = e["x"] + sgn * 0.75, e["y"] - half - 0.5
        c.rect(lx - 0.5, ly - 0.2, 1.0, 0.4, fill=(20, 130, 70, 255), radius=0.05)
        c.text(lx, ly, "EXIT", 9.5, (255, 255, 255, 255), "Bold")
    for x in scene["extinguishers"]:
        c.circle(x["x"], x["y"], 0.24, fill=(210, 30, 30, 255), outline=INK, width=1)
        c.text(x["x"], x["y"], "F", 9, (255, 255, 255, 255), "Bold")
    for f in scene["forklifts"]:
        body = _oriented_pts(f["x"], f["y"], G.FORK_BODY_L, G.FORK_BODY_W, f["heading"])
        a = math.radians(f["heading"])
        ux, uy = math.cos(a), math.sin(a)
        if f["moving"]:
            sx, sy = G.forklift_front(f, 1.6)
            fx, fy = G.forklift_front(f, 0.0)
            c.poly([(fx - uy * 0.5, fy + ux * 0.5), (fx + uy * 0.5, fy - ux * 0.5), (sx + uy * 1.0 + ux * 0.6, sy - ux * 1.0 + uy * 0.6),
                    (sx - uy * 1.0 + ux * 0.6, sy + ux * 1.0 + uy * 0.6)], fill=(60, 120, 255, 70), outline=(40, 90, 220, 255), width=1)
            c.poly(body, fill=(60, 62, 72, 255), outline=INK, width=2)
            tip = (f["x"] + ux * 0.8, f["y"] + uy * 0.8)
            c.poly([tip, (f["x"] - ux * 0.2 - uy * 0.35, f["y"] - uy * 0.2 + ux * 0.35), (f["x"] - ux * 0.2 + uy * 0.35, f["y"] - uy * 0.2 - ux * 0.35)], fill=(255, 255, 255, 255))
        else:
            c.poly(body, fill=PAPER, outline=INK, width=2)
            c.text(f["x"], f["y"], "P", 10, INK, "Bold")
        for t in (-0.32, 0.32):
            c.poly(_oriented_pts(f["x"] - uy * t, f["y"] + ux * t, G.FORK_TINE_L, 0.1, f["heading"], offset=G.FORK_BODY_L / 2 + G.FORK_TINE_L / 2), fill=INK)
    for w in scene["workers"]:
        if w["vest"]:
            c.circle(w["x"], w["y"], 0.34, fill=(255, 128, 0, 255))
            c.circle(w["x"], w["y"], 0.24, fill=PAPER, outline=INK, width=2)
        else:
            c.circle(w["x"], w["y"], 0.28, fill=PAPER, outline=INK, width=2)
        if w["hat"]:
            c.circle(w["x"], w["y"], 0.12, fill=INK)
    tags = _tags(c, scene, style="plan") if with_tags else []
    _plan_legend(c, scene)
    return c.finish(), {"frame": fr, "tags": tags}


def _plan_legend(c: Canvas, scene: dict):
    fr = c.fr
    top = fr["height"] - 124 + 8
    d = c.d
    d.rectangle([0, top * SS, fr["width"] * SS, fr["height"] * SS], fill=(240, 238, 228, 255))
    d.line([(MARGIN * SS, top * SS), ((fr["width"] - MARGIN) * SS, top * SS)], fill=INK, width=2 * SS)

    def sw(px, py, kind):
        X, Y = px * SS, py * SS
        r = 9 * SS
        if kind == "worker_hat_vest":
            d.ellipse([X - r * 1.35, Y - r * 1.35, X + r * 1.35, Y + r * 1.35], fill=(255, 128, 0, 255))
            d.ellipse([X - r, Y - r, X + r, Y + r], fill=PAPER, outline=INK, width=2 * SS)
            d.ellipse([X - r * 0.45, Y - r * 0.45, X + r * 0.45, Y + r * 0.45], fill=INK)
        elif kind == "worker_plain":
            d.ellipse([X - r, Y - r, X + r, Y + r], fill=PAPER, outline=INK, width=2 * SS)
        elif kind == "fork_moving":
            d.rectangle([X - 14 * SS, Y - 7 * SS, X + 10 * SS, Y + 7 * SS], fill=(60, 62, 72, 255))
            d.polygon([(X + 10 * SS, Y - 7 * SS), (X + 26 * SS, Y - 11 * SS), (X + 26 * SS, Y + 11 * SS), (X + 10 * SS, Y + 7 * SS)], fill=(60, 120, 255, 90), outline=(40, 90, 220, 255))
        elif kind == "fork_parked":
            d.rectangle([X - 14 * SS, Y - 7 * SS, X + 10 * SS, Y + 7 * SS], fill=PAPER, outline=INK, width=2 * SS)
        elif kind == "pallet":
            d.rectangle([X - 9 * SS, Y - 9 * SS, X + 9 * SS, Y + 9 * SS], fill=(222, 196, 150, 255), outline=INK, width=2 * SS)
            d.line([(X - 9 * SS, Y - 9 * SS), (X + 9 * SS, Y + 9 * SS)], fill=INK, width=SS)
            d.line([(X + 9 * SS, Y - 9 * SS), (X - 9 * SS, Y + 9 * SS)], fill=INK, width=SS)
        elif kind == "spill":
            d.ellipse([X - 11 * SS, Y - 7 * SS, X + 11 * SS, Y + 7 * SS], fill=(150, 196, 226, 255), outline=(30, 80, 130, 255), width=2 * SS)
        elif kind == "cone":
            d.polygon([(X, Y - 9 * SS), (X + 8 * SS, Y + 6 * SS), (X - 8 * SS, Y + 6 * SS)], fill=(255, 112, 0, 255), outline=INK)
        elif kind == "ext":
            d.ellipse([X - r, Y - r, X + r, Y + r], fill=(210, 30, 30, 255))
        elif kind == "exit":
            d.rounded_rectangle([X - 16 * SS, Y - 7 * SS, X + 16 * SS, Y + 7 * SS], radius=2 * SS, fill=(20, 130, 70, 255))
        elif kind == "walk":
            d.rectangle([X - 16 * SS, Y - 7 * SS, X + 16 * SS, Y + 7 * SS], fill=(214, 238, 214, 255), outline=(40, 120, 60, 255), width=2 * SS)
        elif kind == "lane":
            d.rectangle([X - 16 * SS, Y - 7 * SS, X + 16 * SS, Y + 7 * SS], fill=(255, 240, 170, 255))
        elif kind == "rack":
            d.rectangle([X - 16 * SS, Y - 7 * SS, X + 16 * SS, Y + 7 * SS], fill=(236, 233, 222, 255), outline=INK, width=2 * SS)

    items = [
        ("worker_hat_vest", "Worker: dot = hard hat, orange ring = vest"),
        ("worker_plain", "Worker without hard hat or vest"),
        ("fork_moving", "Moving forklift and warning light"),
        ("fork_parked", "Parked forklift"),
        ("pallet", "Pallet or stored goods"),
        ("spill", "Liquid spill"),
        ("cone", "Warning cone"),
        ("ext", "Fire extinguisher"),
        ("exit", "Emergency exit"),
        ("walk", "Pedestrian walkway"),
        ("lane", "Vehicle lane"),
        ("rack", "Rack, machine or staging"),
    ]
    col_w = 300
    x0 = MARGIN + 290
    for i, (k, label) in enumerate(items):
        col, row = divmod(i, 4)
        px = x0 + col * col_w
        py = top + 24 + row * 24
        sw(px, py, k)
        d.text(((px + 34) * SS, py * SS), label, font=font(12 * SS, "Medium"), fill=INK, anchor="lm")
    d.text((MARGIN * SS, (top + 22) * SS), "SAFETY PLAN", font=font(16 * SS, "Bold"), fill=INK, anchor="lm")
    d.text((MARGIN * SS, (top + 44) * SS), f"{scene['env'].upper()}  ·  SHEET A-{(scene['seed'] % 90) + 10}", font=font(11 * SS, "Medium", mono=True), fill=INK, anchor="lm")
    # scale bar in the title block
    ppm = fr["ppm"]
    sx, sy = MARGIN, top + 74
    for i in range(5):
        d.rectangle([(sx + i * ppm) * SS, sy * SS, (sx + (i + 1) * ppm) * SS, (sy + 8) * SS], fill=INK if i % 2 == 0 else PAPER, outline=INK, width=SS)
        d.text(((sx + i * ppm) * SS, (sy + 20) * SS), str(i), font=font(10 * SS, "Medium"), fill=INK, anchor="mm")
    d.text(((sx + 5 * ppm) * SS, (sy + 20) * SS), "5 m", font=font(10 * SS, "Medium"), fill=INK, anchor="mm")


# --------------------------------------------------------------------------------------
# Shared overlays
# --------------------------------------------------------------------------------------
def _scale_bar(c: Canvas, scene: dict, dark: bool):
    """Scale bar in the top strip, outside the floor, so it never hides anything."""
    ppm = c.fr["ppm"]
    x0 = c.fr["width"] / 2 - (5 * ppm) / 2
    y0 = 10
    d = c.d
    for i in range(5):
        d.rectangle([(x0 + i * ppm) * SS, y0 * SS, (x0 + (i + 1) * ppm) * SS, (y0 + 6) * SS],
                    fill=(236, 236, 230) if i % 2 == 0 else (40, 42, 45), outline=(236, 236, 230), width=SS)
    for i in range(6):
        d.text(((x0 + i * ppm) * SS, (y0 + 15) * SS), f"{i}", font=font(9 * SS, "SemiBold"), fill=(236, 236, 230), anchor="mm")
    d.text(((x0 + 5 * ppm + 22) * SS, (y0 + 4) * SS), "metres", font=font(9 * SS, "SemiBold"), fill=(236, 236, 230), anchor="mm")


def tag_targets(scene: dict) -> list[tuple[str, float, float]]:
    out = [(w["id"], w["x"], w["y"]) for w in scene["workers"]]
    out += [(f["id"], f["x"], f["y"]) for f in scene["forklifts"]]
    out += [(p["id"], p["x"] + p["w"] / 2, p["y"] + p["h"] / 2) for p in scene["pallets"]]
    out += [(s["id"], s["x"], s["y"]) for s in scene["spills"]]
    out += [(x["id"], x["x"], x["y"]) for x in scene["extinguishers"]]
    for e in scene["exits"]:
        px, py = G.exit_inside_point(e, 0.55)
        out.append((e["id"], px, py))
    return out


def _tags(c: Canvas, scene: dict, style: str, anchors: dict | None = None) -> list[dict]:
    """Place ID labels with simple collision avoidance. Returns label boxes in final pixels."""
    fr = c.fr
    anchors = anchors or {}
    placed: list[tuple[float, float, float, float]] = []
    centers = [anchors.get(tid) or to_px(fr, x, y) for tid, x, y in tag_targets(scene)]
    bottom = fr["height"] if fr.get("H") else fr["oy"] + fr["floor_h"] * fr["ppm"] + MARGIN
    out = []
    f = font(11 * SS, "Bold")
    offsets = [(16, -20), (16, 8), (-44, -20), (-44, 8), (-14, -32), (-14, 20), (24, -6), (-52, -6), (30, -30), (-60, 18)]
    floor_px = (fr["ox"], fr["oy"], fr["ox"] + fr["floor_w"] * fr["ppm"], fr["oy"] + fr["floor_h"] * fr["ppm"])
    for tid, x, y in tag_targets(scene):
        cx, cy = anchors.get(tid) or to_px(fr, x, y)
        tw = f.getlength(tid) / SS + 10
        th = 16
        choice = None
        for ox, oy in offsets:
            bx, by = cx + ox, cy + oy
            box_ = (bx, by, bx + tw, by + th)
            if box_[0] < 2 or box_[1] < 2 or box_[2] > fr["width"] - 2 or box_[3] > bottom - 2:
                continue
            if any(not (box_[2] < p[0] or box_[0] > p[2] or box_[3] < p[1] or box_[1] > p[3]) for p in placed):
                continue
            if any(box_[0] - 3 <= px <= box_[2] + 3 and box_[1] - 3 <= py <= box_[3] + 3 for px, py in centers):
                continue
            choice = box_
            break
        if choice is None:
            ox, oy = offsets[0]
            choice = (cx + ox, cy + oy, cx + ox + tw, cy + oy + th)
        placed.append(choice)
        if style == "camera":
            c.d.rounded_rectangle([v * SS for v in choice], radius=4 * SS, fill=(14, 16, 22, 215))
            c.d.text(((choice[0] + choice[2]) / 2 * SS, (choice[1] + choice[3]) / 2 * SS), tid, font=f, fill=(255, 255, 255, 255), anchor="mm")
            tx_, ty_ = (choice[0] + choice[2]) / 2, (choice[1] if cy < choice[1] else choice[3])
            ln = math.hypot(tx_ - cx, ty_ - cy) or 1.0
            start = (cx + (tx_ - cx) / ln * 14, cy + (ty_ - cy) / ln * 14)
            if ln > 16:
                c.d.line([(start[0] * SS, start[1] * SS), (tx_ * SS, ty_ * SS)], fill=(14, 16, 22, 150), width=SS)
        else:
            c.d.rounded_rectangle([v * SS for v in choice], radius=4 * SS, fill=(255, 255, 255, 240), outline=INK, width=SS)
            c.d.text(((choice[0] + choice[2]) / 2 * SS, (choice[1] + choice[3]) / 2 * SS), tid, font=f, fill=INK, anchor="mm")
        inside = (0 <= choice[0] and choice[2] <= fr["width"]) if fr.get("H") else (floor_px[0] - MARGIN <= choice[0] and choice[2] <= floor_px[2] + MARGIN)
        out.append({"id": tid, "box": [round(v, 1) for v in choice], "anchor": [round(cx, 1), round(cy, 1)], "inside": inside})
    return out


# --------------------------------------------------------------------------------------
# Angled wall camera
# --------------------------------------------------------------------------------------
SKIN = (206, 160, 128)
TROUSERS = (48, 54, 66)


def figure(fr: dict, w: dict) -> dict:
    """Where an upright person is drawn in the angled view: feet on their floor position, height from perspective."""
    fx, fy = to_px(fr, w["x"], w["y"])
    hp = 1.72 * local_scale(fr, w["x"], w["y"]) * 0.8
    r = 0.075 * hp
    return {"fx": fx, "fy": fy, "h": hp, "r": r, "head": (fx, fy - 0.885 * hp), "torso": (fx, fy - 0.62 * hp), "middle": (fx, fy - 0.5 * hp)}


def _draw_person(d: ImageDraw.ImageDraw, g: dict, w: dict):
    S = SS
    fx, fy, hp, r = g["fx"] * S, g["fy"] * S, g["h"] * S, g["r"] * S
    shirt = _hex(w["shirt"])
    body = _hex(w["vest_color"]) if w["vest"] else shirt
    d.ellipse([fx - 0.2 * hp, fy - 0.05 * hp, fx + 0.2 * hp, fy + 0.05 * hp], fill=(0, 0, 0, 70))
    for side in (-1, 1):  # legs and shoes
        x0, x1 = sorted((fx + side * 0.02 * hp, fx + side * 0.1 * hp))
        d.rectangle([x0, fy - 0.46 * hp, x1, fy - 0.02 * hp], fill=TROUSERS + (255,))
        d.rounded_rectangle([x0 - 0.01 * hp, fy - 0.04 * hp, x1 + 0.02 * hp, fy], radius=0.01 * hp, fill=(28, 28, 30, 255))
    top, bot = fy - 0.80 * hp, fy - 0.44 * hp
    for side in (-1, 1):  # sleeves and hands
        x0, x1 = sorted((fx + side * 0.125 * hp, fx + side * 0.175 * hp))
        d.rounded_rectangle([x0, top + 0.02 * hp, x1, bot - 0.02 * hp], radius=0.02 * hp, fill=shirt)
        d.ellipse([x0, bot - 0.05 * hp, x1, bot], fill=SKIN + (255,))
    d.rounded_rectangle([fx - 0.13 * hp, top, fx + 0.13 * hp, bot], radius=0.035 * hp, fill=body, outline=(30, 30, 30, 120), width=max(1, S))
    if w["vest"]:
        for k in (0.3, 0.72):
            yy = top + (bot - top) * k
            d.rectangle([fx - 0.13 * hp, yy - 0.012 * hp, fx + 0.13 * hp, yy + 0.012 * hp], fill=(226, 230, 234, 255))
    cx, cy = g["head"][0] * S, g["head"][1] * S
    d.rectangle([cx - 0.35 * r, cy + 0.6 * r, cx + 0.35 * r, top + 0.01 * hp], fill=SKIN + (255,))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=SKIN + (255,))
    if w["hat"]:
        hat = _hex(w["hat_color"])
        d.pieslice([cx - 1.18 * r, cy - 1.3 * r, cx + 1.18 * r, cy + 0.2 * r], 180, 360, fill=hat)
        d.rounded_rectangle([cx - 1.4 * r, cy - 0.58 * r, cx + 1.4 * r, cy - 0.4 * r], radius=0.08 * r, fill=_shade(hat, 0.8))
    else:
        d.pieslice([cx - 1.04 * r, cy - 1.08 * r, cx + 1.04 * r, cy + 0.9 * r], 180, 360, fill=_hex(w["hair"]))


def render_angled(scene: dict, with_tags: bool = True) -> tuple[Image.Image, dict]:
    fr = frame(scene, "angled")
    src, _ = render_camera_base(scene, floor_only=True)
    H = np.array(fr["H"], dtype=float).reshape(3, 3)
    A = np.array([[PPM * SS, 0, MARGIN * SS], [0, PPM * SS, MARGIN * SS], [0, 0, 1]], dtype=float)
    M = A @ np.linalg.inv(np.diag([SS, SS, 1.0]) @ H)
    M /= M[2, 2]
    size = (fr["width"] * SS, fr["height"] * SS)
    img = src.transform(size, Image.PERSPECTIVE, tuple(M.flatten()[:8]), resample=Image.BICUBIC, fillcolor=(34, 36, 39))
    d = ImageDraw.Draw(img, "RGBA")
    # back wall rising from the far edge of the floor
    W = scene["w"]
    (ax, ay), (bx, by) = to_px(fr, -0.3, -0.3), to_px(fr, W + 0.3, -0.3)
    rise = 2.6 * local_scale(fr, W / 2, 0) * 0.8
    d.polygon([(ax * SS, ay * SS), (bx * SS, by * SS), (bx * SS, (by - rise) * SS), (ax * SS, (ay - rise) * SS)], fill=(74, 78, 84, 255))
    d.line([(ax * SS, (ay - rise * 0.55) * SS), (bx * SS, (by - rise * 0.55) * SS)], fill=(64, 68, 74, 255), width=2 * SS)
    for dk in scene.get("docks", []):  # dock doors sit in the far wall
        (p0, q0), (p1, q1) = to_px(fr, dk["x"], -0.3), to_px(fr, dk["x"] + dk["w"], -0.3)
        d.rectangle([p0 * SS, (q0 - rise * 0.8) * SS, p1 * SS, q1 * SS], fill=(110, 116, 122, 255))
        for i in range(1, 7):
            yy = q0 - rise * 0.8 * i / 7
            d.line([(p0 * SS, yy * SS), (p1 * SS, yy * SS)], fill=(84, 88, 94, 255), width=SS)
    anchors = {}
    for w in sorted(scene["workers"], key=lambda w: to_px(fr, w["x"], w["y"])[1]):  # far people first, near people in front
        g = figure(fr, w)
        _draw_person(d, g, w)
        anchors[w["id"]] = g["middle"]
    c = Canvas.__new__(Canvas)
    c.fr, c.img, c.d = fr, img, d
    tags = _tags(c, scene, style="camera", anchors=anchors) if with_tags else []
    cam = f"CAM {(scene['seed'] % 17) + 1:02d}"
    c.text_px(MARGIN + 6, 9, f"{cam}  ·  {scene['env'].upper()}  ·  WALL", 12, (230, 232, 226, 255), "SemiBold", mono=True)
    ts = f"2026-11-{(scene['seed'] % 27) + 1:02d}  {(scene['seed'] % 12) + 7:02d}:{(scene['seed'] * 7) % 60:02d}:{(scene['seed'] * 13) % 60:02d}"
    c.text_px(fr["width"] - MARGIN - 6, 9, ts, 12, (230, 232, 226, 255), "Medium", anchor="ra", mono=True)
    return img.resize((fr["width"], fr["height"]), Image.LANCZOS), {"frame": fr, "tags": tags}


# --------------------------------------------------------------------------------------
# Conditions
# --------------------------------------------------------------------------------------
def _smooth_field(rng, h: int, w: int, cells: tuple[int, int] = (5, 7)) -> np.ndarray:
    """Low-frequency random field in 0..1, the same for the same seed."""
    small = Image.fromarray((rng.random(cells) * 255).astype(np.uint8))
    return np.asarray(small.resize((w, h), Image.BICUBIC), dtype=np.float32) / 255


def apply_condition(img: Image.Image, condition: str, seed: int, far_top: bool = False) -> Image.Image:
    rng = np.random.default_rng(seed)
    arr = np.asarray(img, dtype=np.float32)
    h, w, _ = arr.shape
    yy, xx = np.mgrid[0:h, 0:w]
    vign = 1 - 0.28 * (((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / 2
    arr *= vign[..., None]
    if condition == "low_light":
        arr = 255 * (arr / 255) ** 1.7 * 0.62
        arr[..., 2] *= 1.12
        arr[..., 0] *= 0.9
        arr += rng.normal(0, 7, arr.shape)
    elif condition == "glare":
        for _ in range(2):
            gx, gy = rng.uniform(0.2, 0.8) * w, rng.uniform(0.2, 0.8) * h
            r = rng.uniform(0.16, 0.24) * w
            g = np.exp(-(((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * r * r)))
            arr = arr * (1 - 0.35 * g[..., None]) + 255 * 0.72 * g[..., None]
        arr = arr * 0.92 + 18
    elif condition == "noise":
        arr += rng.normal(0, 16, arr.shape)
        mask = rng.random((h, w)) < 0.004
        arr[mask] = rng.choice([0, 255], size=(mask.sum(), 1))
    elif condition == "haze":
        # dust, steam or fog between camera and floor: contrast fades toward a pale veil, more with distance
        t = 0.58 + 0.14 * _smooth_field(rng, h, w)
        if far_top:
            t = t - 0.22 * (1 - yy / h)
        t = np.clip(t, 0.3, 1.0)[..., None]
        veil = np.array([204, 206, 202], dtype=np.float32)
        arr = arr * t + veil * (1 - t)
    elif condition == "dirty_lens":
        # smudges soften and brighten patches of the picture; specks of dust sit on the glass
        soft = np.asarray(img.filter(ImageFilter.GaussianBlur(7)), dtype=np.float32) * vign[..., None]
        m = np.zeros((h, w), dtype=np.float32)
        for _ in range(int(rng.integers(3, 6))):
            gx, gy = rng.uniform(0.1, 0.9) * w, rng.uniform(0.1, 0.9) * h
            sx, sy = rng.uniform(0.06, 0.14) * w, rng.uniform(0.05, 0.12) * h
            m = np.maximum(m, rng.uniform(0.45, 0.7) * np.exp(-(((xx - gx) / sx) ** 2 + ((yy - gy) / sy) ** 2) / 2))
        arr = arr * (1 - m[..., None]) + (soft * 0.82 + 40) * m[..., None]
        for _ in range(60):
            gx, gy, r = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(1.5, 4.5)
            x0, x1, y0, y1 = int(max(0, gx - 3 * r)), int(min(w, gx + 3 * r + 1)), int(max(0, gy - 3 * r)), int(min(h, gy + 3 * r + 1))
            blob = np.exp(-(((xx[y0:y1, x0:x1] - gx) ** 2 + (yy[y0:y1, x0:x1] - gy) ** 2) / (2 * r * r)))
            arr[y0:y1, x0:x1] *= (1 - 0.35 * blob)[..., None]
    elif condition == "blur":
        acc = np.zeros_like(arr)
        k = 9
        for i in range(k):
            acc += np.roll(arr, i - k // 2, axis=1)
        arr = acc / k
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    if condition == "noise":
        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=38)
        out = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    elif condition == "low_light":
        out = out.filter(ImageFilter.GaussianBlur(0.6))
    elif condition == "compression":
        # a busy network video stream: reduced resolution, heavy compression, blocks and smeared colour
        small = out.resize((int(w * 0.65), int(h * 0.65)), Image.BILINEAR)
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=int(rng.integers(12, 18)), subsampling=2)
        out = Image.open(io.BytesIO(buf.getvalue())).convert("RGB").resize((w, h), Image.BILINEAR)
    return out


def render(scene: dict, view: str, condition: str = "clear", probe_image: bool = False) -> tuple[bytes, str, dict, Image.Image | None]:
    """Return (image bytes, mime type, frame info, unlabelled clean image for fidelity probes if asked)."""
    if view == "plan":
        img, info = render_plan(scene)
        if condition != "clear":
            img = apply_condition(img, condition, scene["seed"] + 11)
        clean = render_plan(scene, with_tags=False)[0] if probe_image else None
    elif view == "angled":
        base, info = render_angled(scene)
        img = apply_condition(base, condition, scene["seed"] + 11, far_top=True)
        clean = render_angled(scene, with_tags=False)[0] if probe_image else None
    else:
        base, info = render_camera_base(scene)
        img = apply_condition(base, condition, scene["seed"] + 11)
        clean = render_camera_base(scene, with_tags=False)[0] if probe_image else None
    buf = io.BytesIO()
    if view == "plan" and condition == "clear":
        img.save(buf, "PNG", optimize=True)
        mime = "image/png"
    else:
        img.save(buf, "JPEG", quality=90, optimize=True)
        mime = "image/jpeg"
    return buf.getvalue(), mime, info, clean


# --------------------------------------------------------------------------------------
# Fidelity probes: confirm the pixels agree with the scene graph
# --------------------------------------------------------------------------------------
def _px(img: Image.Image, fr: dict, x: float, y: float) -> tuple:
    X, Y = to_px(fr, x, y)
    X, Y = int(round(X)), int(round(Y))
    X = min(max(X, 0), img.width - 1)
    Y = min(max(Y, 0), img.height - 1)
    return img.getpixel((X, Y))[:3]


def _cdist(a, b) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def probe(scene: dict, view: str, clean: Image.Image) -> list[dict]:
    fr = frame(scene, view)
    out = []
    for w in scene["workers"]:
        a = math.radians(w["heading"])
        ux, uy = math.cos(a), math.sin(a)
        if view == "angled":
            g = figure(fr, w)
            px = lambda p: clean.getpixel((min(max(int(round(p[0])), 0), clean.width - 1), min(max(int(round(p[1])), 0), clean.height - 1)))[:3]
            got = px((g["head"][0], g["head"][1] - 0.85 * g["r"]))
            want, other = (w["hat_color"], w["hair"]) if w["hat"] else (w["hair"], w["hat_color"])
            ok = _cdist(got, _hex(want)[:3]) < min(70, _cdist(got, _hex(other)[:3]))  # also fails if someone nearer hides the head
            out.append({"entity": w["id"], "check": "hard hat", "ok": bool(ok)})
            got = px(g["torso"])
            want, other = (w["vest_color"], w["shirt"]) if w["vest"] else (w["shirt"], w["vest_color"])
            ok = _cdist(got, _hex(want)[:3]) < min(70, _cdist(got, _hex(other)[:3]))
            out.append({"entity": w["id"], "check": "vest", "ok": bool(ok)})
        elif view == "camera":
            got = _px(clean, fr, w["x"] - uy * 0.08, w["y"] + ux * 0.08)
            hat = _hex(w["hat_color"])[:3]
            hair = _hex(w["hair"])[:3]
            ok = (_cdist(got, hat) < _cdist(got, hair)) == w["hat"]
            out.append({"entity": w["id"], "check": "hard hat", "ok": bool(ok)})
            vx, vy = w["x"] - uy * 0.43 + ux * 0.04, w["y"] + ux * 0.43 + uy * 0.04
            got = _px(clean, fr, vx, vy)
            vest = _hex(w["vest_color"])[:3]
            shirt = _hex(w["shirt"])[:3]
            ok = (_cdist(got, vest) < _cdist(got, shirt)) == w["vest"]
            out.append({"entity": w["id"], "check": "vest", "ok": bool(ok)})
        else:
            got = _px(clean, fr, w["x"], w["y"])
            ok = (_cdist(got, INK[:3]) < _cdist(got, PAPER[:3])) == w["hat"]
            out.append({"entity": w["id"], "check": "hard hat", "ok": bool(ok)})
            got = _px(clean, fr, w["x"] + 0.29, w["y"])
            ok = (_cdist(got, (255, 128, 0)) < 90) == w["vest"]
            out.append({"entity": w["id"], "check": "vest", "ok": bool(ok)})
    for f in scene["forklifts"]:
        a = math.radians(f["heading"])
        blue = False
        for k in (-0.45, 0.0, 0.45):
            sx, sy = G.forklift_front(f, 1.6)
            got = _px(clean, fr, sx - math.sin(a) * k, sy + math.cos(a) * k)
            blue = blue or (got[2] > got[0] + 25 and got[2] > got[1])
        out.append({"entity": f["id"], "check": "warning light", "ok": bool(blue == f["moving"]) if view != "plan" else True})
    for p in scene["pallets"]:
        got = _px(clean, fr, p["x"] + p["w"] * 0.7, p["y"] + p["h"] * 0.4)
        tan = got[0] > got[2] + 30 and got[0] > 120
        out.append({"entity": p["id"], "check": "pallet", "ok": bool(tan)})
    for s in scene["spills"]:
        got = _px(clean, fr, s["x"] + s["r"] * 0.3, s["y"] + s["r"] * 0.3)
        if view != "plan":
            ok = sum(got) / 3 < 125
        else:
            ok = got[2] > got[0] + 30
        out.append({"entity": s["id"], "check": "spill", "ok": bool(ok)})
    return out
