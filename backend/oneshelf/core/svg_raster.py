"""SVG covers as PNG (P-11): an SVG never reaches the browser; it is rasterised here, in a separate process.

Two gates. ``unsafe_svg_reason`` refuses anything that could make the renderer reach outside the document: a
DOCTYPE or entity, script, foreignObject, CSS ``@import``, a ``url(...)`` that is not a local ``#id``, and any
``href`` other than a local ``#id`` or an embedded PNG/JPEG/WebP (resvg would otherwise read an absolute file
path, checked 2026-12-23). The render then runs in ``python -I -m oneshelf.core.svg_worker`` under resource limits
(memory, CPU, open files, no file writes) with a wall-clock timeout, and only PNG bytes come back.
"""

from __future__ import annotations

import re
import subprocess
import sys

from oneshelf.settings import defaults

_PNG = b"\x89PNG\r\n\x1a\n"
_FORBIDDEN = re.compile(
    rb"<!DOCTYPE|<!ENTITY|<script|<foreignObject|@import|<\?xml-stylesheet", re.IGNORECASE
)
_HREF = re.compile(rb"""\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|(\S))""", re.IGNORECASE)
_URL = re.compile(rb"""url\(\s*(["']?)([^)"']*)\1\s*\)""", re.IGNORECASE)
_DATA_IMAGE = re.compile(rb"^\s*data:image/(?:png|jpeg|webp)[;,]", re.IGNORECASE)
_SVG_ROOT = re.compile(rb"<svg[\s>]")


class SvgError(Exception):
    """The SVG was refused or could not be rendered; the cover is then absent."""


def unsafe_svg_reason(data: bytes) -> str | None:
    """Why this SVG is not rendered, or None when it only refers to itself."""
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "not UTF-8"
    if _SVG_ROOT.search(data) is None:
        return "no <svg> root"
    if (m := _FORBIDDEN.search(data)) is not None:
        return f"forbidden construct {m.group().decode(errors='replace')}"
    for m in _HREF.finditer(data):
        if m.group(3) is not None:
            return "unquoted href"
        value = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
        if not (value.startswith(b"#") or _DATA_IMAGE.match(value)):
            return "external href"
    for m in _URL.finditer(data):
        if not m.group(2).strip().startswith(b"#"):
            return "external url()"
    return None


def rasterize_svg(data: bytes, *, width: int) -> bytes:
    """PNG bytes of ``data`` rendered ``width`` pixels wide (height follows the aspect ratio)."""
    if len(data) > defaults.SVG_MAX_BYTES:
        raise SvgError("SVG exceeds the size cap")
    if (reason := unsafe_svg_reason(data)) is not None:
        raise SvgError(reason)
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv: this interpreter, our module, an int
            [sys.executable, "-I", "-m", "oneshelf.core.svg_worker", str(int(width))],
            input=data,
            capture_output=True,
            timeout=defaults.SVG_RASTER_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise SvgError("SVG render timed out") from e
    except OSError as e:
        raise SvgError("SVG worker could not start") from e
    out = done.stdout
    if done.returncode != 0 or not out.startswith(_PNG) or len(out) > defaults.COVER_MAX_BYTES:
        raise SvgError("SVG render failed")
    return out


def pad_to_shelf_shape(png: bytes) -> bytes:
    """A cover wider than the shelf's 2:3 frame, centred on a 2:3 canvas filled with its own top-left colour, so
    the shelf's cropping cuts nothing. ``png`` is our own render (trusted, size-capped); taller ones pass as they
    are."""
    import io

    from PIL import Image

    with Image.open(io.BytesIO(png)) as img:
        w, h = img.size
        target = w * 3 // 2
        if h >= target:
            return png
        rgb = img.convert("RGB")
        canvas = Image.new("RGB", (w, target), rgb.getpixel((0, 0)))
        canvas.paste(rgb, (0, (target - h) // 2))
        out = io.BytesIO()
        canvas.save(out, format="PNG")
        return out.getvalue()
