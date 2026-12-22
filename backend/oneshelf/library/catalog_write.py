"""Catalogue writes (docs/plan/phase-1.md 4.3). Only this module writes works/tracks/units/covers.

Every function runs inside the caller's transaction (``with transaction(conn):``); none commits.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock
from oneshelf.core.diskcache import CachedFile
from oneshelf.core.ids import new_id
from oneshelf.core.text import normalize_key
from oneshelf.library import catalog_read, catalog_trust
from oneshelf.library.catalog_read import TrackRow, WorkRow
from oneshelf.sources.base import CatalogResult, UnitMeta, WorkMeta

_CONTENT_TYPES = frozenset(
    {"manga", "manhwa", "manhua", "comic", "book", "novel", "paper", "other", "unknown"}
)
_RATINGS = frozenset({"safe", "suggestive", "erotica", "pornographic"})


@dataclass(frozen=True)
class ApplyStats:
    upserted: int = 0
    marked_missing: int = 0


@dataclass(frozen=True)
class CoverRow:
    id: str
    source_id: str
    url: str
    file_name: str | None
    media_type: str | None
    fetched_at: str | None
    last_used_at: str


def _ctype(meta: WorkMeta) -> str:
    return meta.content_type if meta.content_type in _CONTENT_TYPES else "unknown"


def _rating(meta: WorkMeta) -> str | None:
    return meta.content_rating if meta.content_rating in _RATINGS else None


def _search_key(meta: WorkMeta) -> str:
    return normalize_key(" ".join((meta.title, *meta.alt_titles)))


def find_track(conn: Any, source_id: str, source_key: str, language: str) -> TrackRow | None:
    r = conn.execute(
        "SELECT id FROM tracks WHERE source_id = ? AND source_key = ? AND language = ?",
        (source_id, source_key, language),
    ).fetchone()
    return None if r is None else catalog_read.get_track(conn, r["id"])


def find_work_for_source_key(conn: Any, source_id: str, source_key: str) -> str | None:
    r = conn.execute(
        "SELECT work_id FROM tracks WHERE source_id = ? AND source_key = ? ORDER BY created_at, id LIMIT 1",
        (source_id, source_key),
    ).fetchone()
    return None if r is None else str(r["work_id"])


def insert_work(conn: Any, meta: WorkMeta) -> WorkRow:
    wid = new_id()
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO works(id,title,original_title,content_type,creator,description,content_rating,search_key,"
        "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            wid,
            meta.title,
            meta.alt_titles[0] if meta.alt_titles else None,
            _ctype(meta),
            meta.creator,
            meta.description,
            _rating(meta),
            _search_key(meta),
            now,
            now,
        ),
    )
    row = catalog_read.get_work(conn, wid)
    if row is None:  # pragma: no cover
        raise RuntimeError("work vanished after insert")
    return row


def update_work_from_meta(conn: Any, work_id: str, meta: WorkMeta) -> None:
    conn.execute(
        "UPDATE works SET title=?, original_title=?, content_type=?, creator=?, description=?, content_rating=?,"
        " search_key=?, updated_at=? WHERE id=?",
        (
            meta.title,
            meta.alt_titles[0] if meta.alt_titles else None,
            _ctype(meta),
            meta.creator,
            meta.description,
            _rating(meta),
            _search_key(meta),
            clock.now_iso(),
            work_id,
        ),
    )


def update_track_from_meta(conn: Any, track_id: str, meta: WorkMeta) -> None:
    """A track created from a listing gets what only the source's work page knows; absent values keep the old."""
    conn.execute(
        "UPDATE tracks SET title=?, source_url=coalesce(?, source_url), cover_url=coalesce(?, cover_url),"
        " reading_direction=?, updated_at=? WHERE id=?",
        (meta.title, meta.source_url, meta.cover_url, meta.reading_direction, clock.now_iso(), track_id),
    )


def insert_track(conn: Any, work_id: str, source_id: str, meta: WorkMeta, language: str) -> TrackRow:
    tid = new_id()
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO tracks(id,work_id,source_id,source_key,language,title,source_url,cover_url,reading_direction,"
        "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            tid,
            work_id,
            source_id,
            meta.source_key,
            language,
            meta.title,
            meta.source_url,
            meta.cover_url,
            meta.reading_direction,
            now,
            now,
        ),
    )
    row = catalog_read.get_track(conn, tid)
    if row is None:  # pragma: no cover
        raise RuntimeError("track vanished after insert")
    return row


_UPSERT = (
    "INSERT INTO units(id,track_id,source_key,title,number,volume,unit_type,source_order,published_at,"
    "availability,external_url,groups_json,page_count,first_seen_at,last_seen_at) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
    "ON CONFLICT(track_id, source_key) DO UPDATE SET title=excluded.title, number=excluded.number, "
    "volume=excluded.volume, unit_type=excluded.unit_type, published_at=excluded.published_at, "
    "availability=excluded.availability, external_url=excluded.external_url, groups_json=excluded.groups_json, "
    "page_count=excluded.page_count, last_seen_at=excluded.last_seen_at, "
    "source_order = CASE WHEN {order_rule} THEN excluded.source_order ELSE units.source_order END"
)


def _unit_args(track_id: str, m: UnitMeta, order: float, seen_at: str) -> tuple[Any, ...]:
    return (
        new_id(),
        track_id,
        m.source_key,
        m.title,
        m.number,
        m.volume,
        m.unit_type,
        order,
        m.published_at,
        m.availability,
        m.external_url,
        json.dumps(list(m.groups)),
        m.page_count,
        seen_at,
        seen_at,
    )


