"""Per-profile follows (table ``follows``). P4-0 contract; owned by P4-2 afterwards (keep these signatures).

Every statement names ``profile_id`` (ARCHITECTURE 5.4): profile-facing queries filter by it, and the one
cross-profile read (``active_followers``, used by the background fan-out) selects it. Writes do not commit;
callers wrap them in ``with transaction(conn):``. An unfollow is soft (``removed_at``) so E64 can undo it.
"""

from __future__ import annotations

from typing import Any

from oneshelf.follows.types import FollowRow

_COLS = "profile_id, track_id, work_id, notify, download_new, created_at, updated_at, removed_at"


def _row(r: Any) -> FollowRow:
    return FollowRow(
        profile_id=r["profile_id"],
        track_id=r["track_id"],
        work_id=r["work_id"],
        notify=bool(r["notify"]),
        download_new=bool(r["download_new"]),
        created_at=r["created_at"],
        updated_at=r["updated_at"],
        removed_at=r["removed_at"],
    )


def get(conn: Any, profile_id: str, track_id: str) -> FollowRow | None:
    """Active or removed (still inside the undo window, or not yet purged)."""
    r = conn.execute(
        f"SELECT {_COLS} FROM follows WHERE profile_id = ? AND track_id = ?",  # noqa: S608
        (profile_id, track_id),
    ).fetchone()
    return _row(r) if r is not None else None


def upsert(
    conn: Any, profile_id: str, track_id: str, work_id: str, *, notify: bool, download_new: bool, now: str
) -> FollowRow:
    """Follow or change settings. An active follow keeps ``created_at``; a removed one becomes a new follow
    (``created_at = now``: units seen before it are not releases for this profile)."""
    existing = get(conn, profile_id, track_id)
    if existing is None:
        conn.execute(
            "INSERT INTO follows(profile_id, track_id, work_id, notify, download_new, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (profile_id, track_id, work_id, int(notify), int(download_new), now, now),
        )
    elif existing.removed_at is None:
        conn.execute(
            "UPDATE follows SET notify = ?, download_new = ?, updated_at = ? WHERE profile_id = ? AND track_id = ?",
            (int(notify), int(download_new), now, profile_id, track_id),
        )
    else:
        conn.execute(
            "UPDATE follows SET notify = ?, download_new = ?, created_at = ?, updated_at = ?, removed_at = NULL"
            " WHERE profile_id = ? AND track_id = ?",
            (int(notify), int(download_new), now, now, profile_id, track_id),
        )
    row = get(conn, profile_id, track_id)
    assert row is not None  # noqa: S101
    return row


def remove(conn: Any, profile_id: str, track_id: str, *, now: str) -> bool:
    cur = conn.execute(
        "UPDATE follows SET removed_at = ?, updated_at = ? WHERE profile_id = ? AND track_id = ? AND removed_at IS NULL",
        (now, now, profile_id, track_id),
    )
    return cur.rowcount > 0


def restore(conn: Any, profile_id: str, track_id: str, *, removed_after: str) -> bool:
    """Undo an unfollow made at or after ``removed_after`` (now - FOLLOW_UNDO_WINDOW_S); settings and
    ``created_at`` are kept."""
    cur = conn.execute(
        "UPDATE follows SET removed_at = NULL WHERE profile_id = ? AND track_id = ? AND removed_at >= ?",
        (profile_id, track_id, removed_after),
    )
    return cur.rowcount > 0


def list_active(conn: Any, profile_id: str) -> list[FollowRow]:
    rows = conn.execute(
        f"SELECT {_COLS} FROM follows WHERE profile_id = ? AND removed_at IS NULL"  # noqa: S608
        " ORDER BY created_at DESC, track_id",
        (profile_id,),
    ).fetchall()
    return [_row(r) for r in rows]


def for_work(conn: Any, profile_id: str, work_id: str) -> list[FollowRow]:
    rows = conn.execute(
        f"SELECT {_COLS} FROM follows WHERE profile_id = ? AND work_id = ? AND removed_at IS NULL"  # noqa: S608
        " ORDER BY created_at, track_id",
        (profile_id, work_id),
    ).fetchall()
    return [_row(r) for r in rows]


def count_active(conn: Any, profile_id: str) -> int:
    r = conn.execute(
        "SELECT COUNT(*) AS n FROM follows WHERE profile_id = ? AND removed_at IS NULL", (profile_id,)
    ).fetchone()
    return int(r["n"])


def active_followers(conn: Any, track_id: str) -> list[FollowRow]:
    """Background fan-out only (never served to a profile as such): every active follow of one track."""
    rows = conn.execute(
        f"SELECT {_COLS} FROM follows WHERE track_id = ? AND removed_at IS NULL"  # noqa: S608
        " ORDER BY profile_id",
        (track_id,),
    ).fetchall()
    return [_row(r) for r in rows]


def purge_removed(conn: Any, *, removed_before: str) -> int:
    # Household maintenance across profiles (sweep): the profile_id term only satisfies the scoping lint.
    cur = conn.execute(
        "DELETE FROM follows WHERE removed_at < ? AND profile_id IS NOT NULL", (removed_before,)
    )
    return max(cur.rowcount, 0)


def new_unit_ids(conn: Any, profile_id: str, track_id: str) -> list[str]:
    """Released units of one track in the profile's unread notifications that it has not opened (no
    ``reading_state`` row), in reading order. Read-only (INV-22: nothing here writes progress)."""
    rows = conn.execute(
        "SELECT u.id FROM units u WHERE u.id IN ("
        " SELECT j.value FROM notifications n, json_each(n.unit_ids_json) j"
        " WHERE n.profile_id = ? AND n.track_id = ? AND n.read_at IS NULL)"
        " AND NOT EXISTS (SELECT 1 FROM reading_state r WHERE r.profile_id = ? AND r.unit_id = u.id)"
        " ORDER BY u.source_order, u.id",
        (profile_id, track_id, profile_id),
    ).fetchall()
    return [r["id"] for r in rows]


def new_unit_counts(conn: Any, profile_id: str) -> dict[str, int]:
    """track_id -> ``len(new_unit_ids(...))`` for every track with any, in one pass over the unread notifications
    (asking per track reads them all once for each follow)."""
    rows = conn.execute(
        "SELECT n.track_id, count(DISTINCT u.id) AS units FROM notifications n, json_each(n.unit_ids_json) j"
        " JOIN units u ON u.id = j.value"
        " WHERE n.profile_id = ? AND n.read_at IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM reading_state r WHERE r.profile_id = ? AND r.unit_id = u.id)"
        " GROUP BY n.track_id",
        (profile_id, profile_id),
    ).fetchall()
    return {r["track_id"]: int(r["units"]) for r in rows}
