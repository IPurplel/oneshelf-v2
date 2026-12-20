"""INV-1 suspicious catalogue (phase 4, P4-1): assess / record / the apply_catalog hook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import transaction
from oneshelf.library import catalog_read, catalog_trust, catalog_write
from oneshelf.settings import defaults
from oneshelf.sources.base import CatalogResult, UnitMeta, WorkMeta
from tests import factories

T0 = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)


def at(seconds: float = 0) -> str:
    return clock.to_iso(T0 + timedelta(seconds=seconds))


def u(key: str) -> UnitMeta:
    return UnitMeta(source_key=key, title=f"T{key}", number=key, availability="available")


def full(n: int) -> CatalogResult:
    return CatalogResult(tuple(u(str(i)) for i in range(1, n + 1)), complete=True)


def part(first: int, last: int) -> CatalogResult:
    return CatalogResult(tuple(u(str(i)) for i in range(first, last + 1)), complete=False, stopped_early=True)


@pytest.fixture
def track(conn: Any) -> str:
    factories.ensure_source(conn, "fake")
    meta = WorkMeta(source_key="w1", title="Dungeon", content_type="manga", content_rating="safe")
    with transaction(conn):
        w = catalog_write.insert_work(conn, meta)
        return catalog_write.insert_track(conn, w.id, "fake", meta, "en").id


def apply(conn: Any, tid: str, result: CatalogResult, when: float) -> None:
    with transaction(conn):
        catalog_write.apply_catalog(conn, tid, result, fetched_at=at(when))


def listed(conn: Any, tid: str) -> int:
    return sum(1 for x in catalog_read.list_units(conn, tid) if x.missing_since is None)


@pytest.fixture
def seeded(conn: Any, track: str) -> str:
    apply(conn, track, full(100), 0)
    return track


def test_small_loss_is_trusted(conn: Any, seeded: str) -> None:
    a = catalog_trust.assess(conn, seeded, full(96), fetched_at=at(10))
    assert a.verdict == "trusted"  # 4 of 100 lost
    apply(conn, seeded, full(96), 10)
    assert listed(conn, seeded) == 96
    assert catalog_trust.get_state(conn, seeded).state == "trusted"


def test_five_of_twenty_lost_is_below_the_fraction(conn: Any, track: str) -> None:
    apply(conn, track, full(20), 0)
    assert catalog_trust.assess(conn, track, full(15), fetched_at=at(10)).verdict == "trusted"


def test_collapse_holds_and_never_marks_missing(conn: Any, seeded: str) -> None:
    before = {x.source_key: x.source_order for x in catalog_read.list_units(conn, seeded)}
    apply(conn, seeded, full(3), 60)
    after = catalog_read.list_units(conn, seeded)
    assert len(after) == 100 and all(x.missing_since is None for x in after)
    assert {x.source_key: x.source_order for x in after} == before  # no renumbering
    st = catalog_trust.get_state(conn, seeded)
    assert (st.state, st.reason, st.lost_count, st.known_count) == ("suspicious", "collapse", 97, 100)
    assert st.suspicious_since == at(60)


def test_hold_appends_new_keys_after_the_highest_order(conn: Any, seeded: str) -> None:
    res = CatalogResult((u("1"), u("2"), u("new")), complete=True)
    apply(conn, seeded, res, 60)
    rows = {x.source_key: x for x in catalog_read.list_units(conn, seeded)}
    assert rows["new"].source_order == 100.0 and rows["new"].missing_since is None
    assert rows["50"].source_order == 49.0


def test_second_agreeing_check_too_soon_still_holds(conn: Any, seeded: str) -> None:
    apply(conn, seeded, full(3), 60)
    soon = defaults.CATALOG_SUSPICIOUS_CONFIRM_MIN_S - 1
    a = catalog_trust.assess(conn, seeded, full(3), fetched_at=at(60 + soon))
    assert (a.verdict, a.reason) == ("hold", "collapse")
    apply(conn, seeded, full(3), 60 + soon)
    assert listed(conn, seeded) == 100
    assert catalog_trust.get_state(conn, seeded).suspicious_since == at(60)  # clock not restarted


def test_second_agreeing_check_confirms_and_sets_rebased_at(conn: Any, seeded: str) -> None:
    apply(conn, seeded, full(3), 60)
    later = 60 + defaults.CATALOG_SUSPICIOUS_CONFIRM_MIN_S
    assert catalog_trust.assess(conn, seeded, full(3), fetched_at=at(later)).verdict == "confirm"
    apply(conn, seeded, full(3), later)
    assert listed(conn, seeded) == 3
    st = catalog_trust.get_state(conn, seeded)
    assert (st.state, st.reason, st.rebased_at, st.suspicious_since) == ("trusted", None, at(later), None)


def test_different_lost_set_restarts_the_clock(conn: Any, seeded: str) -> None:
    apply(conn, seeded, full(3), 60)
    other = CatalogResult(tuple(u(str(i)) for i in range(98, 101)), complete=True)
    later = 60 + defaults.CATALOG_SUSPICIOUS_CONFIRM_MIN_S + 5
    assert catalog_trust.assess(conn, seeded, other, fetched_at=at(later)).verdict == "hold"
    apply(conn, seeded, other, later)
    assert catalog_trust.get_state(conn, seeded).suspicious_since == at(later)
    assert listed(conn, seeded) == 100


def test_restore_after_hold_returns_to_trusted_without_changes(conn: Any, seeded: str) -> None:
    orders = {x.source_key: x.source_order for x in catalog_read.list_units(conn, seeded)}
    apply(conn, seeded, full(3), 60)
    apply(conn, seeded, full(100), 120)
    st = catalog_trust.get_state(conn, seeded)
    assert (st.state, st.reason, st.suspicious_since, st.rebased_at) == ("trusted", None, None, None)
    rows = catalog_read.list_units(conn, seeded)
    assert len(rows) == 100 and all(x.missing_since is None for x in rows)
    assert {x.source_key: x.source_order for x in rows} == orders


def test_disjoint_first_page_is_suspicious(conn: Any, seeded: str) -> None:
    res = CatalogResult(tuple(u(f"x{i}") for i in range(5)), complete=False, stopped_early=True)
    a = catalog_trust.assess(conn, seeded, res, fetched_at=at(60))
    assert (a.verdict, a.reason) == ("hold", "disjoint")
    apply(conn, seeded, res, 60)
    assert catalog_trust.get_state(conn, seeded).reason == "disjoint"
    assert listed(conn, seeded) == 105


def test_disjoint_with_few_known_units_is_trusted(conn: Any, track: str) -> None:
    apply(conn, track, full(4), 0)
    res = CatalogResult((u("x1"),), complete=False, stopped_early=True)
    assert catalog_trust.assess(conn, track, res, fetched_at=at(60)).verdict == "trusted"


def test_partial_page_sharing_a_key_is_trusted(conn: Any, seeded: str) -> None:
    res = part(95, 105)
    assert catalog_trust.assess(conn, seeded, res, fetched_at=at(60)).verdict == "trusted"
    apply(conn, seeded, res, 60)
    assert catalog_trust.get_state(conn, seeded).state == "trusted"


def test_record_writes_nothing_when_unchanged(conn: Any, seeded: str) -> None:
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    trusted = catalog_trust.Assessment("trusted")
    with transaction(conn):
        catalog_trust.record(conn, seeded, trusted, fetched_at=at(10))
    writes = [s for s in statements if s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
    assert writes == []
    # also after a confirmed rebase: a further trusted result changes nothing
    apply(conn, seeded, full(3), 60)
    apply(conn, seeded, full(3), 60 + defaults.CATALOG_SUSPICIOUS_CONFIRM_MIN_S)
    statements.clear()
    with transaction(conn):
        catalog_trust.record(conn, seeded, trusted, fetched_at=at(99999))
    assert [s for s in statements if s.lstrip().upper().startswith(("INSERT", "UPDATE"))] == []
    conn.set_trace_callback(None)


def test_partial_result_does_not_clear_a_collapse_hold(conn: Any, seeded: str) -> None:
    apply(conn, seeded, full(3), 60)
    apply(conn, seeded, part(1, 5), 120)  # shares keys with the stored list: trusted, but not complete
    st = catalog_trust.get_state(conn, seeded)
    assert (st.state, st.reason, st.suspicious_since) == ("suspicious", "collapse", at(60))
    apply(conn, seeded, full(100), 180)  # a complete, healthy listing does clear it
    assert catalog_trust.get_state(conn, seeded).state == "trusted"


def test_disjoint_page_does_not_replace_a_collapse_hold(conn: Any, seeded: str) -> None:
    apply(conn, seeded, full(3), 60)
    res = CatalogResult(tuple(u(f"x{i}") for i in range(5)), complete=False, stopped_early=True)
    apply(conn, seeded, res, 120)
    st = catalog_trust.get_state(conn, seeded)
    assert (st.state, st.reason, st.suspicious_since) == ("suspicious", "collapse", at(60))
