from __future__ import annotations

import threading
from typing import Any

import pytest
from pydantic import ValidationError

from oneshelf.api.schemas import EpubLocator, PagesLocator, ProgressWrite
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import connect
from oneshelf.progress import service
from oneshelf.settings import defaults
from tests import factories


def write(base: int, page: int = 0, count: int = 10, fraction: float = 0.1, **kw: Any) -> ProgressWrite:
    return ProgressWrite(
        base_revision=base,
        locator=PagesLocator(type="pages", page_index=page, page_count=count),
        fraction=fraction,
        client_id=kw.pop("client_id", "c1"),
        **kw,
    )


@pytest.fixture
def seeded(conn: Any):  # type: ignore[no-untyped-def]
    profile = factories.make_profile(conn, name="P")
    other = factories.make_profile(conn, name="Q")
    work = factories.make_work(conn)
    track = factories.make_track(conn, work.id)
    units = factories.make_units(conn, track.id, 4)
    return profile, other, work, units


def test_get_default_is_unread_revision_zero(conn: Any, seeded: Any) -> None:
    profile, _, work, units = seeded
    p = service.get(conn, profile.id, units[0].id)
    assert (p.state, p.revision, p.locator, p.work_id) == ("unread", 0, None, work.id)


def test_get_unknown_unit_is_not_found(conn: Any, seeded: Any) -> None:
    with pytest.raises(ApiError) as e:
        service.get(conn, seeded[0].id, "nope")
    assert e.value.code == "NOT_FOUND" and e.value.status == 404


def test_first_write_then_stale_revision_conflicts(conn: Any, seeded: Any) -> None:
    profile, _, work, units = seeded
    p1 = service.write(conn, profile.id, units[0].id, write(0, 2, fraction=0.2))
    assert p1.revision == 1 and p1.state == "partial" and p1.work_id == work.id
    p2 = service.write(conn, profile.id, units[0].id, write(1, 3, fraction=0.3, client_label="Phone"))
    assert p2.revision == 2 and p2.client_label == "Phone"
    with pytest.raises(service.ProgressConflict) as e:
        service.write(conn, profile.id, units[0].id, write(1, 9, fraction=0.9))
    assert e.value.current.revision == 2 and e.value.current.locator.page_index == 3  # type: ignore[union-attr]
    with pytest.raises(service.ProgressConflict):  # base 0 when a row exists
        service.write(conn, profile.id, units[0].id, write(0))


