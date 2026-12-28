"""Large covers become display-size copies (ARCHITECTURE 8.4a); small ones are kept byte for byte."""

from __future__ import annotations

import os
import struct
import threading
import time
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageFile

from oneshelf.core import coverthumb
from oneshelf.core.coverthumb import PixelBudget, shrink_cover
from oneshelf.settings import defaults

BOX_W, BOX_H = defaults.COVER_DISPLAY_PX


@pytest.fixture(autouse=True)
def budget(monkeypatch: pytest.MonkeyPatch) -> PixelBudget:
    """One per test: a share that is never given back fails its own test and blocks no other."""
    fresh = PixelBudget(pixels=defaults.COVER_SHRINK_PIXELS, slots=4)
    monkeypatch.setattr(coverthumb, "_OPEN", fresh)
    return fresh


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


def finishes(work: Callable[[], object]) -> None:
    """Runs ``work`` beside the test, so that a budget that never lets go is a failure and not a hang."""
    errors: list[BaseException] = []

    def run() -> None:
        try:
            work()
        except BaseException as e:  # noqa: BLE001  (raised again below)
            errors.append(e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(5)
    assert not t.is_alive(), "still waiting for room"
    if errors:
        raise errors[0]


@pytest.mark.parametrize(("pixels", "slots"), [(100, 9), (1000, 1)])  # out of pixels, out of slots
def test_a_share_is_given_back_also_after_a_failure(pixels: int, slots: int) -> None:
    b = PixelBudget(pixels=pixels, slots=slots)

    def fail() -> None:
        with b.take(100):
            raise ValueError

    for _ in range(3):
        with pytest.raises(ValueError):
            finishes(fail)
    finishes(lambda: b.take(100).__enter__())


def test_a_wait_that_fails_leaves_the_line(monkeypatch: pytest.MonkeyPatch) -> None:
    b = PixelBudget(pixels=100, slots=1)
    real = b._cond.wait

    def out_of_memory(timeout: float | None = None) -> bool:
        monkeypatch.setattr(b._cond, "wait", real)
        raise MemoryError

    with b.take(1):
        monkeypatch.setattr(b._cond, "wait", out_of_memory)
        with pytest.raises(MemoryError):
            finishes(lambda: b.take(1).__enter__())
        assert b.waiting == 0
    finishes(lambda: b.take(1).__enter__())


class FailingWait(threading.Condition):
    """The wait of the thread ``doomed`` runs out of memory once ``fail`` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.fail = threading.Event()

    def wait(self, timeout: float | None = None) -> bool:
        if threading.current_thread().name != "doomed":
            return super().wait(timeout)
        while not self.fail.is_set():
            super().wait(0.002)
        raise MemoryError


@pytest.mark.parametrize(
    ("line", "inside_after_failure"),
    [
        ([("doomed", 60), ("last", 10)], ["last"]),  # nobody else would call the one behind a failed head
        ([("first", 60), ("doomed", 10), ("last", 10)], []),  # the head still waits, then both get in
    ],
)
def test_a_failed_wait_strands_nobody_behind_it(
    line: list[tuple[str, int]], inside_after_failure: list[str]
) -> None:
    b = PixelBudget(pixels=100, slots=8)
    b._cond = cond = FailingWait()
    let_go, inside, failed = threading.Event(), list[str](), list[str]()

    def run(pixels: int) -> None:
        name = threading.current_thread().name
        try:
            with b.take(pixels):
                inside.append(name)
                let_go.wait(10)
        except MemoryError:
            failed.append(name)

    threads = [threading.Thread(target=run, args=(px,), name=name, daemon=True) for name, px in line]
    try:
        with b.take(50):
            for n, t in enumerate(threads, 1):
                t.start()
                eventually(lambda n=n: b.waiting == n)
            cond.fail.set()
            eventually(lambda: failed == ["doomed"] and inside == inside_after_failure)
        eventually(lambda: sorted(inside) == sorted(name for name, _ in line if name != "doomed"))
        assert b.waiting == 0
    finally:
        let_go.set()
    for t in threads:
        t.join(5)
        assert not t.is_alive()


class SlowHead(threading.Condition):
    """Wakes the thread ``first`` only after ``second`` has looked, found itself not first and gone back to wait."""

    def __init__(self) -> None:
        super().__init__()
        self.looked, self.waits = threading.Event(), 0

    def wait(self, timeout: float | None = None) -> bool:
        name = threading.current_thread().name
        if name == "second":
            self.waits += 1
            if self.waits == 2:
                self.looked.set()
        got = super().wait(timeout)
        while name == "first" and not self.looked.is_set():
            super().wait(0.002)
        return got


def test_whoever_gets_in_calls_the_next_one_that_fits() -> None:
    b = PixelBudget(pixels=100, slots=8)
    b._cond = SlowHead()
    let_go, inside = threading.Event(), list[str]()

    def run() -> None:
        with b.take(10):
            inside.append(threading.current_thread().name)
            let_go.wait(10)

    with b.take(100):
        for n, name in enumerate(("first", "second"), 1):
            threading.Thread(target=run, name=name, daemon=True).start()
            eventually(lambda n=n: b.waiting == n)
    eventually(lambda: inside == ["first", "second"])
    let_go.set()


def test_a_picture_is_open_only_while_it_holds_its_share(
    monkeypatch: pytest.MonkeyPatch, budget: PixelBudget
) -> None:
    held: list[tuple[int, int]] = []
    real = coverthumb._reencode
    monkeypatch.setattr(
        coverthumb, "_reencode", lambda d: held.append((budget._open, budget._used)) or real(d)
    )
    shrink_cover(noisy((1600, 2400), "PNG"))
    assert held == [(1, 1600 * 2400)]
    assert (budget._open, budget._used) == (0, 0)


def _exif() -> Image.Exif:
    exif = Image.Exif()
    exif[0x0112] = 3  # upside down
    return exif


@pytest.mark.parametrize(
    ("fmt", "mode", "save"),
    [
        ("JPEG", "RGB", {}),
        ("JPEG", "RGB", {"progressive": True}),
        ("JPEG", "CMYK", {}),
        ("PNG", "RGB", {}),  # Pillow decodes a PNG without an eXIf chunk to answer getexif()
        ("PNG", "RGB", {"exif": _exif()}),
        ("PNG", "RGBA", {}),
        ("PNG", "P", {}),
        ("PNG", "RGB", {"save_all": True, "append_images": [Image.new("RGB", (900, 1350))]}),
        ("WEBP", "RGB", {}),
        ("WEBP", "RGBA", {"exif": _exif()}),
        ("WEBP", "RGB", {"save_all": True, "append_images": [Image.new("RGB", (900, 1350))]}),
        ("GIF", "P", {}),
        ("GIF", "P", {"save_all": True, "append_images": [Image.new("P", (900, 1350))]}),
    ],
)
def test_nothing_is_decoded_before_there_is_room(
    monkeypatch: pytest.MonkeyPatch, budget: PixelBudget, fmt: str, mode: str, save: dict[str, Any]
) -> None:
    monkeypatch.setattr(defaults, "COVER_SHRINK_OVER_BYTES", 1000)
    data = noisy((900, 1350), fmt, mode, **save)
    loads: list[int] = []
    real = ImageFile.ImageFile.load
    monkeypatch.setattr(ImageFile.ImageFile, "load", lambda img: loads.append(budget._open) or real(img))
    shrink_cover(data)
    assert loads and set(loads) == {1}


# ---- what the server may use --------------------------------------------------------------------------------
@pytest.mark.parametrize(("cores", "slots"), [(None, 1), (1, 1), (2, 1), (4, 2), (20, 4)])
def test_half_the_cores_stay_free_for_the_reader(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cores: int | None, slots: int
) -> None:
    monkeypatch.setattr(coverthumb, "_CPU_MAX", tmp_path / "missing")
    monkeypatch.setattr(coverthumb.os, "process_cpu_count", lambda: cores)
    assert coverthumb._slots() == slots


@pytest.mark.parametrize(
    ("cpu_max", "slots"),
    [
        ("max 100000\n", 4),
        ("400000 100000\n", 2),
        ("50000 100000\n", 1),
        ("9900000 100000\n", 4),
        ("", 4),
        ("1 0\n", 4),
    ],
)
def test_a_containers_cpu_limit_counts_as_its_cores(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cpu_max: str, slots: int
) -> None:
    (tmp_path / "cpu.max").write_text(cpu_max)
    monkeypatch.setattr(coverthumb, "_CPU_MAX", tmp_path / "cpu.max")
    monkeypatch.setattr(coverthumb.os, "process_cpu_count", lambda: 20)
    assert coverthumb._slots() == slots


def one_scan_per_component(size: tuple[int, int], scans: int, before: bytes) -> bytes:
    """A baseline JPEG that stores Y, then Cb, then Cr: nothing says "progressive", all of it stays in memory."""

    def segments(jpeg: bytes) -> tuple[dict[int, bytes], bytes]:
        at, found = 2, dict[int, bytes]()
        while jpeg[at + 1] != 0xDA:
            end = at + 2 + int(struct.unpack(">H", jpeg[at + 2 : at + 4])[0])
            found[jpeg[at + 1]] = found.get(jpeg[at + 1], b"") + jpeg[at:end]
            at = end
        return found, jpeg[at + 10 : -2]  # the pixels after a one-component scan header

    parts = []
    for channel in opened(noisy(size, "PNG")).convert("YCbCr").split():
        out = BytesIO()
        channel.save(out, "JPEG", quality=90)
        parts.append(segments(out.getvalue()))
    head = parts[0][0]
    frame = struct.pack(">BBHBHHB", 0xFF, 0xC0, 17, 8, size[1], size[0], 3) + bytes(
        [1, 0x11, 0, 2, 0x11, 0, 3, 0x11, 0]
    )
    body = b"".join(
        bytes([0xFF, 0xDA, 0, 8, 1, n, 0, 0, 63, 0]) + pixels
        for n, (_, pixels) in enumerate(parts[:scans], 1)
    )
    return b"\xff\xd8" + head[0xDB] + frame + head[0xC4] + before + body + b"\xff\xd9"


@pytest.mark.parametrize(
    ("scans", "before"),
    [
        (3, b""),
        (1, b""),  # libjpeg keeps every pixel as soon as the first scan lacks a component
        (3, b"\xff\xfe\x00\x06\xff\xda\x00\x0c"),  # a comment that looks like the start of a complete scan
    ],
)
def test_a_jpeg_in_several_scans_costs_all_its_pixels(
    monkeypatch: pytest.MonkeyPatch, scans: int, before: bytes
) -> None:
    data = one_scan_per_component((1600, 2400), scans, before)
    assert "progressive" not in opened(data).info
    assert asked_pixels(monkeypatch, data) == [1600 * 2400]


def asked_pixels(monkeypatch: pytest.MonkeyPatch, data: bytes) -> list[int]:
    asked: list[int] = []
    real = coverthumb._OPEN.take
    monkeypatch.setattr(coverthumb._OPEN, "take", lambda n: asked.append(n) or real(n))
    monkeypatch.setattr(coverthumb, "_reencode", lambda d: None)  # only the price matters here
    shrink_cover(data)
    return asked


@pytest.mark.parametrize(
    ("fmt", "mode", "save", "pixels"),
    [
        ("JPEG", "RGB", {}, 800 * 1200),  # decoded at half its size
        ("JPEG", "L", {}, 800 * 1200),
        ("JPEG", "CMYK", {}, 800 * 1200),
        (
            "JPEG",
            "RGB",
            {"progressive": True},
            1600 * 2400,
        ),  # all its coefficients are in memory at any scale
        ("PNG", "RGB", {}, 1600 * 2400),
        ("WEBP", "RGB", {}, 1600 * 2400),
        ("GIF", "P", {}, 1600 * 2400),
    ],
)
def test_a_cover_costs_the_pixels_it_opens(
    monkeypatch: pytest.MonkeyPatch, fmt: str, mode: str, save: dict[str, Any], pixels: int
) -> None:
    assert asked_pixels(monkeypatch, noisy((1600, 2400), fmt, mode, **save)) == [pixels]
