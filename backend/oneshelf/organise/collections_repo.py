"""collections / collection_items SQL (P5-1). Per-profile tables: every statement names profile_id.

Writes do not commit; callers wrap them in ``with transaction(conn):``. Visibility is a fragment from
``organise.visibility`` passed in by the service; no filter SQL is written here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oneshelf.library.catalog_read import cover_id_for
from oneshelf.library.shelf_repo import PROGRESS_BY_WORK

_COLS = "id, name, description, position, op_id, created_at, updated_at"
_COVER = (
    "(SELECT t.source_id || char(31) || t.cover_url FROM tracks t WHERE t.work_id = w.id"
    " AND t.cover_url IS NOT NULL ORDER BY t.created_at, t.id LIMIT 1)"
)


@dataclass(frozen=True)
class CollectionRow:
    id: str
    name: str
    description: str | None
    position: int
    op_id: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class MemberRow:
    work_id: str
    title: str
    content_type: str
    creator: str | None
    cover_id: str | None
    added_at: str
    on_shelf: bool
    last_unit_id: str | None
    last_read_at: str | None
    read_units: int
    total_units: int


def _row(r: Any) -> CollectionRow:
    return CollectionRow(
        r["id"], r["name"], r["description"], r["position"], r["op_id"], r["created_at"], r["updated_at"]
    )


def _cover(packed: str | None) -> str | None:
    if packed is None:
        return None
    source, _, url = packed.partition("\x1f")
    return cover_id_for(source, url)


def list_rows(conn: Any, profile_id: str) -> list[CollectionRow]:
    rows = conn.execute(
        f"SELECT {_COLS} FROM collections WHERE profile_id = ? ORDER BY position, id",  # noqa: S608
        (profile_id,),
    ).fetchall()
    return [_row(r) for r in rows]


def get(conn: Any, profile_id: str, collection_id: str) -> CollectionRow | None:
    r = conn.execute(
        f"SELECT {_COLS} FROM collections WHERE profile_id = ? AND id = ?",  # noqa: S608
        (profile_id, collection_id),
    ).fetchone()
    return None if r is None else _row(r)


def get_by_op(conn: Any, profile_id: str, op_id: str) -> CollectionRow | None:
    r = conn.execute(
        f"SELECT {_COLS} FROM collections WHERE profile_id = ? AND op_id = ?",  # noqa: S608
        (profile_id, op_id),
    ).fetchone()
    return None if r is None else _row(r)


def key_owner(conn: Any, profile_id: str, name_key: str) -> str | None:
    """Id of the collection already using this name key, if any."""
    r = conn.execute(
        "SELECT id FROM collections WHERE profile_id = ? AND name_key = ?", (profile_id, name_key)
    ).fetchone()
    return None if r is None else str(r["id"])


def count(conn: Any, profile_id: str) -> int:
    return int(
        conn.execute("SELECT count(*) FROM collections WHERE profile_id = ?", (profile_id,)).fetchone()[0]
    )


def insert(
    conn: Any,
    profile_id: str,
    *,
    collection_id: str,
    name: str,
    name_key: str,
    description: str | None,
    op_id: str,
    now: str,
) -> None:
    """Appends at the end (position = max + 1)."""
    conn.execute(
        "INSERT INTO collections(profile_id, id, name, name_key, description, position, op_id, created_at,"
        " updated_at) VALUES (?,?,?,?,?, COALESCE((SELECT MAX(position) + 1 FROM collections"
        " WHERE profile_id = ?), 0), ?,?,?)",
        (profile_id, collection_id, name, name_key, description, profile_id, op_id, now, now),
    )


def update(
    conn: Any,
    profile_id: str,
    collection_id: str,
    *,
    name: str,
    name_key: str,
    description: str | None,
    now: str,
) -> None:
    conn.execute(
        "UPDATE collections SET name = ?, name_key = ?, description = ?, updated_at = ?"
        " WHERE profile_id = ? AND id = ?",
        (name, name_key, description, now, profile_id, collection_id),
    )


def delete(conn: Any, profile_id: str, collection_id: str) -> None:
    """Items go with it (ON DELETE CASCADE); works and shelf entries are never touched."""
    conn.execute("DELETE FROM collections WHERE profile_id = ? AND id = ?", (profile_id, collection_id))


def set_order(conn: Any, profile_id: str, collection_ids: list[str]) -> None:
    conn.executemany(
        "UPDATE collections SET position = ? WHERE profile_id = ? AND id = ?",
        [(i, profile_id, cid) for i, cid in enumerate(collection_ids)],
    )


def touch(conn: Any, profile_id: str, collection_id: str, now: str) -> None:
    conn.execute(
        "UPDATE collections SET updated_at = ? WHERE profile_id = ? AND id = ?",
        (now, profile_id, collection_id),
    )


# ---- items ------------------------------------------------------------------------------------------------------
def member_ids(conn: Any, profile_id: str, collection_id: str) -> list[str]:
    """Every member (visible or not) in collection order."""
    rows = conn.execute(
        "SELECT work_id FROM collection_items WHERE profile_id = ? AND collection_id = ?"
        " ORDER BY position, work_id",
        (profile_id, collection_id),
    ).fetchall()
    return [r["work_id"] for r in rows]


def visible_member_ids(
    conn: Any, profile_id: str, collection_id: str, vis_sql: str, vis_args: list[Any]
) -> list[str]:
    rows = conn.execute(
        "SELECT i.work_id FROM collection_items i JOIN works w ON w.id = i.work_id"  # noqa: S608
        f" WHERE i.profile_id = ? AND i.collection_id = ? AND {vis_sql} ORDER BY i.position, i.work_id",
        (profile_id, collection_id, *vis_args),
    ).fetchall()
    return [r["work_id"] for r in rows]


def item_count(conn: Any, profile_id: str, collection_id: str) -> int:
    return int(
        conn.execute(
            "SELECT count(*) FROM collection_items WHERE profile_id = ? AND collection_id = ?",
            (profile_id, collection_id),
        ).fetchone()[0]
    )


def item_exists(conn: Any, profile_id: str, collection_id: str, work_id: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM collection_items WHERE profile_id = ? AND collection_id = ? AND work_id = ?",
            (profile_id, collection_id, work_id),
        ).fetchone()
        is not None
    )


def item_put(conn: Any, profile_id: str, collection_id: str, work_id: str, now: str) -> bool:
    """Appends when absent. True when a row was added."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO collection_items(profile_id, collection_id, work_id, position, added_at)"
        " VALUES (?,?,?, COALESCE((SELECT MAX(position) + 1 FROM collection_items"
        " WHERE profile_id = ? AND collection_id = ?), 0), ?)",
        (profile_id, collection_id, work_id, profile_id, collection_id, now),
    )
    return bool(cur.rowcount)