def test_two_writers_same_base_exactly_one_wins(conn: Any, config: Any, seeded: Any) -> None:
    profile, _, _, units = seeded
    service.write(conn, profile.id, units[0].id, write(0))
    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def go(page: int) -> None:
        c = connect(config.db_path)
        try:
            barrier.wait()
            service.write(c, profile.id, units[0].id, write(1, page))
            outcomes.append("ok")
        except service.ProgressConflict:
            outcomes.append("conflict")
        finally:
            c.close()

    ts = [threading.Thread(target=go, args=(i,)) for i in (3, 4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(outcomes) == ["conflict", "ok"]
    assert service.get(conn, profile.id, units[0].id).revision == 2


def test_read_is_sticky_and_threshold_auto_reads(conn: Any, seeded: Any) -> None:
    profile, _, _, units = seeded
    a = units[0].id
    p = service.write(conn, profile.id, a, write(0, 9, fraction=defaults.READ_THRESHOLD))
    assert p.state == "read"
    p = service.write(conn, profile.id, a, write(1, 2, fraction=0.2))
    assert p.state == "read" and p.locator.page_index == 2  # type: ignore[union-attr]
    b = units[1].id
    assert service.write(conn, profile.id, b, write(0, 1, fraction=0.5, state="read")).state == "read"


def test_mark_unread_and_read(conn: Any, seeded: Any) -> None:
    profile, _, _, units = seeded
    u = units[0].id
    p = service.mark(conn, profile.id, u, True)
    assert (p.state, p.revision, p.fraction) == ("read", 1, 1.0)
    p = service.mark(conn, profile.id, u, False)
    assert (p.state, p.revision, p.locator, p.fraction) == ("unread", 2, None, None)
    p = service.write(conn, profile.id, u, write(2, 1))  # a new write after unread starts partial again
    assert p.state == "partial" and p.revision == 3


def test_epub_locator_roundtrip(conn: Any, seeded: Any) -> None:
    profile, _, _, units = seeded
    w = ProgressWrite(
        base_revision=0,
        locator=EpubLocator(type="epub", spine_index=1, progression=0.5, spine_count=3),
        fraction=0.5,
        client_id="c",
    )
    p = service.write(conn, profile.id, units[0].id, w)
    assert p.locator == w.locator


def test_write_unknown_unit_not_found(conn: Any, seeded: Any) -> None:
    with pytest.raises(ApiError):
        service.write(conn, seeded[0].id, "nope", write(0))


def test_profiles_are_separate(conn: Any, seeded: Any) -> None:
    a, b, _, units = seeded
    service.write(conn, a.id, units[0].id, write(0, 5))
    assert service.get(conn, b.id, units[0].id).revision == 0
    service.write(conn, b.id, units[0].id, write(0, 1))
    assert service.get(conn, a.id, units[0].id).locator.page_index == 5  # type: ignore[union-attr]


def test_work_progress(conn: Any, seeded: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    profile, _, work, units = seeded
    ticks = iter(f"2026-01-01T00:00:{i:02d}.000Z" for i in range(60))
    monkeypatch.setattr(clock, "now_iso", lambda: next(ticks))
    service.write(conn, profile.id, units[0].id, write(0, fraction=0.3))
    service.write(conn, profile.id, units[1].id, write(0, fraction=0.99))
    wp = service.work_progress(conn, profile.id, work.id)
    assert wp.last_unit_id == units[1].id and wp.last_read_at is not None
    assert wp.units[units[0].id].state == "partial" and wp.units[units[1].id].state == "read"
    assert units[2].id not in wp.units
    empty = service.work_progress(conn, profile.id, factories.make_work(conn).id)
    assert empty.last_unit_id is None and empty.units == {}
    with pytest.raises(ApiError):
        service.work_progress(conn, profile.id, "nope")


def test_continue_one_per_work_next_unit_and_exclusions(
    conn: Any, seeded: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile, other, work, units = seeded
    ticks = iter(f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}.000Z" for i in range(600))
    monkeypatch.setattr(clock, "now_iso", lambda: next(ticks))
    # work 1: unit 0 partial, then unit 1 read -> latest is unit 1 (read) -> suggests unit 2
    service.write(conn, profile.id, units[0].id, write(0, fraction=0.3))
    service.write(conn, profile.id, units[1].id, write(0, fraction=1.0))
    # work 2: partial
    w2 = factories.make_work(conn, title="Second")
    t2 = factories.make_track(conn, w2.id)
    u2 = factories.make_units(conn, t2.id, 2)
    service.write(conn, profile.id, u2[0].id, write(0, fraction=0.4))
    # work 3: the last unit is read: nothing to continue
    w3 = factories.make_work(conn, title="Third")
    t3 = factories.make_track(conn, w3.id)
    u3 = factories.make_units(conn, t3.id, 1)
    service.write(conn, profile.id, u3[0].id, write(0, fraction=1.0))
    # someone else's progress never shows up
    service.write(conn, other.id, units[3].id, write(0, fraction=0.2))

    items = service.continue_items(conn, profile.id, 20, allowed=None)
    assert [i.work.id for i in items] == [w2.id, work.id]
    by = {i.work.id: i for i in items}
    assert by[work.id].state == "read" and by[work.id].next_unit_id == units[2].id
    assert by[w2.id].state == "partial" and by[w2.id].next_unit_id is None
    assert len(service.continue_items(conn, profile.id, 1, allowed=None)) == 1
    # a completed shelf entry hides the work
    conn.execute(
        "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at, completed_at) VALUES (?,?,?,?,?)",
        (profile.id, w2.id, "x", "x", "x"),
    )
    assert [i.work.id for i in service.continue_items(conn, profile.id, 20, allowed=None)] == [work.id]


def test_continue_applies_the_content_filter(conn: Any) -> None:
    profile = factories.make_profile(conn, name="F")
    rated = factories.make_work(conn, content_rating="erotica")
    unrated = factories.make_work(conn, content_rating=None)
    safe = factories.make_work(conn, content_rating="safe")
    for w in (rated, unrated, safe):
        u = factories.make_units(conn, factories.make_track(conn, w.id).id, 2)
        service.write(conn, profile.id, u[0].id, write(0, fraction=0.2))
    got = {
        i.work.id
        for i in service.continue_items(conn, profile.id, 20, allowed=frozenset({"safe", "suggestive"}))
    }
    assert got == {unrated.id, safe.id}
    assert len(service.continue_items(conn, profile.id, 20, allowed=None)) == 3


def test_the_place_inside_a_tall_page_is_kept_and_bounded(conn: Any, seeded: Any) -> None:
    """A page of a long strip can be many screens tall: the locator also says how far down it the reader is."""
    profile, _, _, units = seeded
    locator = {"type": "pages", "page_index": 1, "page_count": 3, "offset": 0.42}
    body = {"base_revision": 0, "locator": locator, "fraction": 0.47, "client_id": "c1"}
    service.write(conn, profile.id, units[0].id, ProgressWrite.model_validate(body))
    got = service.get(conn, profile.id, units[0].id).locator
    assert isinstance(got, PagesLocator) and got.offset == 0.42
    with pytest.raises(ValidationError):
        PagesLocator(type="pages", page_index=1, page_count=3, offset=1.5)


def test_continue_falls_back_to_the_visible_source_of_a_work(
    conn: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticks = iter(f"2026-01-01T00:00:{i:02d}.000Z" for i in range(60))
    monkeypatch.setattr(clock, "now_iso", lambda: next(ticks))
    profile = factories.make_profile(conn, name="H")
    w = factories.make_work(conn, title="Two sources")
    seen = factories.make_units(conn, factories.make_track(conn, w.id, source_id="fake").id, 2)
    gone = factories.make_units(conn, factories.make_track(conn, w.id, source_id="tapas").id, 2)
    service.write(conn, profile.id, seen[0].id, write(0, fraction=0.3))
    service.write(conn, profile.id, gone[0].id, write(0, fraction=0.5))  # newer, then its source was hidden
    items = service.continue_items(conn, profile.id, 20, allowed=None, hidden=frozenset({"tapas"}))
    assert [i.unit.id for i in items] == [seen[0].id]