def upsert_batch(
    conn: Any,
    track_id: str,
    batch: Sequence[UnitMeta],
    *,
    first_position: int,
    newest_first: bool,
    seen_at: str,
) -> int:
    """One progressive listing page. New units get a provisional order: ``-(position + 1)`` for a newest-first
    listing (ascending order is reading order before the total is known; the +1 keeps position 0 negative, so a
    provisional order is always distinguishable from a final one, which is >= 0). Units already stored keep a
    final order; a stale provisional one is rewritten. Never touches missing_since or catalog_complete."""
    known = {
        r["source_key"]
        for r in conn.execute("SELECT source_key FROM units WHERE track_id = ?", (track_id,)).fetchall()
    }
    sql = _UPSERT.format(order_rule="units.source_order < 0")
    new = 0
    for i, m in enumerate(batch):
        pos = first_position + i
        order = -(pos + 1.0) if newest_first else float(pos)
        conn.execute(sql, _unit_args(track_id, m, order, seen_at))
        if m.source_key not in known:
            known.add(m.source_key)
            new += 1
    return new


def apply_catalog(conn: Any, track_id: str, result: CatalogResult, *, fetched_at: str) -> ApplyStats:
    assessment = catalog_trust.assess(conn, track_id, result, fetched_at=fetched_at)
    # INV-1: a suspicious (collapsed or disjoint) listing is applied as if it had stopped early: new keys are
    # added, nothing is marked missing, nothing is renumbered, until a second agreeing check confirms it.
    early = result.stopped_early or assessment.verdict == "hold"
    stats = _apply(conn, track_id, result, fetched_at=fetched_at, early=early)
    catalog_trust.record(conn, track_id, assessment, fetched_at=fetched_at)
    return stats


def _apply(conn: Any, track_id: str, result: CatalogResult, *, fetched_at: str, early: bool) -> ApplyStats:
    stored = {
        r["source_key"]: float(r["source_order"])
        for r in conn.execute(
            "SELECT source_key, source_order FROM units WHERE track_id = ?", (track_id,)
        ).fetchall()
    }
    present = {m.source_key for m in result.units}
    if early:
        base = max((o for o in stored.values() if o >= 0), default=-1.0)
        nxt = base + 1.0
        sql = _UPSERT.format(order_rule="1")
        keep = _UPSERT.format(order_rule="units.source_order < 0")
        for m in result.units:
            if stored.get(m.source_key, -1.0) >= 0:
                conn.execute(keep, _unit_args(track_id, m, 0.0, fetched_at))  # known, final order stays
            else:
                conn.execute(sql, _unit_args(track_id, m, nxt, fetched_at))  # new: reading-order end
                nxt += 1.0
    else:
        sql = _UPSERT.format(order_rule="1")
        for i, m in enumerate(result.units):
            conn.execute(sql, _unit_args(track_id, m, float(i), fetched_at))
    if present:
        marks = ",".join("?" for _ in present)
        conn.execute(
            f"UPDATE units SET missing_since = NULL WHERE track_id = ? AND source_key IN ({marks})",  # noqa: S608
            (track_id, *present),
        )
    missing = 0
    if result.complete and not early:
        cur = conn.execute(
            "UPDATE units SET missing_since = ? WHERE track_id = ? AND missing_since IS NULL AND last_seen_at < ?",
            (fetched_at, track_id, fetched_at),
        )
        missing = max(cur.rowcount, 0)
        # units no longer listed keep their relative order but move behind the renumbered ones (no ties)
        gone = conn.execute(
            "SELECT id FROM units WHERE track_id = ? AND last_seen_at < ? ORDER BY source_order, id",
            (track_id, fetched_at),
        ).fetchall()
        for rank, row in enumerate(gone):
            conn.execute(
                "UPDATE units SET source_order = ? WHERE id = ?", (float(len(result.units) + rank), row["id"])
            )
    if early:
        conn.execute(
            "UPDATE tracks SET catalog_fetched_at = ?, updated_at = ? WHERE id = ?",
            (fetched_at, clock.now_iso(), track_id),
        )
    else:
        conn.execute(
            "UPDATE tracks SET catalog_fetched_at = ?, catalog_complete = ?, updated_at = ? WHERE id = ?",
            (fetched_at, 1 if result.complete else 0, clock.now_iso(), track_id),
        )
    return ApplyStats(len(result.units), missing)


def mark_source_stale(conn: Any, source_id: str) -> int:
    """E19 access change: every track of the source must re-list its units on the next E26 (one statement, so one
    owner action is one commit). Returns the number of tracks marked."""
    cur = conn.execute(
        "UPDATE tracks SET catalog_fetched_at = NULL WHERE source_id = ? AND catalog_fetched_at IS NOT NULL",
        (source_id,),
    )
    return int(max(cur.rowcount, 0))


def register_cover(conn: Any, source_id: str, url: str) -> str:
    cid = catalog_read.cover_id_for(source_id, url)
    conn.execute(
        "INSERT OR IGNORE INTO covers(id, source_id, url, last_used_at) VALUES (?,?,?,?)",
        (cid, source_id, url, clock.now_iso()),
    )
    return cid


def get_cover(conn: Any, cover_id: str) -> CoverRow | None:
    r = conn.execute(
        "SELECT id, source_id, url, file_name, media_type, fetched_at, last_used_at FROM covers WHERE id = ?",
        (cover_id,),
    ).fetchone()
    return None if r is None else CoverRow(**{k: r[k] for k in r.keys()})  # noqa: SIM118


def touch_cover(conn: Any, cover_id: str, *, fetched: CachedFile) -> None:
    """Only after a (re)fetch; a cover cache hit writes nothing (HDD, P-7)."""
    now = clock.now_iso()
    conn.execute(
        "UPDATE covers SET file_name = ?, media_type = ?, fetched_at = ?, last_used_at = ? WHERE id = ?",
        (fetched.path.name, fetched.media_type, now, now, cover_id),
    )
