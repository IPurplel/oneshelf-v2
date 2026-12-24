"""Covers wider than the shelf's 2:3 frame are centred on a 2:3 canvas so the shelf's cropping cuts nothing.

Used by sources whose covers are banners or square cards (Pepper&Carrot, xkcd); a tall strip is cut to its
top instead (``crop_top_to_shelf_shape``, Revoy). Off the request path:
covers are fetched in the background and cached. The input is checked with ``core.imagecheck`` (bomb limits)
before Pillow decodes it; anything it cannot check passes through unchanged for the normal cover validation.
"""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

from oneshelf.core.imagecheck import check_image
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError

if TYPE_CHECKING:
    from PIL import Image

_RATIO = 1.5  # height / width of the shelf frame
_TOLERANCE = 0.9  # covers within 10% of 2:3 are left alone


def crop_top_to_shelf_shape(data: bytes, media_type: str) -> tuple[bytes, str]:
    """For a tall strip: its top 2:3, so the shelf does not show only the middle. Anything else is padded."""
    try:
        info = check_image(data, max_bytes=defaults.COVER_MAX_BYTES)
    except SourceError:
        return data, media_type
    w, target = info.width, int(info.width * _RATIO)
    if w <= 0 or info.height * _TOLERANCE <= target:
        return pad_to_shelf_shape(data, media_type)
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            top = img.convert("RGB").crop((0, 0, w, target))
    except (OSError, ValueError, Image.DecompressionBombError):
        return data, media_type
    return _encode(top, info.media_type)


def _encode(img: Image.Image, media_type: str) -> tuple[bytes, str]:
    out = io.BytesIO()
    if media_type == "image/png":
        img.save(out, format="PNG")
        return out.getvalue(), "image/png"
    img.save(out, format="JPEG", quality=defaults.COVER_PAD_JPEG_QUALITY)
    return out.getvalue(), "image/jpeg"


def pad_to_shelf_shape(data: bytes, media_type: str) -> tuple[bytes, str]:
    """``(bytes, media_type)`` of the padded cover, or the input unchanged when it already fits or is unreadable."""
    try:
        info = check_image(data, max_bytes=defaults.COVER_MAX_BYTES)
    except SourceError:
        return data, media_type
    w, h = info.width, info.height
    if w <= 0 or h >= w * _RATIO * _TOLERANCE:
        return data, media_type
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            rgb = img.convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        return data, media_type
    target = int(w * _RATIO)
    canvas = Image.new("RGB", (w, target), rgb.getpixel((0, 0)))
    canvas.paste(rgb, (0, (target - h) // 2))
    return _encode(canvas, info.media_type)
