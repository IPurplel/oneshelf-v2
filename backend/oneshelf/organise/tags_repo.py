"""tags / work_tags SQL (P5-2). Per-profile: every statement names profile_id. Writes do not commit (callers wrap
them in ``transaction``). The visibility fragment comes from ``organise.visibility`` (alias ``w`` over ``works``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TagRow:
    id: str
    name: str
    name_key: str
    work_count: int  # visible works only


def _row(r: Any) -> TagRow:
    return TagRow(r["id"], r["name"], r["name_key"], r["work_count"])


def list_with_counts(
    conn: Any, profile_id: str, vis_sql: str, vis_args: list[Any], *, tag_id: str | None = None
) -> list[TagRow]:
    """The profile's tags by name key; ``work_count`` counts works passing the visibility fragment."""
    where = "t.profile_id = ?" + (" AND t.id = ?" if tag_id is not None else "")
    # placeholder order: work_tags.profile_id, visibility args, t.profile_id [, t.id]
    args: list[Any] = [profile_id, *vis_args, profile_id]
    if tag_id is not None:
        args.append(tag_id)
    rows = conn.execute(
        "SELECT t.id, t.name, t.name_key, COUNT(w.id) AS work_count FROM tags t"  # noqa: S608
        " LEFT JOIN work_tags wt ON wt.profile_id = ? AND wt.tag_id = t.id"
        f" LEFT JOIN works w ON w.id = wt.work_id AND {vis_sql}"
        f" WHERE {where} GROUP BY t.id, t.name, t.name_key ORDER BY t.name_key, t.id",
        args,
    ).fetchall()
    return [_row(r) for r in rows]


def count(conn: Any, profile_id: str) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM tags WHERE profile_id = ?", (profile_id,)).fetchone()[0])


def id_by_op(conn: Any, profile_id: str, op_id: str) -> str | None:
    r = conn.execute("SELECT id FROM tags WHERE profile_id = ? AND op_id = ?", (profile_id, op_id)).fetchone()
    return None if r is None else str(r["id"])


def id_by_key(conn: Any, profile_id: str, name_key: str) -> str | None:
    r = conn.execute(
        "SELECT id FROM tags WHERE profile_id = ? AND name_key = ?", (profile_id, name_key)
    ).fetchone()
    return None if r is None else str(r["id"])


def exists(conn: Any, profile_id: str, tag_id: str) -> bool:
    return (
        conn.execute("SELECT 1 FROM tags WHERE profile_id = ? AND id = ?", (profile_id, tag_id)).fetchone()
        is not None
    )


def insert(
    conn: Any, profile_id: str, tag_id: str, name: str, name_key: str, op_id: str | None, now: str
) -> None:
    conn.execute(
        "INSERT INTO tags(profile_id, id, name, name_key, op_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (profile_id, tag_id, name, name_key, op_id, now, now),
    )


def rename(conn: Any, profile_id: str, tag_id: str, name: str, name_key: str, now: str) -> None:
    conn.execute(
        "UPDATE tags SET name = ?, name_key = ?, updated_at = ? WHERE profile_id = ? AND id = ?",
        (name, name_key, now, profile_id, tag_id),
    )


def delete(conn: Any, profile_id: str, tag_id: str) -> bool:
    """Removes the tag and (by cascade) its links; never a work."""
    cur = conn.execute("DELETE FROM tags WHERE profile_id = ? AND id = ?", (profile_id, tag_id))
    return bool(cur.rowcount)


def tag_ids_of_work(conn: Any, profile_id: str, work_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT tag_id FROM work_tags WHERE profile_id = ? AND work_id = ?", (profile_id, work_id)
    ).fetchall()
    return [r["tag_id"] for r in rows]


def link(conn: Any, profile_id: str, tag_id: str, work_id: str, now: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO work_tags(profile_id, tag_id, work_id, added_at) VALUES (?,?,?,?)",
        (profile_id, tag_id, work_id, now),
    )


def unlink(conn: Any, profile_id: str, tag_id: str, work_id: str) -> None:
    conn.execute(
        "DELETE FROM work_tags WHERE profile_id = ? AND tag_id = ? AND work_id = ?",
        (profile_id, tag_id, work_id),
    )
