"""Phase-4 test fakes (tests/fakes/follows.py, tests/fakes/release_source.py) behave as documented."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import pytest

from oneshelf.core import clock
from oneshelf.events.types import Event
from oneshelf.follows.types import ProfileRelease
from oneshelf.sources.base import Priority, Ticket, UnitMeta
from tests.fakes.follows import FakeClock, RecordingPublisher, RecordingReleaseSink
from tests.fakes.release_source import GrowingFakeAdapter


def _keys(units: Sequence[UnitMeta]) -> list[str]:
    return [u.source_key for u in units]


def test_unscripted_lists_match_the_plain_fake() -> None:
    fake = GrowingFakeAdapter()
    assert _keys(fake.list_units("fake-manga", "en").units) == ["fm-1", "fm-2a", "fm-2b", "fm-3", "fm-4"]


def test_grow_appends_new_chapters_in_reading_order() -> None:
    fake = GrowingFakeAdapter()
    new = fake.grow("fake-manga", 2)
    result = fake.list_units("fake-manga", "en")
    assert result.complete and _keys(result.units)[-2:] == new
    assert [u.number for u in result.units][-2:] == ["5", "6"]


def test_collapse_and_restore() -> None:
    fake = GrowingFakeAdapter()
    fake.grow("fake-long", 1)
    fake.collapse("fake-long", keep=10)
    collapsed = fake.list_units("fake-long", "ar")
    assert collapsed.complete and len(collapsed.units) == 10
    fake.restore("fake-long")
    assert len(fake.list_units("fake-long", "ar").units) == 121


def test_rekey_changes_every_key_but_keeps_numbers() -> None:
    fake = GrowingFakeAdapter()
    before = fake.list_units("fake-manga", "en").units
    fake.rekey("fake-manga")
    after = fake.list_units("fake-manga", "en").units
    assert not set(_keys(before)) & set(_keys(after))
    assert [u.number for u in before] == [u.number for u in after]


def test_progressive_listing_stops_after_the_first_page() -> None:
    fake = GrowingFakeAdapter()
    fake.grow("fake-long", 3)
    pages: list[int] = []

    def first_page_only(batch: Sequence[UnitMeta]) -> bool:
        pages.append(len(batch))
        return False

    result = fake.list_units("fake-long", "ar", ticket=Ticket(Priority.BACKGROUND), progress=first_page_only)
    assert pages == [50] and result.stopped_early and not result.complete
    assert _keys(result.units)[-1] == "fake-long-g3"  # newest first page, returned in reading order
    assert fake.calls[-1][0] == "list_units" and fake.calls[-1][3] == Priority.BACKGROUND


def test_recording_publisher_and_sink() -> None:
    pub = RecordingPublisher()
    pub.publish("p1", Event("notification", {"unread": 1}))
    assert pub.for_profile("p1") == [Event("notification", {"unread": 1})] and pub.for_profile("p2") == []
    sink = RecordingReleaseSink(allowed={"fake"})
    assert sink.download_allowed("fake") and not sink.download_allowed("mangadex")
    sink.on_releases(None, [ProfileRelease("p1", "t", "w", ("u1",), download_new=True)])
    assert sink.calls == [[ProfileRelease("p1", "t", "w", ("u1",), download_new=True)]]


def test_fake_clock_drives_core_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    fc = FakeClock(datetime(2026, 1, 1, tzinfo=UTC)).install(monkeypatch)
    assert clock.now_iso() == "2026-01-01T00:00:00.000Z"
    fc.advance(12 * 3600)
    assert clock.now_iso() == "2026-01-01T12:00:00.000Z"
