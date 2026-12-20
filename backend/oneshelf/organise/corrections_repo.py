"""work_corrections SQL (CONTRACT, docs/plan/phase-5.md 4.4). Per-profile table: every statement names profile_id.

Writes do not commit; callers wrap them in ``with transaction(conn):``. Only phase-5 corrections write this table;
catalogue refreshes never do (INV-4).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock
from oneshelf.core.text import normalize_key

_COLS = "work_id, title, content_type, reading_direction, updated_at"


@dataclass(frozen=True)
class CorrectionRow:
    work_id: str
    title: str | None
    content_type: str | None
    reading_direction: str | None
    updated_at: str


def _row(r: Any) -> CorrectionRow:
    return CorrectionRow(r["work_id"], r["title"], r["content_type"], r["reading_direction"], r["updated_at"])


def list_for_profile(conn: Any, profile_id: str) -> list[CorrectionRow]:
    rows = conn.execute(
        f"SELECT {_COLS} FROM work_corrections WHERE profile_id = ? ORDER BY work_id",  # noqa: S608
        (profile_id,),
    ).fetchall()
    return [_row(r) for r in rows]


def get(conn: Any, profile_id: str, work_id: str) -> CorrectionRow | None:
    r = conn.execute(
        f"SELECT {_COLS} FROM work_corrections WHERE profile_id = ? AND work_id = ?",  # noqa: S608
        (profile_id, work_id),
    ).fetchone()
    return None if r is None else _row(r)


def upsert(
    conn: Any,
    profile_id: str,
    work_id: str,
    *,
    title: str | None,
    content_type: str | None,
    reading_direction: str | None,
) -> None:
    """Replace the whole correction (PUT semantics). At least one field must be set (schema CHECK)."""
    conn.execute(
        "INSERT INTO work_corrections(profile_id, work_id, title, title_key, content_type, reading_direction,"
        " updated_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(profile_id, work_id) DO UPDATE SET"
        " title = excluded.title, title_key = excluded.title_key, content_type = excluded.content_type,"
        " reading_direction = excluded.reading_direction, updated_at = excluded.updated_at",
        (
            profile_id,
            work_id,
            title,
            None if title is None else normalize_key(title),
            content_type,
            reading_direction,
            clock.now_iso(),
        ),
    )


def delete(conn: Any, profile_id: str, work_id: str) -> bool:
    cur = conn.execute(
        "DELETE FROM work_corrections WHERE profile_id = ? AND work_id = ?", (profile_id, work_id)
    )
    return bool(cur.rowcount)
