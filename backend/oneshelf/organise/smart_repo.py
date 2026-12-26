"""smart_shelves SQL and the smart-shelf candidate queries (P5-6). Per-profile tables: every statement names profile_id.

Writes do not commit; callers wrap them in ``with transaction(conn):``. The candidate query is assembled only from the
fixed fragments below; user input (ids, text) reaches SQL solely as bound parameters, and the ``?`` lists are built
from list lengths.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oneshelf.library.catalog_read import cover_id_for
from oneshelf.library.shelf_repo import PROGRESS_BY_WORK, EntryRow

_COLS = "id, op_id, name, query_json, position, created_at, updated_at"


@dataclass(frozen=True)
class SmartShelfRow:
    id: str
    op_id: str
    name: str
    query_json: str
    position: int
    created_at: str
    updated_at: str


def _row(r: Any) -> SmartShelfRow:
    return SmartShelfRow(
        r["id"], r["op_id"], r["name"], r["query_json"], r["position"], r["created_at"], r["updated_at"]
    )


def list_shelves(conn: Any, profile_id: str) -> list[SmartShelfRow]:
    rows = conn.execute(
        f"SELECT {_COLS} FROM smart_shelves WHERE profile_id = ? ORDER BY position, id",  # noqa: S608
        (profile_id,),
    ).fetchall()
    return [_row(r) for r in rows]


def get(conn: Any, profile_id: str, shelf_id: str) -> SmartShelfRow | None:
    r = conn.execute(
        f"SELECT {_COLS} FROM smart_shelves WHERE profile_id = ? AND id = ?",  # noqa: S608
        (profile_id, shelf_id),
    ).fetchone()
    return None if r is None else _row(r)


def get_by_op(conn: Any, profile_id: str, op_id: str) -> SmartShelfRow | None:
    r = conn.execute(
        f"SELECT {_COLS} FROM smart_shelves WHERE profile_id = ? AND op_id = ?",  # noqa: S608
        (profile_id, op_id),
    ).fetchone()
    return None if r is None else _row(r)


def key_taken(conn: Any, profile_id: str, name_key: str, *, except_id: str | None = None) -> bool:
    r = conn.execute(
        "SELECT 1 FROM smart_shelves WHERE profile_id = ? AND name_key = ? AND id IS NOT ?",
        (profile_id, name_key, except_id),
    ).fetchone()
    return r is not None


def count(conn: Any, profile_id: str) -> int:
    return int(
        conn.execute("SELECT count(*) FROM smart_shelves WHERE profile_id = ?", (profile_id,)).fetchone()[0]
    )


def insert(
    conn: Any,
    profile_id: str,
    *,
    shelf_id: str,
    op_id: str,
    name: str,
    name_key: str,
    query_json: str,
    now: str,
) -> None:
    """Appended at the end of the profile's order."""
    conn.execute(
        "INSERT INTO smart_shelves(profile_id, id, op_id, name, name_key, query_json, position, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,"
        " (SELECT COALESCE(MAX(position) + 1, 0) FROM smart_shelves WHERE profile_id = ?),?,?)",
        (profile_id, shelf_id, op_id, name, name_key, query_json, profile_id, now, now),
    )


def update(
    conn: Any,
    profile_id: str,
    shelf_id: str,
    *,
    name: str | None,
    name_key: str | None,
    query_json: str | None,
    now: str,
) -> None:
    conn.execute(
        "UPDATE smart_shelves SET name = COALESCE(?, name), name_key = COALESCE(?, name_key),"
        " query_json = COALESCE(?, query_json), updated_at = ? WHERE profile_id = ? AND id = ?",
        (name, name_key, query_json, now, profile_id, shelf_id),
    )


def delete(conn: Any, profile_id: str, shelf_id: str) -> bool:
    cur = conn.execute("DELETE FROM smart_shelves WHERE profile_id = ? AND id = ?", (profile_id, shelf_id))
    return bool(cur.rowcount)


