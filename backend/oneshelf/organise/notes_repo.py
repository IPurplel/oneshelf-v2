"""work_notes SQL (P5-2). Per-profile: every statement names profile_id. Writes do not commit (callers wrap them
in ``transaction``). Compare-and-swap on ``revision`` (DB-TXN-003).

A deleted note keeps its row with ``body = TOMBSTONE`` so that its revision never starts again at 1 (a stale
device would overwrite the next note). Real notes are never blank; whatever lists or counts notes skips it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

TOMBSTONE = " "


@dataclass(frozen=True)
class NoteRow:
    work_id: str
    body: str
    revision: int
    updated_at: str


def get(conn: Any, profile_id: str, work_id: str) -> NoteRow | None:
    r = conn.execute(
        "SELECT work_id, body, revision, updated_at FROM work_notes WHERE profile_id = ? AND work_id = ?",
        (profile_id, work_id),
    ).fetchone()
    return None if r is None else NoteRow(r["work_id"], r["body"], r["revision"], r["updated_at"])


def insert(conn: Any, profile_id: str, work_id: str, body: str, now: str) -> bool:
    """Create revision 1; False when a note already exists."""
    cur = conn.execute(
        "INSERT INTO work_notes(profile_id, work_id, body, revision, created_at, updated_at)"
        " VALUES (?,?,?,1,?,?) ON CONFLICT(profile_id, work_id) DO NOTHING",
        (profile_id, work_id, body, now, now),
    )
    return bool(cur.rowcount)


def update(conn: Any, profile_id: str, work_id: str, body: str, base_revision: int, now: str) -> bool:
    cur = conn.execute(
        "UPDATE work_notes SET body = ?, revision = revision + 1, updated_at = ?"
        " WHERE profile_id = ? AND work_id = ? AND revision = ?",
        (body, now, profile_id, work_id, base_revision),
    )
    return bool(cur.rowcount)


def delete(conn: Any, profile_id: str, work_id: str, base_revision: int) -> bool:
    """Empty the note; the row and its growing revision stay (see the module doc)."""
    cur = conn.execute(
        "UPDATE work_notes SET body = ?, revision = revision + 1 WHERE profile_id = ? AND work_id = ?"
        " AND revision = ?",
        (TOMBSTONE, profile_id, work_id, base_revision),
    )
    return bool(cur.rowcount)