def item_delete(conn: Any, profile_id: str, collection_id: str, work_id: str) -> bool:
    cur = conn.execute(
        "DELETE FROM collection_items WHERE profile_id = ? AND collection_id = ? AND work_id = ?",
        (profile_id, collection_id, work_id),
    )
    return bool(cur.rowcount)


def set_item_positions(conn: Any, profile_id: str, collection_id: str, positions: dict[str, int]) -> None:
    conn.executemany(
        "UPDATE collection_items SET position = ? WHERE profile_id = ? AND collection_id = ? AND work_id = ?",
        [(pos, profile_id, collection_id, wid) for wid, pos in positions.items()],
    )


def item_slots(conn: Any, profile_id: str, collection_id: str) -> list[tuple[str, int]]:
    """(work_id, position) for every member, in collection order."""
    rows = conn.execute(
        "SELECT work_id, position FROM collection_items WHERE profile_id = ? AND collection_id = ?"
        " ORDER BY position, work_id",
        (profile_id, collection_id),
    ).fetchall()
    return [(r["work_id"], int(r["position"])) for r in rows]


# ---- visible views ------------------------------------------------------------------------------------------------
def visible_counts(conn: Any, profile_id: str, vis_sql: str, vis_args: list[Any]) -> dict[str, int]:
    rows = conn.execute(
        "SELECT i.collection_id AS cid, count(*) AS n FROM collection_items i"  # noqa: S608
        f" JOIN works w ON w.id = i.work_id WHERE i.profile_id = ? AND {vis_sql} GROUP BY i.collection_id",
        (profile_id, *vis_args),
    ).fetchall()
    return {r["cid"]: int(r["n"]) for r in rows}