def write_order(conn: Any, profile_id: str, ids: list[str]) -> None:
    for pos, shelf_id in enumerate(ids):
        conn.execute(
            "UPDATE smart_shelves SET position = ? WHERE profile_id = ? AND id = ?",
            (pos, profile_id, shelf_id),
        )


# ---- the library candidate set ------------------------------------------------------------------------------------------
def existing_ids(conn: Any, profile_id: str, table: str, ids: list[str]) -> list[str]:
    """The ids that still exist for this profile (deleted or foreign ids drop out). ``table`` is a fixed literal."""
    if not ids:
        return []
    sql = {
        "tags": "SELECT id FROM tags WHERE profile_id = ? AND id IN ({m})",
        "collections": "SELECT id FROM collections WHERE profile_id = ? AND id IN ({m})",
    }[table]
    rows = conn.execute(sql.format(m=",".join("?" for _ in ids)), (profile_id, *ids)).fetchall()  # noqa: S608
    found = {r["id"] for r in rows}
    return [i for i in ids if i in found]


@dataclass(frozen=True)
class Filters:
    """A resolved query: unknown ids already dropped; everything here is bound, never interpolated."""

    on_shelf: bool | None = None
    states: tuple[str, ...] = ()
    favorite: bool | None = None
    tags_all: tuple[str, ...] = ()
    tags_any: tuple[str, ...] = ()
    tags_none: tuple[str, ...] = ()
    collections_any: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    content_types: tuple[str, ...] = ()
    has_note: bool | None = None
    has_annotations: bool | None = None


@dataclass(frozen=True)
class WorkRowOut:
    """Shelf-style row; ``entry`` is None when the work is not on the profile's shelf."""

    entry: EntryRow | None
    title: str
    content_type: str
    creator: str | None
    cover_id: str | None
    last_unit_id: str | None
    last_read_at: str | None
    read_units: int
    total_units: int


@dataclass(frozen=True)
class Candidate:
    work_id: str
    title_key: str
    creator: str | None
    sort_value: str | float


_LIBRARY = (
    "w.id IN (SELECT work_id FROM shelf_entries WHERE profile_id = ?"
    " UNION SELECT work_id FROM collection_items WHERE profile_id = ?"
    " UNION SELECT work_id FROM work_tags WHERE profile_id = ?"
    " UNION SELECT work_id FROM reading_state WHERE profile_id = ? AND state <> 'unread'"
    " UNION SELECT work_id FROM work_notes WHERE profile_id = ? AND body <> ' '"  # ' ' = a deleted note
    " UNION SELECT work_id FROM bookmarks WHERE profile_id = ?"
    " UNION SELECT work_id FROM highlights WHERE profile_id = ?)"
)
_PROGRESS_ROWS = (  # a unit marked unread is not reading activity
    f"EXISTS (SELECT 1 FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = ? AND rs.work_id = w.id AND rs.state <> 'unread')"  # noqa: S608  (fixed literal)
)
_STATE_SQL = {
    "unread": f"(e.completed_at IS NULL AND NOT {_PROGRESS_ROWS})",
    "reading": f"(e.completed_at IS NULL AND {_PROGRESS_ROWS})",
    "completed": "e.completed_at IS NOT NULL",
}
_CORRECTED_TYPE = "COALESCE(wc.content_type, w.content_type)"

