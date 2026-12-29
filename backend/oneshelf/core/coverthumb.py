"""Display-size copies of large covers (ARCHITECTURE 8.4a, PERF-MEDIA-006). Never on a request thread.

Some sites serve a cover at print size (3asq: 6400 x 9188, 5.9 MB) for a picture shown a few hundred pixels wide;
a phone then downloads and decodes all of it for every tile. A picture at the pixel cap needs about 300 MB while it
is open (a JPEG far less, ``draft`` decodes it at a fraction of its size), so pictures are open together only within
``COVER_SHRINK_PIXELS`` (a larger one alone) and on at most half the cores: the rest is the reader's (P-6).
"""

from __future__ import annotations

import math
import os
import threading
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from PIL.JpegImagePlugin import JpegImageFile

from oneshelf.settings import defaults

_SWAPS_SIDES = frozenset({5, 6, 7, 8})  # EXIF orientations stored on their side
_ORIENTATION = 0x0112
_CPU_MAX = Path("/sys/fs/cgroup/cpu.max")


class PixelBudget:
    """At most ``slots`` pictures of together ``pixels`` pixels; a larger one is let in alone. First come, first
    served: small ones never overtake a large one that waits for room."""

    def __init__(self, *, pixels: int, slots: int) -> None:
        self._pixels, self._slots = pixels, slots
        self._cond = threading.Condition()
        self._queue: deque[object] = deque()
        self._used = self._open = 0

    @property
    def waiting(self) -> int:
        return len(self._queue)

    @contextmanager
    def take(self, pixels: int) -> Iterator[None]:
        pixels = min(pixels, self._pixels)
        me = object()
        with self._cond:
            self._queue.append(me)
            try:
                self._cond.wait_for(
                    lambda: (
                        self._queue[0] is me
                        and self._open < self._slots
                        and self._used + pixels <= self._pixels
                    )
                )
                self._used += pixels
                self._open += 1
            finally:  # a wait that failed must not stay in line: nobody would get past it
                self._queue.remove(me)
                self._cond.notify_all()  # the next one may fit beside this one
        try:
            yield
        finally:
            with self._cond:
                self._used -= pixels
                self._open -= 1
                self._cond.notify_all()


def _slots() -> int:
    cores = os.process_cpu_count() or 1
    try:  # a container's CPU limit (cgroup v2, "<quota> <period>" or "max <period>"), which the count leaves out
        quota, period = _CPU_MAX.read_text().split()
        cores = min(cores, int(quota) // int(period))
    except (OSError, ValueError, ZeroDivisionError):
        pass  # no limit, or none that can be read
    return max(1, min(cores // 2, defaults.COVER_SHRINK_MAX))


_OPEN = PixelBudget(pixels=defaults.COVER_SHRINK_PIXELS, slots=_slots())


def shrink_cover(data: bytes) -> bytes:
    """A JPEG that fills ``COVER_DISPLAY_PX``, or ``data`` itself when it is light enough, already that small, or
    cannot be decoded. The caller has passed ``data`` through ``check_image`` (pixel and byte caps)."""
    if len(data) <= defaults.COVER_SHRINK_OVER_BYTES:
        return data
    try:
        with _OPEN.take(_pixels(data)):
            small = _reencode(data)
    except Exception:  # noqa: BLE001  (Pillow raises many types; the original still shows)
        return data
    return small if small is not None and len(small) < len(data) else data


def _pixels(data: bytes) -> int:
    """How many pixels ``_reencode`` will hold, from the header alone: this runs before there is room for them. Only
    a JPEG may be asked more than its size (Pillow decodes a PNG to answer ``getexif``)."""
    with Image.open(BytesIO(data)) as img:
        stored = math.prod(img.size)
        if not isinstance(img, JpegImageFile) or not _in_one_scan(img, data):
            return stored
        _prepare(img)
        return math.prod(img.size)


def _in_one_scan(img: JpegImageFile, data: bytes) -> bool:
    """Whether libjpeg decodes it row by row. Otherwise (progressive, or a first scan without all the components) it
    keeps the coefficients of every pixel in memory, whatever size it is decoded at. ``img`` was just opened, so it
    has read up to the end of the first scan's header, which is 8 bytes and 2 per component. The *last* marker before
    that point is the real one: bytes made to look like a longer header can only stand before it."""
    end = img.fp.tell() if img.fp is not None else 0
    whole = data.rfind(b"\xff\xda", 0, end) == end - (8 + 2 * img.layers)
    return whole and "progressive" not in img.info


def _prepare(img: Image.Image) -> tuple[int, int] | None:
    """The size to store (``None``: small already), with a JPEG set to decode near it."""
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
    return size


def _reencode(data: bytes) -> bytes | None:
    with Image.open(BytesIO(data)) as img:
        size = _prepare(img)
        if size is None:
            return None
        icc = img.info.get("icc_profile") if img.mode == "RGB" else None
        if img.has_transparency_data:
            rgba = img.convert("RGBA")
            flat = Image.new("RGB", rgba.size, "white")
            flat.paste(rgba, mask=rgba.getchannel("A"))
        else:
            flat = img if img.mode == "RGB" else img.convert("RGB")  # no second full-size copy
        flat = flat.resize(size, Image.Resampling.LANCZOS)
        flat.getexif()[_ORIENTATION] = img.getexif().get(_ORIENTATION, 1)
        flat = ImageOps.exif_transpose(flat)
    out = BytesIO()
    flat.save(out, "JPEG", quality=defaults.COVER_JPEG_QUALITY, optimize=True, exif=b"", icc_profile=icc)
    return out.getvalue()