def visible_covers(
    conn: Any, profile_id: str, vis_sql: str, vis_args: list[Any], per_collection: int
) -> dict[str, list[str]]:
    """First ``per_collection`` cover ids per collection, in collection order, visible members only."""
    rows = conn.execute(
        "SELECT cid, cover FROM (SELECT i.collection_id AS cid, " + _COVER + " AS cover,"  # noqa: S608
        " row_number() OVER (PARTITION BY i.collection_id ORDER BY i.position, i.work_id) AS rn"
        " FROM collection_items i JOIN works w ON w.id = i.work_id"
        f" WHERE i.profile_id = ? AND {vis_sql}) WHERE rn <= ? ORDER BY cid, rn",
        (profile_id, *vis_args, per_collection),
    ).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        cover = _cover(r["cover"])
        if cover is not None:
            out.setdefault(r["cid"], []).append(cover)
    return out


def collections_with_work(conn: Any, profile_id: str, work_id: str) -> set[str]:
    rows = conn.execute(
        "SELECT collection_id FROM collection_items WHERE profile_id = ? AND work_id = ?",
        (profile_id, work_id),
    ).fetchall()
    return {r["collection_id"] for r in rows}


def visible_members(
    conn: Any, profile_id: str, collection_id: str, vis_sql: str, vis_args: list[Any]
) -> list[MemberRow]:
    rows = conn.execute(
        "SELECT i.work_id, i.added_at, w.title, w.content_type, w.creator,"  # noqa: S608
        f" {_COVER} AS cover,"
        " (e.work_id IS NOT NULL) AS on_shelf,"
        f" (SELECT rs.unit_id FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = i.profile_id AND rs.work_id = w.id"
        "  AND rs.state <> 'unread' ORDER BY rs.updated_at DESC, rs.unit_id LIMIT 1) AS last_unit_id,"
        f" (SELECT MAX(rs.updated_at) FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = i.profile_id"
        "  AND rs.work_id = w.id AND rs.state <> 'unread') AS last_read_at,"
        f" (SELECT count(*) FROM {PROGRESS_BY_WORK} WHERE rs.profile_id = i.profile_id AND rs.work_id = w.id"
        "  AND rs.state = 'read') AS read_units,"
        " (SELECT count(*) FROM units u JOIN tracks t ON t.id = u.track_id WHERE t.work_id = w.id"
        "  AND u.missing_since IS NULL AND u.availability <> 'unavailable') AS total_units"
        " FROM collection_items i JOIN works w ON w.id = i.work_id"
        " LEFT JOIN shelf_entries e ON e.profile_id = i.profile_id AND e.work_id = i.work_id"
        f" WHERE i.profile_id = ? AND i.collection_id = ? AND {vis_sql} ORDER BY i.position, i.work_id",
        (profile_id, collection_id, *vis_args),
    ).fetchall()
    return [
        MemberRow(
            work_id=r["work_id"],
            title=r["title"],
            content_type=r["content_type"],
            creator=r["creator"],
            cover_id=_cover(r["cover"]),
            added_at=r["added_at"],
            on_shelf=bool(r["on_shelf"]),
            last_unit_id=r["last_unit_id"],
            last_read_at=r["last_read_at"],
            read_units=int(r["read_units"]),
            total_units=int(r["total_units"]),
        )
        for r in rows
    ]
