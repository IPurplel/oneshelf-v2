"""Shared per-track check state (``track_watch``) and release batches (``release_batches``, ``release_units``).

P4-0 contract; owned by P4-3 afterwards (keep these signatures). Writes do not commit; callers wrap them in
``with transaction(conn):`` (detection runs inside one BEGIN IMMEDIATE so no catalogue write interleaves).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from oneshelf.core.ids import new_id
from oneshelf.follows.types import DueTrack, ReleaseBatch, WatchRow

_COLS = (
    "track_id, baseline_at, last_check_at, last_full_at, next_check_at, last_result, last_error_code, failures,"
    " updated_at"
)


def _row(r: Any) -> WatchRow:
    return WatchRow(
        track_id=r["track_id"],
        baseline_at=r["baseline_at"],
        last_check_at=r["last_check_at"],
        last_full_at=r["last_full_at"],
        next_check_at=r["next_check_at"],
        last_result=r["last_result"],
        last_error_code=r["last_error_code"],
        failures=int(r["failures"]),
        updated_at=r["updated_at"],
    )


def get(conn: Any, track_id: str) -> WatchRow | None:
    r = conn.execute(f"SELECT {_COLS} FROM track_watch WHERE track_id = ?", (track_id,)).fetchone()  # noqa: S608
    return _row(r) if r is not None else None


def get_many(conn: Any, track_ids: Sequence[str]) -> dict[str, WatchRow]:
    marks = ",".join("?" for _ in track_ids)
    rows = conn.execute(f"SELECT {_COLS} FROM track_watch WHERE track_id IN ({marks})", tuple(track_ids))  # noqa: S608
    return {r["track_id"]: _row(r) for r in rows}


def ensure(conn: Any, track_id: str, *, baseline_at: str | None, next_check_at: str, now: str) -> WatchRow:
    """Create the watch on a track's first follow; an existing watch is returned unchanged."""
    conn.execute(
        "INSERT INTO track_watch(track_id, baseline_at, next_check_at, updated_at) VALUES (?,?,?,?)"
        " ON CONFLICT(track_id) DO NOTHING",
        (track_id, baseline_at, next_check_at, now),
    )
    row = get(conn, track_id)
    assert row is not None  # noqa: S101
    return row


def due(conn: Any, *, now: str, limit: int) -> list[DueTrack]:
    """Watches due at ``now`` with at least one active follower, oldest due first."""
    rows = conn.execute(
        "SELECT w.track_id, t.source_id, w.next_check_at, w.baseline_at, w.last_full_at, w.failures"
        " FROM track_watch w JOIN tracks t ON t.id = w.track_id"
        " WHERE w.next_check_at <= ?"
        " AND EXISTS (SELECT 1 FROM follows f WHERE f.track_id = w.track_id AND f.removed_at IS NULL"
        " AND f.profile_id IS NOT NULL)"
        " ORDER BY w.next_check_at, w.track_id LIMIT ?",
        (now, limit),
    ).fetchall()
    return [
        DueTrack(
            track_id=r["track_id"],
            source_id=r["source_id"],
            next_check_at=r["next_check_at"],
            baseline_at=r["baseline_at"],
            last_full_at=r["last_full_at"],
            failures=int(r["failures"]),
        )
        for r in rows
    ]


def record_check(
    conn: Any,
    track_id: str,
    *,
    result: str,
    error_code: str | None,
    next_check_at: str,
    failures: int,
    full: bool,
    now: str,
) -> None:
    conn.execute(
        "UPDATE track_watch SET last_result = ?, last_error_code = ?, next_check_at = ?, failures = ?,"
        " last_check_at = ?, last_full_at = CASE WHEN ? THEN ? ELSE last_full_at END, updated_at = ?"
        " WHERE track_id = ?",
        (result, error_code, next_check_at, failures, now, int(full), now, now, track_id),
    )


def set_next_check(conn: Any, track_id: str, next_check_at: str, *, now: str) -> None:
    conn.execute(
        "UPDATE track_watch SET next_check_at = ?, updated_at = ? WHERE track_id = ?",
        (next_check_at, now, track_id),
    )


def set_baseline(conn: Any, track_id: str, baseline_at: str, *, now: str) -> None:
    conn.execute(
        "UPDATE track_watch SET baseline_at = ?, updated_at = ? WHERE track_id = ?",
        (baseline_at, now, track_id),
    )


def released_unit_ids(conn: Any, track_id: str) -> set[str]:
    rows = conn.execute("SELECT unit_id FROM release_units WHERE track_id = ?", (track_id,)).fetchall()
    return {r["unit_id"] for r in rows}


def insert_batch(
    conn: Any, track_id: str, unit_ids: Sequence[str], *, detected_at: str
) -> ReleaseBatch | None:
    """Release the given units (reading order kept); units released before are skipped. None if nothing is left."""
    already = released_unit_ids(conn, track_id)
    fresh = tuple(dict.fromkeys(u for u in unit_ids if u not in already))
    if not fresh:
        return None
    batch_id = new_id()
    conn.execute(
        "INSERT INTO release_batches(id, track_id, detected_at, unit_count) VALUES (?,?,?,?)",
        (batch_id, track_id, detected_at, len(fresh)),
    )
    conn.executemany(
        "INSERT INTO release_units(unit_id, batch_id, track_id) VALUES (?,?,?)",
        [(u, batch_id, track_id) for u in fresh],
    )
    return ReleaseBatch(id=batch_id, track_id=track_id, detected_at=detected_at, unit_ids=fresh)


def drop_orphans(conn: Any) -> int:
    """Watches of tracks nobody follows any more (sweep)."""
    cur = conn.execute(
        "DELETE FROM track_watch WHERE NOT EXISTS (SELECT 1 FROM follows f WHERE f.track_id = track_watch.track_id"
        " AND f.profile_id IS NOT NULL)"
    )
    return max(cur.rowcount, 0)


def candidate_units(conn: Any, track_id: str, baseline_at: str) -> list[str]:
    """Units first seen after ``baseline_at``, still listed, never released, in reading order."""
    rows = conn.execute(
        "SELECT u.id FROM units u WHERE u.track_id = ? AND u.first_seen_at > ? AND u.missing_since IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM release_units r WHERE r.unit_id = u.id)"
        " ORDER BY u.source_order, u.id",
        (track_id, baseline_at),
    ).fetchall()
    return [r["id"] for r in rows]