# sort -> (SELECT expression, bound profile ids it needs); all are values read in Python, sorted there
_SORT_SQL: dict[str, tuple[str, int]] = {
    "recent": (
        f"MAX(COALESCE(e.updated_at, ''), COALESCE((SELECT MAX(rs.updated_at) FROM {PROGRESS_BY_WORK}"  # noqa: S608  (fixed literal)
        " WHERE rs.profile_id = ? AND rs.work_id = w.id AND rs.state <> 'unread'), ''))",
        1,
    ),
    "title": ("COALESCE(wc.title_key, w.search_key)", 0),
    "added": (
        "MIN(COALESCE(e.added_at, '~'),"
        " COALESCE((SELECT MIN(ci.added_at) FROM collection_items ci WHERE ci.profile_id = ? AND ci.work_id = w.id), '~'),"
        " COALESCE((SELECT MIN(wt.added_at) FROM work_tags wt WHERE wt.profile_id = ? AND wt.work_id = w.id), '~'))",
        2,
    ),
    "progress": (
        f"(SELECT count(*) FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = ? AND rs.work_id = w.id AND rs.state = 'read')"  # noqa: S608
        " * 1.0 / MAX(1, (SELECT count(*) FROM units u JOIN tracks t ON t.id = u.track_id"
        " WHERE t.work_id = w.id AND u.missing_since IS NULL AND u.availability <> 'unavailable'))",
        1,
    ),
}


def _in(ids: tuple[str, ...]) -> str:
    return ",".join("?" for _ in ids)


def candidates(
    conn: Any, profile_id: str, f: Filters, *, visibility: tuple[str, list[Any]], sort: str
) -> list[Candidate]:
    """Library works matching every filter (AND), without the text filter and the ordering (done by the service)."""
    expr, n = _SORT_SQL[sort]
    args: list[Any] = [*([profile_id] * n), profile_id, profile_id]  # sort value, then the two LEFT JOINs
    where: list[str] = [_LIBRARY, visibility[0]]
    where_args: list[Any] = [*([profile_id] * 7), *visibility[1]]
    if f.on_shelf is not None:
        where.append("e.work_id IS NOT NULL" if f.on_shelf else "e.work_id IS NULL")
    if f.favorite is not None:
        where.append("COALESCE(e.is_favorite, 0) = ?")
        where_args.append(1 if f.favorite else 0)
    if f.states:
        where.append("(" + " OR ".join(_STATE_SQL[s] for s in f.states) + ")")
        where_args.extend([profile_id] * sum(s != "completed" for s in f.states))
    for tag in f.tags_all:
        where.append(
            "EXISTS (SELECT 1 FROM work_tags wt WHERE wt.profile_id = ? AND wt.work_id = w.id AND wt.tag_id = ?)"
        )
        where_args.extend([profile_id, tag])
    if f.tags_any:
        where.append(
            f"EXISTS (SELECT 1 FROM work_tags wt WHERE wt.profile_id = ? AND wt.work_id = w.id AND wt.tag_id IN ({_in(f.tags_any)}))"  # noqa: S608
        )
        where_args.extend([profile_id, *f.tags_any])
    if f.tags_none:
        where.append(
            f"NOT EXISTS (SELECT 1 FROM work_tags wt WHERE wt.profile_id = ? AND wt.work_id = w.id AND wt.tag_id IN ({_in(f.tags_none)}))"  # noqa: S608
        )
        where_args.extend([profile_id, *f.tags_none])
    if f.collections_any:
        where.append(
            "EXISTS (SELECT 1 FROM collection_items ci WHERE ci.profile_id = ? AND ci.work_id = w.id"  # noqa: S608
            f" AND ci.collection_id IN ({_in(f.collections_any)}))"
        )
        where_args.extend([profile_id, *f.collections_any])
    if f.sources:
        where.append(
            f"EXISTS (SELECT 1 FROM tracks st WHERE st.work_id = w.id AND st.source_id IN ({_in(f.sources)}))"  # noqa: S608
        )
        where_args.extend(f.sources)
    if f.content_types:
        where.append(f"{_CORRECTED_TYPE} IN ({_in(f.content_types)})")  # noqa: S608
        where_args.extend(f.content_types)
    if f.has_note is not None:
        where.append(
            ("" if f.has_note else "NOT ")  # noqa: S608
            + "EXISTS (SELECT 1 FROM work_notes n WHERE n.profile_id = ? AND n.work_id = w.id AND n.body <> ' ')"
        )
        where_args.append(profile_id)
    if f.has_annotations is not None:
        where.append(
            ("" if f.has_annotations else "NOT ")  # noqa: S608
            + "(EXISTS (SELECT 1 FROM bookmarks b WHERE b.profile_id = ? AND b.work_id = w.id)"
            " OR EXISTS (SELECT 1 FROM highlights h WHERE h.profile_id = ? AND h.work_id = w.id))"
        )
        where_args.extend([profile_id, profile_id])
    sql = (
        f"SELECT w.id, COALESCE(wc.title_key, w.search_key) AS title_key, w.creator, {expr} AS sort_value"  # noqa: S608
        " FROM works w"
        " LEFT JOIN shelf_entries e ON e.profile_id = ? AND e.work_id = w.id"
        " LEFT JOIN work_corrections wc ON wc.profile_id = ? AND wc.work_id = w.id"
        f" WHERE {' AND '.join(where)}"
    )
    rows = conn.execute(sql, [*args, *where_args]).fetchall()
    return [Candidate(r["id"], r["title_key"], r["creator"], r["sort_value"]) for r in rows]


