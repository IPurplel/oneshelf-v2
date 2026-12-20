"""bookmarks / highlights SQL (P5-3). Per-profile tables: every statement names profile_id.

Writes do not commit; callers wrap them in ``with transaction(conn):``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock
from oneshelf.core.ids import new_id

_BM = "id, unit_id, work_id, locator_json, label, op_id, created_at, updated_at"
_HL = "id, unit_id, work_id, anchor_json, note, op_id, created_at, updated_at"

# the unit index (profile_id, unit_id, sort_key) serves both the lookup and the order
LIST_BOOKMARKS_SQL = (
    f"SELECT {_BM} FROM bookmarks WHERE profile_id = ? AND unit_id = ? ORDER BY sort_key, created_at, id"  # noqa: S608
)
LIST_HIGHLIGHTS_SQL = (
    f"SELECT {_HL} FROM highlights WHERE profile_id = ? AND unit_id = ? ORDER BY sort_key, created_at, id"  # noqa: S608
)


@dataclass(frozen=True)
class BookmarkRow:
    id: str
    unit_id: str
    work_id: str
    locator_json: str
    label: str | None
    op_id: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class HighlightRow:
    id: str
    unit_id: str
    work_id: str
    anchor_json: str
    note: str | None
    op_id: str
    created_at: str
    updated_at: str


def _bm(r: Any) -> BookmarkRow:
    return BookmarkRow(
        *(
            r[k]
            for k in (
                "id",
                "unit_id",
                "work_id",
                "locator_json",
                "label",
                "op_id",
                "created_at",
                "updated_at",
            )
        )
    )


def _hl(r: Any) -> HighlightRow:
    return HighlightRow(
        *(
            r[k]
            for k in ("id", "unit_id", "work_id", "anchor_json", "note", "op_id", "created_at", "updated_at")
        )
    )


# ---- bookmarks ---------------------------------------------------------------------------------------------------
def bookmark_by_op(conn: Any, profile_id: str, op_id: str) -> BookmarkRow | None:
    r = conn.execute(
        f"SELECT {_BM} FROM bookmarks WHERE profile_id = ? AND op_id = ?",  # noqa: S608
        (profile_id, op_id),
    ).fetchone()
    return None if r is None else _bm(r)


def get_bookmark(conn: Any, profile_id: str, bookmark_id: str) -> BookmarkRow | None:
    r = conn.execute(
        f"SELECT {_BM} FROM bookmarks WHERE profile_id = ? AND id = ?",  # noqa: S608
        (profile_id, bookmark_id),
    ).fetchone()
    return None if r is None else _bm(r)


def count_bookmarks(conn: Any, profile_id: str, unit_id: str) -> int:
    return int(
        conn.execute(
            "SELECT count(*) FROM bookmarks WHERE profile_id = ? AND unit_id = ?", (profile_id, unit_id)
        ).fetchone()[0]
    )


def insert_bookmark(
    conn: Any,
    profile_id: str,
    *,
    op_id: str,
    unit_id: str,
    work_id: str,
    locator_json: str,
    sort_key: float,
    label: str | None,
) -> BookmarkRow:
    now = clock.now_iso()
    bid = new_id()
    conn.execute(
        "INSERT INTO bookmarks(profile_id, id, op_id, unit_id, work_id, locator_json, sort_key, label,"
        " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (profile_id, bid, op_id, unit_id, work_id, locator_json, sort_key, label, now, now),
    )
    return BookmarkRow(bid, unit_id, work_id, locator_json, label, op_id, now, now)


def update_bookmark_label(conn: Any, profile_id: str, bookmark_id: str, label: str | None) -> None:
    conn.execute(
        "UPDATE bookmarks SET label = ?, updated_at = ? WHERE profile_id = ? AND id = ?",
        (label, clock.now_iso(), profile_id, bookmark_id),
    )


def delete_bookmark(conn: Any, profile_id: str, bookmark_id: str) -> None:
    conn.execute("DELETE FROM bookmarks WHERE profile_id = ? AND id = ?", (profile_id, bookmark_id))


def list_bookmarks(conn: Any, profile_id: str, unit_id: str) -> list[BookmarkRow]:
    return [_bm(r) for r in conn.execute(LIST_BOOKMARKS_SQL, (profile_id, unit_id)).fetchall()]


# ---- highlights --------------------------------------------------------------------------------------------------
def highlight_by_op(conn: Any, profile_id: str, op_id: str) -> HighlightRow | None:
    r = conn.execute(
        f"SELECT {_HL} FROM highlights WHERE profile_id = ? AND op_id = ?",  # noqa: S608
        (profile_id, op_id),
    ).fetchone()
    return None if r is None else _hl(r)


def get_highlight(conn: Any, profile_id: str, highlight_id: str) -> HighlightRow | None:
    r = conn.execute(
        f"SELECT {_HL} FROM highlights WHERE profile_id = ? AND id = ?",  # noqa: S608
        (profile_id, highlight_id),
    ).fetchone()
    return None if r is None else _hl(r)


def count_highlights(conn: Any, profile_id: str, unit_id: str) -> int:
    return int(
        conn.execute(
            "SELECT count(*) FROM highlights WHERE profile_id = ? AND unit_id = ?", (profile_id, unit_id)
        ).fetchone()[0]
    )


def insert_highlight(
    conn: Any,
    profile_id: str,
    *,
    op_id: str,
    unit_id: str,
    work_id: str,
    anchor_json: str,
    sort_key: float,
    quote: str | None,
    note: str | None,
) -> HighlightRow:
    now = clock.now_iso()
    hid = new_id()
    conn.execute(
        "INSERT INTO highlights(profile_id, id, op_id, unit_id, work_id, anchor_json, sort_key, quote, note,"
        " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (profile_id, hid, op_id, unit_id, work_id, anchor_json, sort_key, quote, note, now, now),
    )
    return HighlightRow(hid, unit_id, work_id, anchor_json, note, op_id, now, now)


def update_highlight_note(conn: Any, profile_id: str, highlight_id: str, note: str | None) -> None:
    conn.execute(
        "UPDATE highlights SET note = ?, updated_at = ? WHERE profile_id = ? AND id = ?",
        (note, clock.now_iso(), profile_id, highlight_id),
    )


def delete_highlight(conn: Any, profile_id: str, highlight_id: str) -> None:
    conn.execute("DELETE FROM highlights WHERE profile_id = ? AND id = ?", (profile_id, highlight_id))


def list_highlights(conn: Any, profile_id: str, unit_id: str) -> list[HighlightRow]:
    return [_hl(r) for r in conn.execute(LIST_HIGHLIGHTS_SQL, (profile_id, unit_id)).fetchall()]


# ---- per work ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class AnnotatedUnit:
    id: str
    track_id: str
    source_id: str
    title: str | None
    number: str | None


def annotated_units(conn: Any, profile_id: str, work_id: str) -> list[AnnotatedUnit]:
    """Units of the work holding a bookmark or highlight of the profile, in track order then unit order."""
    rows = conn.execute(
        "SELECT u.id, u.track_id, t.source_id, u.title, u.number FROM units u JOIN tracks t ON t.id = u.track_id"
        " WHERE t.work_id = ? AND (EXISTS (SELECT 1 FROM bookmarks b WHERE b.profile_id = ? AND b.unit_id = u.id)"
        " OR EXISTS (SELECT 1 FROM highlights h WHERE h.profile_id = ? AND h.unit_id = u.id))"
        " ORDER BY t.created_at, t.id, u.source_order, u.id",
        (work_id, profile_id, profile_id),
    ).fetchall()
    return [AnnotatedUnit(r["id"], r["track_id"], r["source_id"], r["title"], r["number"]) for r in rows]
