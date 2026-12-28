"""Large covers become display-size copies (ARCHITECTURE 8.4a); small ones are kept byte for byte."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from io import BytesIO
from typing import Any

import pytest
from PIL import Image

from oneshelf.core import coverthumb
from oneshelf.core.coverthumb import PixelBudget, shrink_cover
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


# ---- how many are open at once ------------------------------------------------------------------------------
class Decodes:
    """Holds every admitted picture open until told to let go."""

    def __init__(self, budget: PixelBudget) -> None:
        self.budget, self.open, self.go = budget, list[str](), dict[str, threading.Event]()

    def start(self, name: str, pixels: int) -> None:
        self.go[name] = threading.Event()

        def run() -> None:
            with self.budget.take(pixels):
                self.open.append(name)
                assert self.go[name].wait(10)
                self.open.remove(name)

        in_line = len(self.open) + self.budget.waiting
        threading.Thread(target=run, daemon=True).start()
        eventually(lambda: len(self.open) + self.budget.waiting > in_line)

    def settle(self, *names: str, waiting: int) -> None:
        """Exactly these are open and so many wait."""
        eventually(lambda: sorted(self.open) == sorted(names) and self.budget.waiting == waiting)

    def end(self, *names: str) -> None:
        for n in names:
            self.go[n].set()
        eventually(lambda: not set(names) & set(self.open))


def eventually(check: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not check():
        assert time.monotonic() < end, "never happened"
        time.sleep(0.002)


def test_ordinary_covers_are_open_together_up_to_the_slots() -> None:
    d = Decodes(PixelBudget(pixels=100, slots=2))
    for n in "abc":
        d.start(n, 10)
    d.settle("a", "b", waiting=1)
    d.end("a")
    d.settle("b", "c", waiting=0)
    d.end("b", "c")


def test_the_open_pictures_stay_within_the_pixel_budget() -> None:
    d = Decodes(PixelBudget(pixels=100, slots=8))
    d.start("a", 60)
    d.start("b", 60)
    d.settle("a", waiting=1)
    d.end("a")
    d.settle("b", waiting=0)
    d.end("b")


def test_a_picture_over_the_budget_is_open_alone_and_is_not_overtaken() -> None:
    d = Decodes(PixelBudget(pixels=100, slots=8))
    d.start("small", 10)
    d.start("huge", 5000)
    d.start("late", 10)  # would fit, but would keep the huge one waiting for ever
    d.settle("small", waiting=2)
    d.end("small")
    d.settle("huge", waiting=1)
    d.end("huge")
    d.settle("late", waiting=0)
    d.end("late")


def test_a_failed_decode_gives_its_share_back() -> None:
    budget = PixelBudget(pixels=100, slots=1)
    for _ in range(3):
        with pytest.raises(ValueError), budget.take(500):
            raise ValueError
    with budget.take(100):
        pass


@pytest.mark.parametrize(("cores", "slots"), [(None, 1), (1, 1), (2, 1), (4, 2), (20, 4)])
def test_half_the_cores_stay_free_for_the_reader(
    monkeypatch: pytest.MonkeyPatch, cores: int | None, slots: int
) -> None:
    monkeypatch.setattr(coverthumb.os, "process_cpu_count", lambda: cores)
    assert coverthumb._slots() == slots


@pytest.mark.parametrize(
    ("fmt", "save", "pixels"),
    [
        ("JPEG", {}, 1200 * 1800),  # decoded at half its size
        ("JPEG", {"progressive": True}, 2400 * 3600),  # all its coefficients are in memory whatever the scale
        ("PNG", {}, 2400 * 3600),
        ("WEBP", {}, 2400 * 3600),
    ],
)
def test_a_cover_costs_the_pixels_it_opens(
    monkeypatch: pytest.MonkeyPatch, fmt: str, save: dict[str, Any], pixels: int
) -> None:
    asked: list[int] = []
    real = coverthumb._OPEN.take
    monkeypatch.setattr(coverthumb._OPEN, "take", lambda n: asked.append(n) or real(n))
    shrink_cover(noisy((2400, 3600), fmt, **save))
    assert asked == [pixels]
