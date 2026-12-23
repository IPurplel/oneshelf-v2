"""Display-size copies of large covers (ARCHITECTURE 8.4a, PERF-MEDIA-006). Never on a request thread.

Some sites serve a cover at print size (3asq: 6400 x 9188, 5.9 MB) for a picture shown a few hundred pixels wide;
a phone then downloads and decodes all of it for every tile. One decode runs at a time: a picture at the pixel cap
needs about 300 MB while it is open (a JPEG far less, ``draft`` decodes it at a fraction of its size).
"""

from __future__ import annotations

import math
import threading
from io import BytesIO

from PIL import Image, ImageOps

from oneshelf.settings import defaults

_ONE_AT_A_TIME = threading.Lock()
_SWAPS_SIDES = frozenset({5, 6, 7, 8})  # EXIF orientations stored on their side
_ORIENTATION = 0x0112


def shrink_cover(data: bytes) -> bytes:
    """A JPEG that fills ``COVER_DISPLAY_PX``, or ``data`` itself when it is light enough, already that small, or
    cannot be decoded. The caller has passed ``data`` through ``check_image`` (pixel and byte caps)."""
    if len(data) <= defaults.COVER_SHRINK_OVER_BYTES:
        return data
    try:
        with _ONE_AT_A_TIME:
            small = _reencode(data)
    except Exception:  # noqa: BLE001  (Pillow raises many types; the original still shows)
        return data
    return small if small is not None and len(small) < len(data) else data


def _reencode(data: bytes) -> bytes | None:
    with Image.open(BytesIO(data)) as img:
        width, height = img.size
        box_w, box_h = defaults.COVER_DISPLAY_PX
        if img.getexif().get(_ORIENTATION) in _SWAPS_SIDES:
            box_w, box_h = box_h, box_w
        scale = max(box_w / width, box_h / height)  # the page crops a cover to its box, so fill it
        if scale >= 1:
            if img.format in ("JPEG", "WEBP"):  # small already: encoding it again only loses quality
                return None
            scale = 1.0
        size = (math.ceil(width * scale - 1e-6), math.ceil(height * scale - 1e-6))
        img.draft("RGB", size)
        icc = img.info.get("icc_profile") if img.mode == "RGB" else None
        if img.has_transparency_data:
            rgba = img.convert("RGBA")
            flat = Image.new("RGB", rgba.size, "white")
            flat.paste(rgba, mask=rgba.getchannel("A"))
        else:
            flat = img.convert("RGB")
        flat = flat.resize(size, Image.Resampling.LANCZOS)
        flat.getexif()[_ORIENTATION] = img.getexif().get(_ORIENTATION, 1)
        flat = ImageOps.exif_transpose(flat)
    out = BytesIO()
    flat.save(out, "JPEG", quality=defaults.COVER_JPEG_QUALITY, optimize=True, exif=b"", icc_profile=icc)
    return out.getvalue()
