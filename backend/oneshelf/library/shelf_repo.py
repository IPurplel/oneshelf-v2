"""Shelf SQL. Every statement on a per-profile table filters by profile_id (ARCHITECTURE 5.4).

Writes do not commit; callers wrap them in ``with transaction(conn):``. Works rated outside the caller's content
filter are hidden from the list, never deleted (ARCHITECTURE 4.5).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from oneshelf.core.text import normalize_key
from oneshelf.library.catalog_read import cover_id_for, rating_sql

View = Literal["all", "reading", "completed", "favorites"]
Sort = Literal["recent", "title", "added"]


@dataclass(frozen=True)
class EntryRow:
    work_id: str
    added_at: str
    updated_at: str
    is_favorite: bool
    completed_at: str | None


@dataclass(frozen=True)
class ShelfRow:
    entry: EntryRow
    title: str
    content_type: str
    creator: str | None
    cover_id: str | None
    last_unit_id: str | None
    last_read_at: str | None
    read_units: int
    total_units: int


def hidden_sources_sql(hidden: frozenset[str], alias: str = "w") -> tuple[str, list[str]]:
    """O-8: a work is hidden from a profile when every one of its tracks is on a source the owner hid for it
    (a work that is still reachable through another source stays). Used by shelf and "Continue reading"."""
    if not hidden:
        return "1=1", []
    marks = ",".join("?" for _ in hidden)
    # alias is a fixed literal at every call site; the source ids are bound parameters
    sql = (
        f"(EXISTS (SELECT 1 FROM tracks ht WHERE ht.work_id = {alias}.id AND ht.source_id NOT IN ({marks}))"  # noqa: S608
        f" OR NOT EXISTS (SELECT 1 FROM tracks hv WHERE hv.work_id = {alias}.id))"
    )
    return sql, sorted(hidden)


def _entry(r: Any) -> EntryRow:
    return EntryRow(r["work_id"], r["added_at"], r["updated_at"], bool(r["is_favorite"]), r["completed_at"])


def work_exists(conn: Any, work_id: str) -> bool:
    return conn.execute("SELECT 1 FROM works WHERE id = ?", (work_id,)).fetchone() is not None


def work_visible(conn: Any, work_id: str, hidden: frozenset[str]) -> bool:
    """False when every track of the work is on a hidden source (the work does not exist for the profile)."""
    cond, args = hidden_sources_sql(hidden, "w")
    return (
        conn.execute(f"SELECT 1 FROM works w WHERE w.id = ? AND {cond}", (work_id, *args)).fetchone()  # noqa: S608
        is not None
    )


def visible_work_ids(conn: Any, work_ids: list[str], vis_sql: str, vis_args: list[Any]) -> set[str]:
    """Those of ``work_ids`` passing a visibility fragment over ``works w`` (``organise.visibility``)."""
    marks = ",".join("?" for _ in work_ids)
    sql = f"SELECT w.id FROM works w WHERE w.id IN ({marks}) AND {vis_sql}"  # noqa: S608
    rows = conn.execute(sql, (*work_ids, *vis_args))
    return {r["id"] for r in rows}


def work_rating(conn: Any, work_id: str) -> tuple[bool, str | None]:
    """(exists, content_rating)."""
    r = conn.execute("SELECT content_rating FROM works WHERE id = ?", (work_id,)).fetchone()
    return (False, None) if r is None else (True, r["content_rating"])


def get_entry(conn: Any, profile_id: str, work_id: str) -> EntryRow | None:
    r = conn.execute(
        "SELECT work_id, added_at, updated_at, is_favorite, completed_at FROM shelf_entries"
        " WHERE profile_id = ? AND work_id = ?",
        (profile_id, work_id),
    ).fetchone()
    return None if r is None else _entry(r)


def add_entry(conn: Any, profile_id: str, work_id: str, now: str) -> bool:
    """Idempotent insert; True when a row was created."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
        (profile_id, work_id, now, now),
    )
    return bool(cur.rowcount)


def update_entry(
    conn: Any, profile_id: str, work_id: str, now: str, *, is_favorite: bool | None, completed: bool | None
) -> EntryRow | None:
    """None when the work is not on this profile's shelf. completed_at keeps an existing value on True."""
    sets: list[str] = ["updated_at = ?"]
    args: list[Any] = [now]
    if is_favorite is not None:
        sets.append("is_favorite = ?")
        args.append(1 if is_favorite else 0)
    if completed is True:
        sets.append("completed_at = COALESCE(completed_at, ?)")
        args.append(now)
    elif completed is False:
        sets.append("completed_at = NULL")
    cur = conn.execute(
        f"UPDATE shelf_entries SET {', '.join(sets)} WHERE profile_id = ? AND work_id = ?",  # noqa: S608  (fixed fragments)
        (*args, profile_id, work_id),
    )
    return get_entry(conn, profile_id, work_id) if cur.rowcount else None


