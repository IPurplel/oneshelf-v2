from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.reader.verify import Verifier
from tests.unit.reader.conftest import Rig

PNG_OK = None


def good_png() -> bytes:
    from oneshelf.sources.fake import _page_png

    return _page_png("fm-1", 0)


def corrupt_png() -> bytes:
    data = bytearray(good_png())
    # keep signature, IHDR and the IEND trailer; damage the compressed pixel data in between
    mid = len(data) // 2
    data[mid : mid + 40] = b"\x00" * 40
    return bytes(data)


def test_corrupt_page_is_evicted_from_both_tiers(rig: Rig) -> None:
    v = Verifier(rig.caches, start=False)
    rig.caches.pages.put_bytes("page:a", corrupt_png(), "image/png")
    rig.caches.pages.put_bytes("page:b", good_png(), "image/png")
    assert v.verify_now("page:a") is False and v.verify_now("page:b") is True
    assert not rig.caches.pages.contains("page:a") and not rig.caches.mem.contains("pages", "page:a")
    assert rig.caches.pages.contains("page:b")
    assert v.verify_now("page:missing") is True


def test_verifier_reads_the_ram_tier_without_opening_a_file(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    v = Verifier(rig.caches, start=False)
    rig.caches.pages.put_bytes("page:ram", good_png(), "image/png")

    def boom(*a: object, **k: object) -> object:
        raise AssertionError("file opened")

    monkeypatch.setattr(Path, "open", boom)
    monkeypatch.setattr(Path, "read_bytes", boom)
    assert v.verify_now("page:ram") is True


def test_background_thread_verifies_and_is_rate_limited(rig: Rig) -> None:
    slept: list[float] = []
    v = Verifier(rig.caches, per_second=4, sleep=slept.append)
    try:
        for i in range(3):
            rig.caches.pages.put_bytes(f"page:{i}", corrupt_png() if i == 1 else good_png(), "image/png")
            v.enqueue(f"page:{i}")
        assert v.wait_idle(5)
        assert not rig.caches.pages.contains("page:1") and rig.caches.pages.contains("page:0")
        assert all(s == pytest.approx(0.25) for s in slept)
    finally:
        v.close()
