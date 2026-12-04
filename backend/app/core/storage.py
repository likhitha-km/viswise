"""Content-addressed blob storage on local disk (swap for S3-compatible storage behind the same interface)."""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path

from PIL import Image

from .config import get_settings


def _path(sha: str) -> Path:
    root = get_settings().data_dir / "blobs"
    return root / sha[:2] / sha[2:4] / sha


def put(data: bytes) -> str:
    sha = hashlib.sha256(data).hexdigest()
    p = _path(sha)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp" + str(os.getpid()))
        tmp.write_bytes(data)
        os.replace(tmp, p)
    return sha


def get(sha: str) -> bytes | None:
    p = _path(sha)
    return p.read_bytes() if p.exists() else None


def exists(sha: str) -> bool:
    return _path(sha).exists()


def dimensions(data: bytes) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:
        return (0, 0)


def thumbnail(sha: str, width: int = 480) -> bytes | None:
    cache = _path(sha).with_name(sha + f".t{width}.jpg")
    if cache.exists():
        return cache.read_bytes()
    data = get(sha)
    if data is None:
        return None
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGB")
        h = int(im.height * width / im.width)
        im = im.resize((width, h), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82, optimize=True)
    cache.write_bytes(buf.getvalue())
    return buf.getvalue()
