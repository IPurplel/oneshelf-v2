"""CoverLoader (ARCHITECTURE 8.4a): warm, single flight, promotion, "still on its way", failure memo, batched rows."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from oneshelf.config import Config
from oneshelf.core.caches import build_caches
from oneshelf.library import cover_loader
from oneshelf.library.cover_loader import CoverLoader
from oneshelf.settings import defaults
from oneshelf.sources.base import FetchedImage, Priority, SourceError, Ticket
from oneshelf.sources.fake import _cover_png


class Site:
    def __init__(self) -> None:
        self.open = threading.Event()
        self.open.set()
        self.calls: list[str] = []
        self.tickets: dict[str, Ticket] = {}
        self.fail: SourceError | None = None

    def __call__(self, source_id: str, url: str, ticket: Ticket) -> FetchedImage:
        self.calls.append(url)
        self.tickets[url] = ticket
        assert self.open.wait(10)
        if self.fail:
            raise self.fail
        return FetchedImage(data=_cover_png(url), media_type="image/png")


class Rig:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.site = Site()
        self.now = 0.0
        self.commits: list[list[str]] = []
        self.cache = build_caches(Config(data_dir=tmp_path, ram_cache_bytes=2**24)).covers
        self.loader = CoverLoader(self.cache, tmp_path / "x.db", self.site, clock=lambda: self.now)
        monkeypatch.setattr(self.loader, "_record", lambda rows: self.commits.append([r[0] for r in rows]))

    def wait(
        self, cid: str, timeout: float | None = 5, source: str = "s", priority: Any = Priority.NEAR
    ) -> Any:
        return self.loader.wait(source, cid, f"u/{cid}", priority, timeout)

    def warm(self, *ids: str, source: str = "s") -> None:
        self.loader.warm(source, [(i, f"u/{i}", Priority.BACKGROUND) for i in ids])


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Rig]:
    r = Rig(tmp_path, monkeypatch)
    yield r
    r.site.open.set()
    r.loader.close(time.monotonic() + 2)


def eventually(check: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not check():
        assert time.monotonic() < end, "never happened"
        time.sleep(0.005)


def test_a_slow_cover_gives_the_caller_back_and_is_fetched_once(rig: Rig) -> None:
    rig.site.open.clear()
    assert rig.wait("a", 0.01) is None
    assert rig.wait("a", 0.01) is None
    rig.site.open.set()
    assert rig.wait("a").media_type == "image/png"
    assert rig.site.calls == ["u/a"]


def test_a_request_raises_the_background_fetch_it_joins(rig: Rig) -> None:
    rig.site.open.clear()
    rig.warm("a")
    eventually(lambda: rig.site.calls == ["u/a"])
    assert rig.site.tickets["u/a"].priority == Priority.BACKGROUND
    rig.wait("a", 0.01, priority=Priority.NEAR)
    assert rig.site.tickets["u/a"].priority == Priority.NEAR and rig.site.calls == ["u/a"]


def test_covers_let_other_requests_of_their_priority_go_first(rig: Rig) -> None:
    rig.warm("a")
    assert rig.wait("b", priority=Priority.INTERACTIVE) is not None
    eventually(lambda: len(rig.site.tickets) == 2)
    assert all(t.after_peers for t in rig.site.tickets.values())


def test_a_slow_site_does_not_delay_another_ones_covers(rig: Rig) -> None:
    real = rig.site.open
    real.clear()
    rig.warm(*"abcdefgh", source="slow")
    eventually(lambda: len(rig.site.calls) == defaults.COVER_WORKERS_PER_SOURCE)
    rig.site.open = threading.Event()
    rig.site.open.set()
    assert rig.wait("z", source="quick") is not None
    real.set()


def test_a_failure_is_remembered_for_a_while_then_asked_again(rig: Rig) -> None:
    rig.site.fail = SourceError("unavailable", "down")
    for _ in range(3):
        with pytest.raises(SourceError):
            rig.wait("a")
    rig.warm("a")
    assert rig.site.calls == ["u/a"]
    rig.site.fail = None
    rig.now += defaults.COVER_FAILURE_TTL_S
    assert rig.wait("a") is not None


def test_a_cover_the_site_says_it_lacks_is_asked_again_less_and_less_often(rig: Rig) -> None:
    # live, 2026-12-26: archive.org answers a placeholder for a while, then the real thumbnail
    rig.site.fail = SourceError("not_found", "placeholder")
    steps = defaults.COVER_NOT_FOUND_BACKOFF_S
    assert steps == tuple(sorted(steps)) and steps[0] > defaults.COVER_FAILURE_TTL_S
    for n, step in enumerate(steps, 1):
        with pytest.raises(SourceError):
            rig.wait("a")
        assert len(rig.site.calls) == n
        rig.now += step - 1
        with pytest.raises(SourceError):
            rig.wait("a")  # still remembered: no request
        assert len(rig.site.calls) == n
        rig.now += 1
    with pytest.raises(SourceError):
        rig.wait("a")  # past the last step, the last one repeats
    rig.now += steps[-1]
    rig.site.fail = None
    assert rig.wait("a") is not None
    rig.site.fail = SourceError("not_found", "placeholder")
    rig.now += 1
    assert rig.wait("a") is not None  # stored: a success forgets the back-off


def test_a_new_kind_of_failure_starts_from_the_short_wait(rig: Rig) -> None:
    rig.site.fail = SourceError("not_found", "placeholder")
    with pytest.raises(SourceError):
        rig.wait("a")
    rig.now += defaults.COVER_NOT_FOUND_BACKOFF_S[0]
    rig.site.fail = SourceError("unavailable", "down")
    with pytest.raises(SourceError):
        rig.wait("a")
    rig.now += defaults.COVER_FAILURE_TTL_S
    rig.site.fail = None
    assert rig.wait("a") is not None


def test_the_newest_listing_goes_first_and_the_queue_is_bounded(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cover_loader.defaults, "COVER_WORKERS_PER_SOURCE", 1)
    monkeypatch.setattr(cover_loader.defaults, "COVER_QUEUE_MAX", 3)
    rig.site.open.clear()
    rig.warm("busy")
    eventually(lambda: rig.site.calls == ["u/busy"])
    rig.warm("old1", "old2", "old3")
    rig.warm("new1", "new2")  # two of the old ones make room
    rig.site.open.set()
    eventually(lambda: len(rig.site.calls) == 4)
    assert rig.site.calls == ["u/busy", "u/new1", "u/new2", "u/old1"]


def test_rows_are_written_together_after_the_pictures(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cover_loader.defaults, "COVER_WORKERS_PER_SOURCE", 1)
    rig.site.open.clear()
    rig.warm(*"abcde")
    rig.site.open.set()
    eventually(lambda: sum(map(len, rig.commits)) == 5)
    assert rig.commits == [list("abcde")]


def test_close_fails_what_is_queued_and_accepts_nothing_new(rig: Rig) -> None:
    rig.site.open.clear()
    rig.warm(*"abcdefgh")
    rig.site.open.set()
    rig.loader.close(time.monotonic() + 2)
    with pytest.raises(SourceError):
        rig.wait("later")


def _big_png() -> bytes:
    out = BytesIO()
    noise = Image.frombytes("RGB", (64, 96), os.urandom(64 * 96 * 3))
    noise.resize((1600, 2400), Image.Resampling.BILINEAR).save(out, "PNG")
    return out.getvalue()


def test_a_large_cover_is_stored_at_display_size(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    big = _big_png()
    monkeypatch.setattr(rig.loader, "_fetch", lambda *_: FetchedImage(data=big, media_type="image/png"))
    got = rig.wait("a")
    assert got.media_type == "image/jpeg" and got.size < len(big) / 3
    assert rig.cache.get("a").data == got.data


def test_a_large_cover_cached_before_is_shrunk_in_the_background_once(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    big = _big_png()
    hit = rig.cache.put_bytes("a", big, "image/png")
    runs: list[int] = []
    real = cover_loader.shrink_cover
    monkeypatch.setattr(cover_loader, "shrink_cover", lambda d: runs.append(1) or real(d))
    for _ in range(3):
        rig.loader.shrink_later("a", hit)
    eventually(lambda: rig.cache.get("a").media_type == "image/jpeg")
    eventually(lambda: rig.commits == [["a"]])  # its row says JPEG now
    assert runs == [1] and rig.site.calls == []


def test_a_small_cached_cover_is_left_alone(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cover_loader, "shrink_cover", lambda d: pytest.fail("not needed"))
    small = _cover_png("a")
    rig.loader.shrink_later("a", rig.cache.put_bytes("a", small, "image/png"))
    rig.loader.close(time.monotonic() + 2)
    assert rig.cache.get("a").data == small


def test_nothing_is_shrunk_after_close(rig: Rig) -> None:
    hit = rig.cache.put_bytes("a", _big_png(), "image/png")
    rig.loader.close(time.monotonic() + 2)
    rig.loader.shrink_later("a", hit)
    assert rig.cache.get("a").media_type == "image/png"
