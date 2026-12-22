"""Catalogue rows of the ``local`` source (imported files; plan 6 P3-4). SQL only; callers own the transaction.

A local work is a work with one track (``source_id = 'local'``, ``source_key = 'local:{uuid}'``) and one unit per
imported file. Files are never grouped by title on their own (INV-3): a new import is a new work unless the
owner chose an existing local work. ``source_order`` of an appended unit is max + 1; the ComicInfo number is for
display only (INV-24).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.core.text import normalize_key
from oneshelf.db.connection import transaction
from oneshelf.library import catalog_read, catalog_write
from oneshelf.library.catalog_read import TrackRow
from oneshelf.sources import sources_repo

LOCAL_SOURCE_ID = "local"


@dataclass(frozen=True)
class LocalMeta:
    title: str  # the work's title (used only when a new work is created)
    creator: str | None
    language: str  # lowercase tag or 'und'
    content_type: str  # manga | comic | book
    direction: str  # ltr | rtl | vertical (the new track's reading direction)
    unit_title: str | None
    unit_number: str | None
    unit_volume: str | None
    unit_type: str  # chapter | one_shot
    page_count: int | None
    cover_url: str | None = None  # applied to a new work, or to an existing one that has none
    description: str | None = None


@dataclass(frozen=True)
class LocalWorkRow:
    source_key: str
    title: str
    creator: str | None
    description: str | None
    content_type: str
    language: str
    cover_url: str | None
    reading_direction: str
    units: tuple[LocalUnitRow, ...]


@dataclass(frozen=True)
class LocalUnitRow:
    source_key: str
    title: str | None
    number: str | None
    volume: str | None
    unit_type: str
    page_count: int | None


def new_cover_token() -> str:
    """A fresh opaque token for a local cover url (``local:cover:{token}``)."""
    return new_id()


def local_track_for_work(conn: Any, work_id: str) -> TrackRow | None:
    r = conn.execute(
        "SELECT id FROM tracks WHERE work_id = ? AND source_id = ? ORDER BY created_at, id LIMIT 1",
        (work_id, LOCAL_SOURCE_ID),
    ).fetchone()
    return None if r is None else catalog_read.get_track(conn, r["id"])


def create_local_unit(conn: Any, meta: LocalMeta, work_id: str | None) -> tuple[str, str, str]:
    """A new work + track + unit, or a new unit appended to ``work_id`` (which must be a local work: ``KeyError``
    otherwise). Returns ``(work_id, track_id, unit_id)``. Runs inside the caller's transaction."""
    sources_repo.ensure_source(conn, LOCAL_SOURCE_ID, {})
    now = clock.now_iso()
    if work_id is None:
        wid, tid = new_id(), new_id()
        conn.execute(
            "INSERT INTO works(id,title,original_title,content_type,creator,description,content_rating,search_key,"
            "created_at,updated_at) VALUES (?,?,NULL,?,?,?,NULL,?,?,?)",
            (
                wid,
                meta.title,
                meta.content_type,
                meta.creator,
                meta.description,
                normalize_key(meta.title),
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO tracks(id,work_id,source_id,source_key,language,title,source_url,cover_url,"
            "reading_direction,catalog_fetched_at,catalog_complete,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,NULL,?,?,?,1,?,?)",
            (
                tid,
                wid,
                LOCAL_SOURCE_ID,
                f"local:{new_id()}",
                meta.language,
                meta.title,
                meta.cover_url,
                meta.direction,
                now,
                now,
                now,
            ),
        )
        order = 0.0
    else:
        track = local_track_for_work(conn, work_id)
        if track is None:
            raise KeyError(work_id)
        wid, tid = work_id, track.id
        top = conn.execute("SELECT MAX(source_order) AS m FROM units WHERE track_id = ?", (tid,)).fetchone()[
            "m"
        ]
        order = 0.0 if top is None else max(float(top), -1.0) + 1.0
        if meta.cover_url:
            conn.execute(
                "UPDATE tracks SET cover_url = ? WHERE id = ? AND cover_url IS NULL", (meta.cover_url, tid)
            )
        conn.execute("UPDATE tracks SET catalog_fetched_at = ?, updated_at = ? WHERE id = ?", (now, now, tid))
    uid = new_id()
    conn.execute(
        "INSERT INTO units(id,track_id,source_key,title,number,volume,unit_type,source_order,published_at,"
        "availability,external_url,groups_json,page_count,first_seen_at,last_seen_at)"
        " VALUES (?,?,?,?,?,?,?,?,NULL,'available',NULL,'[]',?,?,?)",
        (
            uid,
            tid,
            uid,
            meta.unit_title,
            meta.unit_number,
            meta.unit_volume,
            meta.unit_type,
            order,
            meta.page_count,
            now,
            now,
        ),
    )
    return wid, tid, uid


def register_local_cover(conn: Any, track_id: str, url: str) -> str | None:
    """Register ``url`` as the cover of the track when the track's cover is that url (it was just applied).
    Returns the cover id, or None when the track keeps another cover."""
    row = conn.execute("SELECT cover_url FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if row is None or row["cover_url"] != url:
        return None
    return catalog_write.register_cover(conn, LOCAL_SOURCE_ID, url)


# every table with a reference to works / tracks / units that the import did not write itself; all but the last
# three of the work list are per profile
_WORK_REFS = (
    "shelf_entries",
    "reading_state",
    "collection_items",
    "work_tags",
    "work_notes",
    "bookmarks",
    "highlights",
    "reading_history",
    "work_corrections",
    "follows",
    "notifications",
)
_UNIT_REFS = ("reading_state", "bookmarks", "highlights", "reading_history")
_TRACK_PROFILE_REFS = ("track_preferences", "follows", "notifications")
_TRACK_REFS = ("track_watch", "release_batches", "release_units", "catalog_trust")


def _referenced(conn: Any, column: str, value: str, tables: tuple[str, ...]) -> bool:
    """Does ANY profile reference it? (read-only, no profile's data is returned; names are the literals above)"""
    return any(
        conn.execute(
            f"SELECT 1 FROM {t} WHERE profile_id IS NOT NULL AND {column} = ? LIMIT 1",  # noqa: S608
            (value,),
        ).fetchone()
        is not None
        for t in tables
    )


def _track_referenced(conn: Any, track_id: str) -> bool:
    return _referenced(conn, "track_id", track_id, _TRACK_PROFILE_REFS) or any(
        conn.execute(f"SELECT 1 FROM {t} WHERE track_id = ? LIMIT 1", (track_id,)).fetchone()  # noqa: S608
        is not None
        for t in _TRACK_REFS
    )


def remove_created(conn: Any, unit_id: str) -> None:
    """Undo ``create_local_unit`` after a failed commit: the unit, and its track, work and cover row when it was the
    last unit. Never touches a unit that has a ``local_files`` row, nor a row that anything else references."""
    row = conn.execute(
        "SELECT u.track_id, t.work_id, t.cover_url FROM units u JOIN tracks t ON t.id = u.track_id WHERE u.id = ?",
        (unit_id,),
    ).fetchone()
    if row is None:
        return
    if conn.execute("SELECT 1 FROM local_files WHERE unit_id = ?", (unit_id,)).fetchone() is not None:
        return
    if _referenced(conn, "unit_id", unit_id, _UNIT_REFS):
        return
    conn.execute("DELETE FROM units WHERE id = ?", (unit_id,))
    if conn.execute(
        "SELECT 1 FROM units WHERE track_id = ? LIMIT 1", (row["track_id"],)
    ).fetchone() is None and not _track_referenced(conn, row["track_id"]):
        conn.execute("DELETE FROM tracks WHERE id = ?", (row["track_id"],))
        if row["cover_url"]:
            conn.execute(
                "DELETE FROM covers WHERE id = ?",
                (catalog_read.cover_id_for(LOCAL_SOURCE_ID, row["cover_url"]),),
            )
        if conn.execute(
            "SELECT 1 FROM tracks WHERE work_id = ? LIMIT 1", (row["work_id"],)
        ).fetchone() is None and not _referenced(conn, "work_id", row["work_id"], _WORK_REFS):
            conn.execute("DELETE FROM works WHERE id = ?", (row["work_id"],))


def prune_after_file_delete(conn: Any, unit_id: str) -> str | None:
    """E52/E53 for an imported file: nothing else can open that unit (the ``local`` source has no network), so the
    catalogue rows made by the import go with it - but only when no profile references them. A unit with progress or
    annotations, or a work on a shelf, in a collection, tagged, noted or corrected, stays (INV-10: per-profile rows
    are never touched; it is merely unreadable now).
    Returns the local track's ``source_key`` (the caller reloads that work in ``LocalTitles``), or None when the
    unit is not a local one."""
    row = conn.execute(
        "SELECT t.id AS track_id, t.source_key, t.work_id FROM units u JOIN tracks t ON t.id = u.track_id"
        " WHERE u.id = ? AND t.source_id = ?",
        (unit_id, LOCAL_SOURCE_ID),
    ).fetchone()
    if row is None:
        return None
    key = str(row["source_key"])
    if conn.execute("SELECT 1 FROM local_files WHERE unit_id = ?", (unit_id,)).fetchone() is not None:
        return key  # a newer file of the unit exists
    if _referenced(conn, "unit_id", unit_id, _UNIT_REFS) or _referenced(
        conn, "work_id", row["work_id"], _WORK_REFS
    ):
        return key
    with transaction(conn):
        conn.execute("UPDATE file_jobs SET unit_id = NULL WHERE unit_id = ?", (unit_id,))
        if (
            conn.execute(
                "SELECT 1 FROM track_preferences WHERE profile_id IS NOT NULL AND track_id = ? LIMIT 1",
                (row["track_id"],),
            ).fetchone()
            is not None
        ):
            conn.execute("DELETE FROM units WHERE id = ?", (unit_id,))  # keeps the track a profile configured
        else:
            remove_created(conn, unit_id)
    return key


_WORKS = (
    "SELECT t.id AS track_id, t.source_key, t.language, t.cover_url, t.reading_direction, w.title, w.creator,"
    " w.description, w.content_type FROM tracks t JOIN works w ON w.id = t.work_id"
    " WHERE t.source_id = 'local' AND EXISTS (SELECT 1 FROM units u WHERE u.track_id = t.id)"
)


def _units_of(conn: Any, track_id: str) -> tuple[LocalUnitRow, ...]:
    return tuple(
        LocalUnitRow(r["source_key"], r["title"], r["number"], r["volume"], r["unit_type"], r["page_count"])
        for r in conn.execute(
            "SELECT source_key, title, number, volume, unit_type, page_count FROM units WHERE track_id = ?"
            " ORDER BY source_order, id",
            (track_id,),
        )
    )


def _work(conn: Any, r: Any) -> LocalWorkRow:
    return LocalWorkRow(
        r["source_key"],
        r["title"],
        r["creator"],
        r["description"],
        r["content_type"],
        r["language"],
        r["cover_url"],
        r["reading_direction"],
        _units_of(conn, r["track_id"]),
    )


def list_local_works(conn: Any) -> list[LocalWorkRow]:
    """Every local work with its units in reading order: the in-memory title index is built from this."""
    return [_work(conn, r) for r in conn.execute(_WORKS).fetchall()]


def get_local_work(conn: Any, source_key: str) -> LocalWorkRow | None:
    r = conn.execute(_WORKS + " AND t.source_key = ?", (source_key,)).fetchone()
    return None if r is None else _work(conn, r)


def track_source_key(conn: Any, track_id: str) -> str | None:
    r = conn.execute("SELECT source_key FROM tracks WHERE id = ?", (track_id,)).fetchone()
    return None if r is None else str(r["source_key"])
