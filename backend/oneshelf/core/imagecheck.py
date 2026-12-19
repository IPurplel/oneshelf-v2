"""Hot-path image validation (CONTRACT FILE). Header-only: never Image.load()/verify() here (PERF-MEDIA-007)."""

from __future__ import annotations

import struct
import warnings
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError

Image.MAX_IMAGE_PIXELS = defaults.IMAGE_MAX_PIXELS
# warnings.catch_warnings() is not thread-safe (checks run in the threadpool): silence once, globally. The
# explicit width/height/pixel cap below is what enforces the limit.
warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)

_FORMAT_FOR = {"JPEG": "image/jpeg", "PNG": "image/png", "GIF": "image/gif", "WEBP": "image/webp"}


@dataclass(frozen=True)
class ImageInfo:
    media_type: str
    width: int
    height: int


def _magic(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "GIF"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _trailer_ok(fmt: str, data: bytes) -> bool:
    if fmt == "JPEG":
        return data.rstrip(b"\x00")[-2:] == b"\xff\xd9" and len(data) - len(data.rstrip(b"\x00")) <= 32
    if fmt == "PNG":
        return data[-12:] == b"\x00\x00\x00\x00IEND\xaeB`\x82"
    if fmt == "GIF":
        return data[-1:] == b";"
    if fmt == "WEBP":
        return len(data) >= 12 and struct.unpack("<I", data[4:8])[0] + 8 == len(data)
    return False


def check_image(data: bytes, *, max_bytes: int) -> ImageInfo:
    if len(data) > max_bytes:
        raise SourceError("too_large", "image over the byte cap")
    fmt = _magic(data)
    if fmt is None:
        raise SourceError("parse_error", "not a JPEG, PNG, GIF or WebP image")
    try:
        img = Image.open(BytesIO(data))
        width, height = img.size
        actual = img.format
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as e:  # warning only if a filter raises it
        raise SourceError("too_large", "image dimensions over the pixel cap") from e
    except Exception as e:  # noqa: BLE001  (Pillow raises many types on malformed headers)
        raise SourceError("parse_error", "unreadable image header") from e
    if actual != fmt:
        raise SourceError("parse_error", "image format does not match its signature")
    if width < 1 or height < 1:
        raise SourceError("parse_error", "empty image")
    if (
        width > defaults.IMAGE_MAX_SIDE
        or height > defaults.IMAGE_MAX_SIDE
        or width * height > defaults.IMAGE_MAX_PIXELS
    ):
        raise SourceError("too_large", "image dimensions over the cap")
    if not _trailer_ok(fmt, data):
        raise SourceError("parse_error", "truncated image")
    return ImageInfo(_FORMAT_FOR[fmt], width, height)


def full_decode_ok(path: Path) -> bool:
    """Full decode; off the hot path only (reader/verify.py, covers sweep)."""
    try:
        with Image.open(path) as img:
            img.load()
        return True
    except Exception:  # noqa: BLE001
        return False
