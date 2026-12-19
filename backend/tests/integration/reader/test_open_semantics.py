"""Phase-1 LATER 3: only E30/E32 count as opening a unit. E29 (context, also used for peeking at the next
chapter) must not drop the queued AHEAD/PREFETCH work of the unit the reader is on."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from oneshelf.reader.fetcher import ReaderFetcher, UnitRef
from oneshelf.reader.prefetch import Job
from oneshelf.sources.base import Priority
from oneshelf.sources.fake import FakeAdapter
from tests.integration.reader.conftest import Seeded
from tests.integration.reader.test_reader_api import wait


def _queue_unit_a(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> tuple[ReaderFetcher, UnitRef, str, str]:
    s = seed("fake-long")
    fetcher: ReaderFetcher = signed_in.app.state.fetcher  # type: ignore[attr-defined]
    a, b = s.units[0].id, s.units[1].id
    ref = UnitRef(a, "fake", s.units[0].source_key, "orig")
    fetcher.descriptor(ref, Priority.VIEW)  # page jobs queue as such only once the descriptor is cached
    fake.latency_s = 0.3
    assert signed_in.get(f"/api/reader/units/{a}/pages").status_code == 200  # the session opens A (E30)
    fetcher.schedule(ref, [Job("page", ref, Priority.AHEAD, i, a) for i in range(6)])
    assert fetcher.queue_order(ref)  # workers are busy: some jobs of unit A are still queued
    return fetcher, ref, a, b


def test_e29_for_another_unit_leaves_the_current_units_queue_alone(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    fetcher, ref, _, b = _queue_unit_a(signed_in, seed, fake)
    before = fetcher.queue_order(ref)
    assert (
        signed_in.get(f"/api/reader/units/{b}").status_code == 200
    )  # E29: a peek (the reader's next chapter)
    assert fetcher.queue_order(ref)  # still queued
    assert set(fetcher.queue_order(ref)) <= set(before)
    fake.latency_s = 0.0
    wait(signed_in)


def test_e30_for_another_unit_drops_the_previous_units_queue(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    fetcher, ref, _, b = _queue_unit_a(signed_in, seed, fake)
    assert signed_in.get(f"/api/reader/units/{b}/pages").status_code == 200  # E30: the session now reads B
    assert fetcher.queue_order(ref) == []
    fake.latency_s = 0.0
    wait(signed_in)
