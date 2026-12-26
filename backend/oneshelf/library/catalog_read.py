"""Catalogue read side (CONTRACT FILE; P2a writes through catalog_write.py). SQL lives only in *repo*/catalog_* modules."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

Direction = Literal["ltr", "rtl", "vertical"]


@dataclass(frozen=True)
class WorkRow:
    id: str
    title: str
    original_title: str | None
    content_type: str
    creator: str | None
    description: str | None
    content_rating: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TrackRow:
    id: str
    work_id: str
    source_id: str
    source_key: str
    language: str
    title: str
    source_url: str | None
    cover_url: str | None
    reading_direction: str
    catalog_fetched_at: str | None
    catalog_complete: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class UnitRow:
    id: str
    track_id: str
    source_key: str
    title: str | None
    number: str | None
    volume: str | None
    unit_type: str
    source_order: float
    published_at: str | None
    availability: str
    external_url: str | None
    groups: tuple[str, ...]
    page_count: int | None
    first_seen_at: str
    last_seen_at: str
    missing_since: str | None


_WORK_SELECT = (
    "SELECT id, title, original_title, content_type, creator, description, content_rating, created_at, updated_at"
    " FROM works"
)
_WORK = _WORK_SELECT + " WHERE id = ?"
_TRACK_COLS = (
    "id, work_id, source_id, source_key, language, title, source_url, cover_url, reading_direction,"
    " catalog_fetched_at, catalog_complete, created_at, updated_at"
)
_UNIT_COLS = (
    "id, track_id, source_key, title, number, volume, unit_type, source_order, published_at, availability,"
    " external_url, groups_json, page_count, first_seen_at, last_seen_at, missing_since"
)


def _track(r: Any) -> TrackRow:
    return TrackRow(
        id=r["id"],
        work_id=r["work_id"],
        source_id=r["source_id"],
        source_key=r["source_key"],
        language=r["language"],
        title=r["title"],
        source_url=r["source_url"],
        cover_url=r["cover_url"],
        reading_direction=r["reading_direction"],
        catalog_fetched_at=r["catalog_fetched_at"],
        catalog_complete=bool(r["catalog_complete"]),
        created_at=r["created_at"],
        updated_at=r["updated_at"],
    )


def _unit(r: Any) -> UnitRow:
    return UnitRow(
        id=r["id"],
        track_id=r["track_id"],
        source_key=r["source_key"],
        title=r["title"],
        number=r["number"],
        volume=r["volume"],
        unit_type=r["unit_type"],
        source_order=float(r["source_order"]),
        published_at=r["published_at"],
        availability=r["availability"],
        external_url=r["external_url"],
        groups=tuple(json.loads(r["groups_json"])),
        page_count=r["page_count"],
        first_seen_at=r["first_seen_at"],
        last_seen_at=r["last_seen_at"],
        missing_since=r["missing_since"],
    )


def get_work(conn: Any, work_id: str) -> WorkRow | None:
    r = conn.execute(_WORK, (work_id,)).fetchone()
    return None if r is None else WorkRow(**{k: r[k] for k in r.keys()})  # noqa: SIM118  (sqlite3.Row iterates values)


def list_tracks(conn: Any, work_id: str) -> list[TrackRow]:
    rows = conn.execute(
        f"SELECT {_TRACK_COLS} FROM tracks WHERE work_id = ? ORDER BY created_at, id",  # noqa: S608
        (work_id,),
    ).fetchall()
    return [_track(r) for r in rows]


def get_track(conn: Any, track_id: str) -> TrackRow | None:
    r = conn.execute(f"SELECT {_TRACK_COLS} FROM tracks WHERE id = ?", (track_id,)).fetchone()  # noqa: S608
    return None if r is None else _track(r)


def get_unit(conn: Any, unit_id: str) -> UnitRow | None:
    r = conn.execute(f"SELECT {_UNIT_COLS} FROM units WHERE id = ?", (unit_id,)).fetchone()  # noqa: S608
    return None if r is None else _unit(r)


def get_tracks(conn: Any, track_ids: Sequence[str]) -> dict[str, TrackRow]:
    marks = ",".join("?" for _ in track_ids)
    sql = f"SELECT {_TRACK_COLS} FROM tracks WHERE id IN ({marks})"  # noqa: S608
    rows = conn.execute(sql, tuple(track_ids)).fetchall()
    return {r["id"]: _track(r) for r in rows}


def get_works(conn: Any, work_ids: Sequence[str]) -> dict[str, WorkRow]:
    marks = ",".join("?" for _ in work_ids)
    rows = conn.execute(f"{_WORK_SELECT} WHERE id IN ({marks})", tuple(work_ids)).fetchall()  # noqa: S608
    return {r["id"]: WorkRow(**{k: r[k] for k in r.keys()}) for r in rows}  # noqa: SIM118


def list_units(conn: Any, track_id: str) -> list[UnitRow]:
    rows = conn.execute(
        f"SELECT {_UNIT_COLS} FROM units WHERE track_id = ? ORDER BY source_order, id",  # noqa: S608
        (track_id,),
    ).fetchall()
    return [_unit(r) for r in rows]


def count_units(conn: Any, track_id: str) -> int:
    return int(conn.execute("SELECT count(*) FROM units WHERE track_id = ?", (track_id,)).fetchone()[0])


def cover_id_for(source_id: str, url: str) -> str:
    return hashlib.sha256(f"{source_id}\n{url}".encode()).hexdigest()[:32]


def effective_direction(track_direction: str, content_type: str) -> Direction:
    """'auto' -> manga rtl; manhwa|manhua vertical; everything else ltr. Explicit values pass through."""
    if track_direction in ("ltr", "rtl", "vertical"):
        return track_direction  # type: ignore[return-value]
    if content_type == "manga":
        return "rtl"
    if content_type in ("manhwa", "manhua"):
        return "vertical"
    return "ltr"


def rating_allowed(rating: str | None, allowed: frozenset[str] | None) -> bool:
    """Unrated (None) or an unfiltered source (allowed is None) is always allowed (ARCHITECTURE 4.5)."""
    if rating is None or allowed is None:
        return True
    return rating in allowed


def rating_sql(allowed: frozenset[str] | None, alias: str = "w") -> tuple[str, list[str]]:
    if allowed is None:
        return "1=1", []
    ordered = sorted(allowed)
    if not ordered:
        return f"({alias}.content_rating IS NULL)", []
    marks = ",".join("?" for _ in ordered)
    return f"({alias}.content_rating IS NULL OR {alias}.content_rating IN ({marks}))", ordered
