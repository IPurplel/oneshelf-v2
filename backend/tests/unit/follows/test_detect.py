"""Release detection against a baseline (P4-3)."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from oneshelf.db.connection import connect, transaction
from oneshelf.follows import watch_repo
from oneshelf.follows.detect import detect
from tests import factories

T0 = "2026-01-01T00:00:00.000Z"
T1 = "2026-01-02T00:00:00.000Z"
T2 = "2026-01-03T00:00:00.000Z"
T3 = "2026-01-04T00:00:00.000Z"


def _add_unit(
    conn: sqlite3.Connection, track_id: str, key: str, *, order: float, seen: str, number: str | None = "1"
) -> str:
    uid = f"unit-{key}"
    conn.execute(
        "INSERT INTO units(id,track_id,source_key,title,number,source_order,first_seen_at,last_seen_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (uid, track_id, key, key, number, order, seen, seen),
    )
    return uid


@pytest.fixture
def tid(db: sqlite3.Connection) -> str:
    work = factories.make_work(db)
    return factories.make_track(db, work.id).id


def _run(conn: sqlite3.Connection, track_id: str, now: str):  # type: ignore[no-untyped-def]
    with transaction(conn):
        return detect(conn, track_id, now_iso=now)


def test_no_watch_row_is_skipped(db: sqlite3.Connection, tid: str) -> None:
    assert _run(db, tid, T0).state == "none"
    assert watch_repo.get(db, tid) is None


def test_first_check_sets_baseline_and_releases_nothing(db: sqlite3.Connection, tid: str) -> None:
    _add_unit(db, tid, "a", order=1, seen=T0)
    watch_repo.ensure(db, tid, baseline_at=None, next_check_at=T0, now=T0)
    res = _run(db, tid, T1)
    assert (res.state, res.batch) == ("baseline", None)
    row = watch_repo.get(db, tid)
    assert row is not None and row.baseline_at == T1
    assert watch_repo.released_unit_ids(db, tid) == set()


def test_new_units_after_baseline_are_released_once(db: sqlite3.Connection, tid: str) -> None:
    watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T0, now=T0)
    a = _add_unit(db, tid, "a", order=1, seen=T1)
    b = _add_unit(db, tid, "b", order=2, seen=T1)
    res = _run(db, tid, T2)
    assert res.state == "new" and res.batch is not None
    assert res.batch.unit_ids == (a, b)
    assert _run(db, tid, T3).state == "none"
    assert db.execute("SELECT COUNT(*) FROM release_batches").fetchone()[0] == 1


def test_units_seen_before_baseline_are_never_released(db: sqlite3.Connection, tid: str) -> None:
    _add_unit(db, tid, "old", order=1, seen=T0)
    watch_repo.ensure(db, tid, baseline_at=T1, next_check_at=T1, now=T1)
    assert _run(db, tid, T2).state == "none"


def test_missing_units_are_not_released(db: sqlite3.Connection, tid: str) -> None:
    watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T0, now=T0)
    u = _add_unit(db, tid, "a", order=1, seen=T1)
    db.execute("UPDATE units SET missing_since = ? WHERE id = ?", (T1, u))
    assert _run(db, tid, T2).state == "none"


def _suspicious(db: sqlite3.Connection, tid: str) -> None:
    db.execute(
        "INSERT INTO catalog_trust(track_id,state,reason,lost_count,known_count,suspicious_since,updated_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (tid, "suspicious", "collapse", 3, 10, T1, T1),
    )


def test_suspicious_releases_nothing_and_keeps_baseline(db: sqlite3.Connection, tid: str) -> None:
    watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T0, now=T0)
    _add_unit(db, tid, "a", order=1, seen=T1)
    _suspicious(db, tid)
    res = _run(db, tid, T2)
    assert (res.state, res.batch) == ("suspicious", None)
    row = watch_repo.get(db, tid)
    assert row is not None and row.baseline_at == T0
    assert watch_repo.released_unit_ids(db, tid) == set()


def test_confirmed_rebase_is_absorbed_silently(db: sqlite3.Connection, tid: str) -> None:
    watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T0, now=T0)
    for i in range(120):  # every chapter re-keyed: all look "first seen" after the baseline
        _add_unit(db, tid, f"new-{i}", order=i, seen=T1)
    _suspicious(db, tid)
    assert _run(db, tid, T1).state == "suspicious"
    db.execute(
        "UPDATE catalog_trust SET state='trusted', reason=NULL, rebased_at=?, updated_at=? WHERE track_id=?",
        (T2, T2, tid),
    )
    res = _run(db, tid, T3)
    assert (res.state, res.batch) == ("absorbed", None)
    row = watch_repo.get(db, tid)
    assert row is not None and row.baseline_at == T3
    assert watch_repo.released_unit_ids(db, tid) == set()
    assert _run(db, tid, T3).state == "none"  # absorbed once: the rebase no longer applies


def test_lower_or_unnumbered_new_units_are_released(db: sqlite3.Connection, tid: str) -> None:
    _add_unit(db, tid, "c10", order=10, seen=T0, number="10")
    watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T0, now=T0)
    a = _add_unit(db, tid, "c5", order=5, seen=T1, number="5")
    b = _add_unit(db, tid, "extra", order=11, seen=T1, number=None)
    c = _add_unit(db, tid, "c10.5", order=10.5, seen=T1, number="10.5")
    res = _run(db, tid, T2)
    assert res.batch is not None and res.batch.unit_ids == (a, c, b)  # source order


def test_reappearing_unit_is_not_released_again(db: sqlite3.Connection, tid: str) -> None:
    watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T0, now=T0)
    u = _add_unit(db, tid, "a", order=1, seen=T1)
    assert _run(db, tid, T2).state == "new"
    db.execute("UPDATE units SET missing_since = ? WHERE id = ?", (T2, u))
    assert _run(db, tid, T2).state == "none"
    db.execute("UPDATE units SET missing_since = NULL WHERE id = ?", (u,))
    assert _run(db, tid, T3).state == "none"
    assert db.execute("SELECT COUNT(*) FROM release_units").fetchone()[0] == 1


def test_concurrent_detection_releases_once(db: sqlite3.Connection, tid: str, tmp_path: Path) -> None:
    watch_repo.ensure(db, tid, baseline_at=T0, next_check_at=T0, now=T0)
    _add_unit(db, tid, "a", order=1, seen=T1)
    _add_unit(db, tid, "b", order=2, seen=T1)
    path = Path(db.execute("PRAGMA database_list").fetchone()["file"])
    results: list[str] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        c = connect(path)
        try:
            barrier.wait()
            with transaction(c):
                results.append(detect(c, tid, now_iso=T2).state)
        except BaseException as e:  # noqa: BLE001
            errors.append(e)
        finally:
            c.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert sorted(results) == ["new", "none"]
    assert db.execute("SELECT COUNT(*) FROM release_batches").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM release_units").fetchone()[0] == 2
