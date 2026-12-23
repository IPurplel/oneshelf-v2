from __future__ import annotations

import io

import pytest
from PIL import Image

from oneshelf.core.svg_raster import SvgError, rasterize_svg, unsafe_svg_reason

COVER = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 300">'
    b'<defs><linearGradient id="g"><stop offset="0" stop-color="#205"/></linearGradient></defs>'
    b'<rect width="200" height="300" fill="#2a6"/><rect width="50" height="50" fill="url(#g)"/>'
    b'<use href="#g"/></svg>'
)


def test_a_plain_cover_becomes_a_png_of_the_asked_width():
    png = rasterize_svg(COVER, width=320)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    img = Image.open(io.BytesIO(png))
    assert img.size == (320, 480)
    assert img.convert("RGB").getpixel((160, 400)) == (0x22, 0xAA, 0x66)


@pytest.mark.parametrize(
    "svg",
    [
        b'<svg xmlns="http://www.w3.org/2000/svg"><image href="/etc/passwd"/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><image xlink:href="file:///x.png"/></svg>',
        b"<svg xmlns=\"http://www.w3.org/2000/svg\"><image HREF = 'https://evil.example/a.png'/></svg>",
        b'<svg xmlns="http://www.w3.org/2000/svg"><image href=x.png/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><image href="data:image/svg+xml;base64,AAAA"/></svg>',
        b'<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><style>@import "x.css";</style></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(/x.svg#a)"/></svg>',
        b"\xff\xfe not utf-8",
        b"<html><body>not an svg</body></html>",
    ],
)
def test_svg_that_could_reach_outside_itself_is_refused(svg: bytes):
    assert unsafe_svg_reason(svg) is not None
    with pytest.raises(SvgError):
        rasterize_svg(svg, width=100)


def test_embedded_raster_images_and_local_references_are_allowed():
    ok = b'<svg xmlns="http://www.w3.org/2000/svg"><image href="data:image/png;base64,iVBORw0KGgo="/><use href="#a"/></svg>'
    assert unsafe_svg_reason(ok) is None


def test_an_oversized_svg_is_refused_without_starting_a_worker(monkeypatch: pytest.MonkeyPatch):
    from oneshelf.settings import defaults

    monkeypatch.setattr(defaults, "SVG_MAX_BYTES", 100)
    with pytest.raises(SvgError):
        rasterize_svg(COVER, width=100)


def test_a_render_that_runs_too_long_is_stopped(monkeypatch: pytest.MonkeyPatch):
    from oneshelf.settings import defaults

    monkeypatch.setattr(defaults, "SVG_RASTER_TIMEOUT_S", 0.001)
    with pytest.raises(SvgError):
        rasterize_svg(COVER, width=100)