def rows_for(conn: Any, profile_id: str, work_ids: list[str]) -> dict[str, WorkRowOut]:
    """Shelf-style rows (source title; the service overlays corrections) for these works; the entry is optional."""
    if not work_ids:
        return {}
    sql = (
        "SELECT w.id AS work_id, e.added_at, e.updated_at, e.is_favorite, e.completed_at,"  # noqa: S608
        " (e.work_id IS NOT NULL) AS on_shelf, w.title, w.content_type, w.creator,"
        f" (SELECT MAX(rs.updated_at) FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = ? AND rs.work_id = w.id"
        "  AND rs.state <> 'unread') AS last_read_at,"
        f" (SELECT rs.unit_id FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = ? AND rs.work_id = w.id"
        "  AND rs.state <> 'unread' ORDER BY rs.updated_at DESC, rs.unit_id LIMIT 1) AS last_unit_id,"
        f" (SELECT count(*) FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = ? AND rs.work_id = w.id"
        "  AND rs.state = 'read') AS read_units,"
        " (SELECT count(*) FROM units u JOIN tracks t ON t.id = u.track_id WHERE t.work_id = w.id"
        "  AND u.missing_since IS NULL AND u.availability <> 'unavailable') AS total_units,"
        " (SELECT t.source_id FROM tracks t WHERE t.work_id = w.id AND t.cover_url IS NOT NULL"
        "  ORDER BY t.created_at, t.id LIMIT 1) AS cover_source,"
        " (SELECT t.cover_url FROM tracks t WHERE t.work_id = w.id AND t.cover_url IS NOT NULL"
        "  ORDER BY t.created_at, t.id LIMIT 1) AS cover_url"
        " FROM works w LEFT JOIN shelf_entries e ON e.profile_id = ? AND e.work_id = w.id"
        f" WHERE w.id IN ({_in(tuple(work_ids))})"
    )
    out: dict[str, WorkRowOut] = {}
    for r in conn.execute(sql, [profile_id] * 4 + list(work_ids)).fetchall():
        entry = (
            EntryRow(r["work_id"], r["added_at"], r["updated_at"], bool(r["is_favorite"]), r["completed_at"])
            if r["on_shelf"]
            else None
        )
        out[r["work_id"]] = WorkRowOut(
            entry=entry,
            title=r["title"],
            content_type=r["content_type"],
            creator=r["creator"],
            cover_id=cover_id_for(r["cover_source"], r["cover_url"]) if r["cover_url"] else None,
            last_unit_id=r["last_unit_id"],
            last_read_at=r["last_read_at"],
            read_units=int(r["read_units"]),
            total_units=int(r["total_units"]),
        )
    return out
