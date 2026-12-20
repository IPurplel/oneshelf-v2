"""Notification SQL (table ``notifications``; P4-5). Every statement names ``profile_id`` (ARCHITECTURE 5.4).

Reads apply the profile's content filter and hidden sources (ARCHITECTURE 4.5, O-8) in SQL: a notification of a
work the profile cannot see is neither listed nor counted, but its row stays. Writes do not commit; callers wrap
them in ``with transaction(conn):``. Nothing here touches reading_state (INV-22).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from oneshelf.core import clock
from oneshelf.library.catalog_read import rating_sql
from oneshelf.library.shelf_repo import hidden_sources_sql
from oneshelf.settings import defaults


@dataclass(frozen=True)
class NotificationRow:
    id: str
    work_id: str
    work_title: str
    track_id: str
    source_id: str
    language: str
    cover_url: str | None
    unit_ids: tuple[str, ...]
    unit_count: int
    created_at: str
    read: bool


def insert(
    conn: Any,
    profile_id: str,
    *,
    id: str,
    dedupe_key: str,
    work_id: str,
    track_id: str,
    batch_id: str | None,
    unit_ids: Sequence[str],
    unit_count: int,
    created_at: str,
) -> bool:
    """False when ``(profile_id, dedupe_key)`` already exists (the re-run of a batch)."""
    cur = conn.execute(
        "INSERT INTO notifications(profile_id, id, kind, dedupe_key, work_id, track_id, batch_id, unit_ids_json,"
        " unit_count, created_at) VALUES (?,?,'release',?,?,?,?,?,?,?)"
        " ON CONFLICT(profile_id, dedupe_key) DO NOTHING",
        (
            profile_id,
            id,
            dedupe_key,
            work_id,
            track_id,
            batch_id,
            json.dumps(list(unit_ids)),
            unit_count,
            created_at,
        ),
    )
    return bool(cur.rowcount == 1)


def _visible(allowed: frozenset[str] | None, hidden: frozenset[str]) -> tuple[str, list[Any]]:
    rating, rargs = rating_sql(allowed, "w")
    vis, vargs = hidden_sources_sql(hidden, "w")
    sql = f"{rating} AND {vis}"
    args = [*rargs, *vargs]
    if (
        hidden
    ):  # O-8: a release on a hidden track source stays out even when the work has another visible track
        sql += f" AND t.source_id NOT IN ({','.join('?' for _ in hidden)})"
        args += sorted(hidden)
    return sql, args


def page(
    conn: Any,
    profile_id: str,
    *,
    before: tuple[str, str] | None,
    limit: int,
    allowed: frozenset[str] | None,
    hidden: frozenset[str],
) -> list[NotificationRow]:
    """Newest first on ``(created_at, id)``. Returns up to ``limit + 1`` rows: the extra one tells the caller a
    next page exists."""
    vis, vargs = _visible(allowed, hidden)
    where = vis
    args: list[Any] = [profile_id, *vargs]
    if before is not None:
        where += " AND (n.created_at < ? OR (n.created_at = ? AND n.id < ?))"
        args += [before[0], before[0], before[1]]
    args.append(limit + 1)
    rows = conn.execute(
        "SELECT n.id, n.work_id, n.track_id, n.unit_ids_json, n.unit_count, n.created_at, n.read_at,"  # noqa: S608
        " w.title AS work_title, t.source_id, t.language, t.cover_url"
        " FROM notifications n JOIN works w ON w.id = n.work_id JOIN tracks t ON t.id = n.track_id"
        f" WHERE n.profile_id = ? AND {where} ORDER BY n.created_at DESC, n.id DESC LIMIT ?",
        args,
    ).fetchall()
    return [
        NotificationRow(
            id=r["id"],
            work_id=r["work_id"],
            work_title=r["work_title"],
            track_id=r["track_id"],
            source_id=r["source_id"],
            language=r["language"],
            cover_url=r["cover_url"],
            unit_ids=tuple(json.loads(r["unit_ids_json"])),
            unit_count=int(r["unit_count"]),
            created_at=r["created_at"],
            read=r["read_at"] is not None,
        )
        for r in rows
    ]


def unit_previews(conn: Any, ids: Sequence[str]) -> list[tuple[str, str | None, str | None]]:
    """``(unit_id, number, title)`` of the given units in reading order (the E65 preview)."""
    if not ids:
        return []
    marks = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT id, number, title FROM units WHERE id IN ({marks}) ORDER BY source_order, id",  # noqa: S608
        tuple(ids),
    ).fetchall()
    return [(r["id"], r["number"], r["title"]) for r in rows]


def mark_read_ids(conn: Any, profile_id: str, ids: Sequence[str], *, now: str) -> int:
    if not ids:
        return 0
    marks = ",".join("?" for _ in ids)
    cur = conn.execute(
        f"UPDATE notifications SET read_at = ? WHERE profile_id = ? AND read_at IS NULL AND id IN ({marks})",  # noqa: S608
        (now, profile_id, *ids),
    )
    return int(max(cur.rowcount, 0))


def mark_read_work(conn: Any, profile_id: str, work_id: str, *, now: str) -> int:
    cur = conn.execute(
        "UPDATE notifications SET read_at = ? WHERE profile_id = ? AND work_id = ? AND read_at IS NULL",
        (now, profile_id, work_id),
    )
    return int(max(cur.rowcount, 0))


def mark_read_all(conn: Any, profile_id: str, *, now: str) -> int:
    cur = conn.execute(
        "UPDATE notifications SET read_at = ? WHERE profile_id = ? AND read_at IS NULL", (now, profile_id)
    )
    return int(max(cur.rowcount, 0))


def unread_count(
    conn: Any, profile_id: str, *, allowed: frozenset[str] | None, hidden: frozenset[str]
) -> int:
    vis, vargs = _visible(allowed, hidden)
    r = conn.execute(
        "SELECT count(*) AS n FROM notifications n JOIN works w ON w.id = n.work_id"  # noqa: S608
        " JOIN tracks t ON t.id = n.track_id"
        f" WHERE n.profile_id = ? AND n.read_at IS NULL AND {vis}",
        (profile_id, *vargs),
    ).fetchone()
    return int(r["n"])


def unread_by_work(
    conn: Any, profile_id: str, *, allowed: frozenset[str] | None, hidden: frozenset[str]
) -> dict[str, int]:
    """work_id -> released units not yet read (sum of ``unit_count``), visible works only."""
    return {
        w: units for w, (_, units) in unread_summary(conn, profile_id, allowed=allowed, hidden=hidden).items()
    }


def unread_summary(
    conn: Any, profile_id: str, *, allowed: frozenset[str] | None, hidden: frozenset[str]
) -> dict[str, tuple[int, int]]:
    """work_id -> (unread notifications, unread units), visible works only: one grouped query (E67)."""
    vis, vargs = _visible(allowed, hidden)
    rows = conn.execute(
        "SELECT n.work_id, count(*) AS notes, sum(n.unit_count) AS units"  # noqa: S608
        " FROM notifications n JOIN works w ON w.id = n.work_id JOIN tracks t ON t.id = n.track_id"
        f" WHERE n.profile_id = ? AND n.read_at IS NULL AND {vis} GROUP BY n.work_id ORDER BY n.work_id",
        (profile_id, *vargs),
    ).fetchall()
    return {r["work_id"]: (int(r["notes"]), int(r["units"])) for r in rows}


def prune(conn: Any, profile_id: str, *, now: str) -> int:
    """DB-LIFE-003 (retention policy): drop notifications older than NOTIFICATIONS_KEEP_DAYS, then everything
    beyond the newest NOTIFICATIONS_KEEP_MAX of this profile."""
    cutoff = clock.to_iso(clock.from_iso(now) - timedelta(days=defaults.NOTIFICATIONS_KEEP_DAYS))
    removed = conn.execute(
        "DELETE FROM notifications WHERE profile_id = ? AND created_at < ?", (profile_id, cutoff)
    ).rowcount
    removed += conn.execute(
        "DELETE FROM notifications WHERE profile_id = ? AND id IN ("
        " SELECT id FROM notifications WHERE profile_id = ? ORDER BY created_at DESC, id DESC LIMIT -1 OFFSET ?)",
        (profile_id, profile_id, defaults.NOTIFICATIONS_KEEP_MAX),
    ).rowcount
    return int(max(removed, 0))