def remove_entry(conn: Any, profile_id: str, work_id: str) -> None:
    """Progress (reading_state) is untouched (INV-10)."""
    conn.execute("DELETE FROM shelf_entries WHERE profile_id = ? AND work_id = ?", (profile_id, work_id))


def _like(q: str) -> str:
    key = normalize_key(q)
    return "%" + key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" if key else ""


# Without the hint SQLite (no ANALYZE statistics) counts a work's read units through the primary key, i.e. by reading
# every row of the profile once per work: most of a second for a shelf of a few hundred works.
PROGRESS_BY_WORK = "reading_state rs INDEXED BY reading_state_work"


_LAST_READ = (  # here and below: a unit marked unread is not reading activity
    f"(SELECT MAX(rs.updated_at) FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = e.profile_id AND rs.work_id = w.id"  # noqa: S608  (fixed literal)
    " AND rs.state <> 'unread')"
)
_VIEW_SQL: dict[str, str] = {
    "all": "1=1",
    "reading": (
        f"(e.completed_at IS NULL AND EXISTS (SELECT 1 FROM {PROGRESS_BY_WORK}"  # noqa: S608  (fixed literal)
        " WHERE rs.profile_id = e.profile_id AND rs.work_id = w.id AND rs.state <> 'unread'))"
    ),
    "completed": "e.completed_at IS NOT NULL",
    "favorites": "e.is_favorite = 1",
}
_ORDER: dict[str, str] = {
    "recent": "MAX(e.updated_at, COALESCE(last_read_at, e.updated_at)) DESC, w.id",
    "title": "COALESCE(c.title_key, w.search_key) ASC, w.id",
    "added": "e.added_at DESC, w.id",
}


def list_shelf(
    conn: Any,
    profile_id: str,
    *,
    view: View,
    q: str,
    sort: Sort,
    allowed: frozenset[str] | None,
    hidden: frozenset[str] = frozenset(),
    limit: int | None = None,
) -> list[ShelfRow]:
    rating, rating_args = rating_sql(allowed, "w")
    visible, visible_args = hidden_sources_sql(hidden, "w")
    where = ["e.profile_id = ?", rating, visible, _VIEW_SQL[view]]
    args: list[Any] = [profile_id, *rating_args, *visible_args]
    like = _like(q)
    if like:
        where.append("COALESCE(c.title_key, w.search_key) LIKE ? ESCAPE '\\'")
        args.append(like)
    sql = (
        "SELECT e.work_id, e.added_at, e.updated_at, e.is_favorite, e.completed_at,"  # noqa: S608
        " COALESCE(c.title, w.title) AS title, COALESCE(c.content_type, w.content_type) AS content_type, w.creator,"
        f" {_LAST_READ} AS last_read_at,"
        f" (SELECT rs.unit_id FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = e.profile_id AND rs.work_id = w.id"
        "  AND rs.state <> 'unread' ORDER BY rs.updated_at DESC, rs.unit_id LIMIT 1) AS last_unit_id,"
        f" (SELECT count(*) FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = e.profile_id AND rs.work_id = w.id"
        "  AND rs.state = 'read') AS read_units,"
        " (SELECT count(*) FROM units u JOIN tracks t ON t.id = u.track_id WHERE t.work_id = w.id"
        "  AND u.missing_since IS NULL AND u.availability <> 'unavailable') AS total_units,"
        " (SELECT t.source_id FROM tracks t WHERE t.work_id = w.id AND t.cover_url IS NOT NULL"
        "  ORDER BY t.created_at, t.id LIMIT 1) AS cover_source,"
        " (SELECT t.cover_url FROM tracks t WHERE t.work_id = w.id AND t.cover_url IS NOT NULL"
        "  ORDER BY t.created_at, t.id LIMIT 1) AS cover_url"
        " FROM shelf_entries e JOIN works w ON w.id = e.work_id"
        " LEFT JOIN work_corrections c ON c.profile_id = e.profile_id AND c.work_id = w.id"  # E96 overlay
        f" WHERE {' AND '.join(where)} ORDER BY {_ORDER[sort]} LIMIT ?"
    )
    args.append(-1 if limit is None else limit)
    rows = conn.execute(sql, args).fetchall()
    return [
        ShelfRow(
            entry=_entry(r),
            title=r["title"],
            content_type=r["content_type"],
            creator=r["creator"],
            cover_id=cover_id_for(r["cover_source"], r["cover_url"]) if r["cover_url"] else None,
            last_unit_id=r["last_unit_id"],
            last_read_at=r["last_read_at"],
            read_units=int(r["read_units"]),
            total_units=int(r["total_units"]),
        )
        for r in rows
    ]
