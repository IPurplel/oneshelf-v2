"""watch_repo (P4-0 contract, then P4-3): shared per-track check state and release batches."""

from __future__ import annotations

import sqlite3

import pytest

from oneshelf.follows import follows_repo, watch_repo
from tests import factories

T0 = "2026-01-01T00:00:00.000Z"
T1 = "2026-01-01T12:00:00.000Z"
T2 = "2026-01-02T00:00:00.000Z"


@pytest.fixture
def track(db: sqlite3.Connection) -> tuple[str, str]:
    work = factories.make_work(db)
    t = factories.make_track(db, work.id)
    return work.id, t.id


def test_ensure_creates_once_and_keeps_existing_state(db: sqlite3.Connection, track: tuple[str, str]) -> None:
    _, tid = track
    row = watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T1, now=T0)
    assert (row.baseline_at, row.next_check_at, row.failures, row.last_result) == (T0, T1, 0, None)
    again = watch_repo.ensure(db, tid, baseline_at=None, next_check_at=T2, now=T1)
    assert again == row


def test_due_lists_only_tracks_with_an_active_follower(
    db: sqlite3.Connection, track: tuple[str, str]
) -> None:
    wid, tid = track
    p = factories.make_profile(db, name="A")
    watch_repo.ensure(db, tid, baseline_at=None, next_check_at=T1, now=T0)
    assert watch_repo.due(db, now=T2, limit=10) == []
    follows_repo.upsert(db, p.id, tid, wid, notify=True, download_new=False, now=T0)
    due = watch_repo.due(db, now=T2, limit=10)
    assert [(d.track_id, d.source_id) for d in due] == [(tid, "fake")]
    assert watch_repo.due(db, now=T0, limit=10) == []  # not yet due


def test_record_check_and_baseline(db: sqlite3.Connection, track: tuple[str, str]) -> None:
    _, tid = track
    watch_repo.ensure(db, tid, baseline_at=None, next_check_at=T1, now=T0)
    watch_repo.record_check(
        db,
        tid,
        result="error",
        error_code="SOURCE_UNAVAILABLE",
        next_check_at=T2,
        failures=1,
        full=False,
        now=T1,
    )
    row = watch_repo.get(db, tid)
    assert row is not None
    assert (row.last_result, row.last_error_code, row.failures, row.last_check_at, row.last_full_at) == (
        "error",
        "SOURCE_UNAVAILABLE",
        1,
        T1,
        None,
    )
    watch_repo.record_check(
        db, tid, result="ok", error_code=None, next_check_at=T2, failures=0, full=True, now=T2
    )
    watch_repo.set_baseline(db, tid, T2, now=T2)
    row = watch_repo.get(db, tid)
    assert row is not None and (row.baseline_at, row.last_full_at, row.failures) == (T2, T2, 0)


def test_insert_batch_releases_each_unit_once(db: sqlite3.Connection, track: tuple[str, str]) -> None:
    _, tid = track
    units = factories.make_units(db, tid, 3)
    first = watch_repo.insert_batch(db, tid, [u.id for u in units[:2]], detected_at=T1)
    assert first is not None and first.unit_ids == (units[0].id, units[1].id)
    second = watch_repo.insert_batch(db, tid, [units[1].id, units[2].id], detected_at=T2)
    assert second is not None and second.unit_ids == (units[2].id,)  # u1 was already released
    assert watch_repo.insert_batch(db, tid, [units[0].id], detected_at=T2) is None
    assert watch_repo.released_unit_ids(db, tid) == {u.id for u in units}
