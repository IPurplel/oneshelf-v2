from __future__ import annotations

import threading
import time
from collections.abc import Callable

import pytest

from oneshelf.reader import prefetch
from oneshelf.reader.fetcher import UnitRef, desc_key
from oneshelf.reader.prefetch import Job
from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError
from tests.unit.reader.conftest import Rig

MakeUnit = Callable[..., UnitRef]


def seed_desc(rig: Rig, unit: UnitRef, n: int) -> PageDescriptor:
    """Cache a descriptor without an upstream call (workers=0 rigs queue page jobs only when it is cached)."""
    desc = PageDescriptor(unit.unit_key, "v1", unit.quality, tuple(f"p{i}" for i in range(n)), "now")
    rig.caches.descriptors.put_json(desc_key(unit), desc.to_json())
    return desc


def test_descriptor_cached_after_first_call(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make()
    u = make_unit()
    d1, cached1 = fetcher.descriptor_ex(u, Priority.VIEW)
    d2, cached2 = fetcher.descriptor_ex(u, Priority.VIEW)
    assert d1 == d2 and (cached1, cached2) == (False, True)
    assert [c[0] for c in fake.calls] == ["page_descriptor"]


def test_page_miss_then_ram_hit(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make()
    u = make_unit()
    desc = fetcher.descriptor(u, Priority.VIEW)
    got, timing = fetcher.page_timed(u, desc, 0, Priority.VIEW, timeout_s=5)
    assert timing.source == "miss" and got.data and got.media_type == "image/png"
    got2, timing2 = fetcher.page_timed(u, desc, 0, Priority.VIEW, timeout_s=5)
    assert timing2.source == "ram" and got2.data == got.data
    assert [c[0] for c in fake.calls].count("fetch_page") == 1


def test_disk_hit_after_ram_cleared_is_promoted(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make()
    u = make_unit()
    desc = fetcher.descriptor(u, Priority.VIEW)
    fetcher.page(u, desc, 0, Priority.VIEW, timeout_s=5)
    rig.caches.mem._data.clear()  # type: ignore[attr-defined]
    _, t1 = fetcher.page_timed(u, desc, 0, Priority.VIEW, timeout_s=5)
    _, t2 = fetcher.page_timed(u, desc, 0, Priority.VIEW, timeout_s=5)
    assert (t1.source, t2.source) == ("disk", "ram")
    assert [c[0] for c in fake.calls].count("fetch_page") == 1


def test_parallel_requests_for_one_page_make_one_upstream_call(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make(latency_s=0.1)
    u = make_unit()
    desc = fetcher.descriptor(u, Priority.VIEW)
    results: list[bytes | None] = []

    def go() -> None:
        results.append(fetcher.page(u, desc, 2, Priority.VIEW, timeout_s=5).data)

    threads = [threading.Thread(target=go) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 6 and len(set(results)) == 1
    assert [c[0] for c in fake.calls].count("fetch_page") == 1


def test_invalid_image_bytes_are_rejected_and_not_cached(
    rig: Rig, make_unit: MakeUnit, monkeypatch: pytest.MonkeyPatch
) -> None:
    from oneshelf.sources import fake as fake_mod
    from oneshelf.sources.base import FetchedImage

    fake, fetcher = rig.make()
    u = make_unit()
    desc = fetcher.descriptor(u, Priority.VIEW)

    def bad(unit_key: str, d: PageDescriptor, index: int, *, ticket: object) -> FetchedImage:
        return FetchedImage(b"<html>not an image</html>", "image/png")

    monkeypatch.setattr(fake, "fetch_page", bad)
    with pytest.raises(SourceError) as e:
        fetcher.page(u, desc, 0, Priority.VIEW, timeout_s=5)
    assert e.value.code == "parse_error"
    key = f"page:{u.unit_id}:{desc.version}:{desc.quality}:0"
    assert not rig.caches.pages.contains(key)
    assert fake_mod  # keep import used


def test_view_ticket_promotion_one_upstream_call(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make(latency_s=0.15, concurrency=1)
    u = make_unit()
    desc = fetcher.descriptor(u, Priority.VIEW)
    fetcher.schedule(u, [Job("page", u, Priority.AHEAD, i, u.unit_id) for i in range(6)])
    time.sleep(0.02)
    got = fetcher.page(u, desc, 5, Priority.VIEW, timeout_s=5)
    assert got.data
    fetcher.wait_idle(10)
    fetches = [c for c in fake.calls if c[0] == "fetch_page" and c[2] == 5]
    assert len(fetches) == 1 and fetches[0][3] == Priority.VIEW


def test_queue_is_bounded_oldest_lowest_priority_dropped(rig: Rig, make_unit: MakeUnit) -> None:
    _, fetcher = rig.make(workers=0)
    u = make_unit()
    n = defaults.PREFETCH_QUEUE_MAX + 20
    seed_desc(rig, u, n + 1010)
    fetcher.schedule(u, [Job("page", u, Priority.AHEAD, i, u.unit_id) for i in range(n)])
    assert fetcher.stats().queued == defaults.PREFETCH_QUEUE_MAX
    fetcher.schedule(u, [Job("page", u, Priority.NEAR, 1000 + i, u.unit_id) for i in range(5)])
    st = fetcher.stats()
    assert st.queued == defaults.PREFETCH_QUEUE_MAX and st.queued_by_priority[Priority.NEAR] == 5
    # the survivors are the newest AHEAD jobs: the first ones were dropped
    assert not fetcher.has_queued(u, "page", 0) and fetcher.has_queued(u, "page", n - 1)


def test_expired_jobs_are_dropped(rig: Rig, make_unit: MakeUnit) -> None:
    now = [100.0]
    _, fetcher = rig.make(workers=0, clock=lambda: now[0])
    u = make_unit()
    seed_desc(rig, u, 5)
    fetcher.schedule(u, [Job("page", u, Priority.AHEAD, i, u.unit_id) for i in range(5)])
    assert fetcher.stats().queued == 5
    now[0] += defaults.PREFETCH_TASK_TTL_S + 1
    assert fetcher.stats().queued == 0


def test_forget_drops_only_queued_jobs_of_that_unit(rig: Rig, make_unit: MakeUnit) -> None:
    _, fetcher = rig.make(workers=0)
    a, b = make_unit("fm-1"), make_unit("fm-4")
    seed_desc(rig, a, 4)
    seed_desc(rig, b, 3)
    fetcher.schedule(a, [Job("page", a, Priority.AHEAD, i, a.unit_id) for i in range(4)])
    fetcher.schedule(b, [Job("page", b, Priority.AHEAD, i, b.unit_id) for i in range(3)])
    assert fetcher.forget(a.unit_id) == 4
    assert fetcher.stats().queued == 3
    assert fetcher.forget(a.unit_id) == 0


def test_replan_moves_queued_ahead_jobs_to_the_back(rig: Rig, make_unit: MakeUnit) -> None:
    _, fetcher = rig.make(workers=0)
    u = make_unit()
    desc = seed_desc(rig, u, 10)
    fetcher.schedule(u, prefetch.on_page_list(u, desc, set(), None))
    assert fetcher.queue_order(u)[:3] == [0, 1, 2]
    fetcher.schedule(u, prefetch.on_view(u, desc, 6, set()))
    order = fetcher.queue_order(u)
    assert order[:3] == [7, 8, 9] and order[-1] == 4  # NEAR first (7,8,9,5 raised), AHEAD continues from k


def test_view_is_never_starved_by_prefetch(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make(latency_s=0.4, concurrency=16, workers=4)
    u = make_unit()
    desc = fetcher.descriptor(u, Priority.VIEW)
    fetcher.schedule(u, [Job("page", u, Priority.PREFETCH, i, u.unit_id) for i in range(5)])
    time.sleep(0.1)  # every non-reserved worker is now inside a PREFETCH fetch
    t0 = time.monotonic()
    fetcher.page(u, desc, 5, Priority.VIEW, timeout_s=5)
    assert fake.started[("fetch_page", u.unit_key, 5)].is_set()
    assert time.monotonic() - t0 < 0.4 + 0.25


def test_book_state_and_single_flight_download(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make()
    u = make_unit("fp-1")
    assert fetcher.book_state(u).kind == "absent"
    fake.hold_download()
    fetcher.start_book(u, Priority.VIEW)
    fetcher.start_book(u, Priority.VIEW)
    assert fake.download_held.wait(5)
    st = fetcher.book_state(u)
    assert st.kind == "downloading" and st.received > 0 and st.total
    fake.release_download()
    fetcher.wait_idle(10)
    assert fetcher.book_state(u).kind == "cached"
    assert [c[0] for c in fake.calls].count("fetch_book") == 1


def test_a_book_download_carries_on_when_the_reader_moves_to_another_work(
    rig: Rig, make_unit: MakeUnit
) -> None:
    fake, fetcher = rig.make()
    book, other = make_unit("fp-1"), make_unit()
    fetcher.opened("s1", book.unit_id)
    fake.hold_download()
    fetcher.start_book(book, Priority.VIEW)
    assert fake.download_held.wait(5)
    fetcher.opened("s1", other.unit_id)  # the reader was closed and something else opened
    fake.release_download()
    fetcher.wait_idle(10)
    assert fetcher.book_state(book).kind == "cached"


def test_failed_book_reports_once_then_retries(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make()
    u = make_unit("fp-1")
    fake.fail_next("fetch_book", SourceError("unavailable", "down"))
    fetcher.start_book(u, Priority.VIEW)
    fetcher.wait_idle(10)
    st = fetcher.book_state(u)
    assert st.kind == "failed" and isinstance(st.error, SourceError)
    assert fetcher.book_state(u).kind == "absent"
    fetcher.start_book(u, Priority.VIEW)
    fetcher.wait_idle(10)
    assert fetcher.book_state(u).kind == "cached"


def _desc_calls(fake: object, unit: UnitRef) -> int:
    return len([c for c in fake.calls if c[0] == "page_descriptor" and c[1] == unit.unit_key])  # type: ignore[attr-defined]


def test_next_unit_warm_up_costs_one_descriptor_call(rig: Rig, make_unit: MakeUnit) -> None:
    """Review M2: the next chapter's descriptor + warm pages make ONE page_descriptor (at-home) call."""
    fake, fetcher = rig.make(latency_s=0.05)
    a, b = make_unit(), make_unit("fm-4")
    desc = fetcher.descriptor(a, Priority.VIEW)
    fetcher.schedule(a, prefetch.on_page_list(a, desc, set(), b))
    assert fetcher.wait_idle(10)
    assert _desc_calls(fake, b) == 1
    fetched = [c for c in fake.calls if c[0] == "fetch_page" and c[1] == b.unit_key]
    assert len(fetched) == defaults.NEXT_UNIT_WARM_PAGES  # the warm pages are still fetched


def test_context_warm_up_of_a_cold_unit_costs_one_descriptor_call(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make(latency_s=0.05)
    u = make_unit()
    fetcher.schedule(u, prefetch.on_context(u, "pages"))
    assert fetcher.wait_idle(10)
    assert _desc_calls(fake, u) == 1
    fetched = [c for c in fake.calls if c[0] == "fetch_page" and c[1] == u.unit_key]
    assert len(fetched) == defaults.CONTEXT_WARM_PAGES


def test_warm_pages_never_run_above_their_planned_priority(rig: Rig, make_unit: MakeUnit) -> None:
    fake, fetcher = rig.make(latency_s=0.02)
    u = make_unit()
    fetcher.schedule(u, prefetch.on_context(u, "pages"))
    assert fetcher.wait_idle(10)
    assert all(c[3] >= Priority.PREFETCH for c in fake.calls if c[0] == "fetch_page")


def test_book_open_with_disk_tier_off_opens_and_leaves_the_root_untouched(rig, make_unit) -> None:  # type: ignore[no-untyped-def]
    from oneshelf.sources.base import Priority

    _, fetcher = rig.make()
    for c in rig.caches.disk_caches():
        c.set_disk_enabled(False)  # what _bind_cache_root does when /cache is unavailable
    got = fetcher.book(make_unit("fb-1"), Priority.VIEW, timeout_s=10)
    assert got is not None
    assert not (rig.caches.books._root / ".tmp").exists()  # noqa: SLF001
    assert list(rig.caches.books._root.rglob("*")) == []  # noqa: SLF001


def _remove_pages(monkeypatch: pytest.MonkeyPatch, fake: object, gone: set[int]) -> None:
    """The source lists these pages but answers 404 for their images."""
    real = fake.fetch_page  # type: ignore[attr-defined]

    def fetch_page(unit_key: str, desc: PageDescriptor, index: int, *, ticket: object) -> object:
        if index in gone:
            fake.calls.append(("fetch_page", unit_key, index, Priority.VIEW))  # type: ignore[attr-defined]
            raise SourceError("not_found", "removed")
        return real(unit_key, desc, index, ticket=ticket)

    monkeypatch.setattr(fake, "fetch_page", fetch_page)


def test_a_removed_page_is_asked_for_once_not_on_every_view(
    rig: Rig, make_unit: MakeUnit, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [100.0]
    fake, fetcher = rig.make(clock=lambda: now[0])
    u = make_unit()
    desc = fetcher.descriptor(u, Priority.VIEW)
    _remove_pages(monkeypatch, fake, {0, 1})
    for _ in range(3):  # preload, the image on screen, and the reader asking why
        with pytest.raises(SourceError) as e:
            fetcher.page(u, desc, 0, Priority.VIEW, timeout_s=5)
        assert e.value.code == "not_found"
    first = [c[0] for c in fake.calls]
    assert first.count("fetch_page") == 2 and first.count("page_descriptor") == 2  # one refresh, one retry

    with pytest.raises(SourceError):  # a second removed page: the unit was refreshed a moment ago
        fetcher.page(u, desc, 1, Priority.VIEW, timeout_s=5)
    second = [c[0] for c in fake.calls]
    assert second.count("fetch_page") == 3 and second.count("page_descriptor") == 2

    fetcher.schedule(u, [Job("page", u, Priority.AHEAD, 0, u.unit_id)])  # nor does prefetch ask again
    fetcher.wait_idle(5)
    assert [c[0] for c in fake.calls].count("fetch_page") == 3

    now[0] += defaults.PAGE_GONE_TTL_S + 1
    monkeypatch.undo()
    assert fetcher.page(u, desc, 0, Priority.VIEW, timeout_s=5).data  # the site put it back


def test_a_reuploaded_chapter_still_opens_after_one_refresh(
    rig: Rig, make_unit: MakeUnit, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, fetcher = rig.make()
    u = make_unit()
    old = PageDescriptor(u.unit_key, "old", u.quality, ("a", "b", "c"), "now")
    rig.caches.descriptors.put_json(desc_key(u), old.to_json())
    real = fake.fetch_page

    def fetch_page(unit_key: str, desc: PageDescriptor, index: int, *, ticket: object) -> object:
        if desc.version == "old":
            raise SourceError("not_found", "old upload")
        return real(unit_key, desc, index, ticket=ticket)  # type: ignore[arg-type]

    monkeypatch.setattr(fake, "fetch_page", fetch_page)
    assert fetcher.page(u, old, 0, Priority.VIEW, timeout_s=5).data
    assert fetcher.page(
        u, old, 1, Priority.VIEW, timeout_s=5
    ).data  # planned with the old list, refreshed since
    assert [c[0] for c in fake.calls].count("page_descriptor") == 1
