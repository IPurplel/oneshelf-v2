"""Large covers become display-size copies (ARCHITECTURE 8.4a); small ones are kept byte for byte."""

from __future__ import annotations

import os
from io import BytesIO
from typing import Any

import pytest
from PIL import Image

from oneshelf.core.coverthumb import shrink_cover
from oneshelf.settings import defaults

BOX_W, BOX_H = defaults.COVER_DISPLAY_PX


def noisy(size: tuple[int, int], fmt: str, mode: str = "RGB", **save: Any) -> bytes:
    """A picture that does not compress to nothing."""
    small = Image.frombytes("RGB", (64, 96), os.urandom(64 * 96 * 3))
    out = BytesIO()
    small.resize(size, Image.Resampling.BILINEAR).convert(mode).save(out, fmt, **save)
    return out.getvalue()


def opened(data: bytes) -> Image.Image:
    img = Image.open(BytesIO(data))
    img.load()
    return img


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_a_large_cover_becomes_a_small_jpeg(fmt: str) -> None:
    data = noisy((2400, 3600), fmt)
    assert len(data) > defaults.COVER_SHRINK_OVER_BYTES
    small = shrink_cover(data)
    img = opened(small)
    assert (img.format, img.size) == ("JPEG", (BOX_W, BOX_H))
    assert len(small) < len(data) / 3


def test_a_small_cover_is_kept_as_it_is() -> None:
    data = noisy((300, 450), "JPEG")
    assert len(data) <= defaults.COVER_SHRINK_OVER_BYTES
    assert shrink_cover(data) is data


def test_a_second_pass_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """No generation loss when the small copy itself is still over the byte threshold."""
    monkeypatch.setattr(defaults, "COVER_SHRINK_OVER_BYTES", 1000)
    once = shrink_cover(noisy((2400, 3600), "JPEG"))
    assert len(once) > 1000 and shrink_cover(once) is once


def test_a_long_strip_still_fills_the_cover_box() -> None:
    img = opened(shrink_cover(noisy((1600, 8000), "JPEG", quality=95)))
    assert img.size == (BOX_W, BOX_W * 5)


def test_a_photo_stored_sideways_stays_upright() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees clockwise to view
    img = opened(shrink_cover(noisy((3600, 2400), "JPEG", exif=exif)))
    assert img.size == (BOX_W, BOX_H) and img.getexif().get(0x0112, 1) == 1


def test_transparency_turns_white_not_black(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "COVER_SHRINK_OVER_BYTES", 100)
    out = BytesIO()
    Image.new("RGBA", (2400, 3600), (0, 0, 0, 0)).save(out, "PNG")
    assert opened(shrink_cover(out.getvalue())).getpixel((5, 5)) == (255, 255, 255)


def test_an_undecodable_picture_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    data = noisy((2400, 3600), "PNG")
    broken = data[:2000] + b"\0" * (len(data) - 2000)
    assert shrink_cover(broken) is broken
