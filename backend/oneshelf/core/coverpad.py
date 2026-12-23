"""Covers wider than the shelf's 2:3 frame are centred on a 2:3 canvas so the shelf's cropping cuts nothing.

Used by sources whose covers are banners or square cards (OpenStax, Pepper&Carrot, xkcd). Off the request path:
covers are fetched in the background and cached. The input is checked with ``core.imagecheck`` (bomb limits)
before Pillow decodes it; anything it cannot check passes through unchanged for the normal cover validation.
"""

from __future__ import annotations

import io

from oneshelf.core.imagecheck import check_image
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError

_RATIO = 1.5  # height / width of the shelf frame
_TOLERANCE = 0.9  # covers within 10% of 2:3 are left alone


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
    out = io.BytesIO()
    if info.media_type == "image/png":
        canvas.save(out, format="PNG")
        return out.getvalue(), "image/png"
    canvas.save(out, format="JPEG", quality=defaults.COVER_PAD_JPEG_QUALITY)
    return out.getvalue(), "image/jpeg"
