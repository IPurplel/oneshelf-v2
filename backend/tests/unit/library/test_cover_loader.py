"""CoverLoader (ARCHITECTURE 8.4a): warm, single flight, promotion, "still on its way", failure memo, batched rows."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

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
        cache = build_caches(Config(data_dir=tmp_path, ram_cache_bytes=2**24)).covers
        self.loader = CoverLoader(cache, tmp_path / "x.db", self.site, clock=lambda: self.now)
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
