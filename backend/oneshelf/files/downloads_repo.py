"""SQL the download engine, eligibility and E46-E49 need beyond ``jobs_repo`` (new in P3-2; plan 3: SQL only in
``*repo*`` modules). Reads only, except nothing: job rows are written through ``jobs_repo``."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from oneshelf.library.catalog_read import cover_id_for


@dataclass(frozen=True)
class UnitInfo:
    unit_id: str
    work_id: str
    work_title: str
    unit_label: str
    source_id: str
    track_id: str
    unit_number: str | None = None
    unit_volume: str | None = None
    unit_title: str | None = None
    content_rating: str | None = None
    cover_id: str | None = None


def has_active_download(conn: Any, unit_id: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM file_jobs WHERE unit_id = ? AND kind = 'download'"
            " AND state IN ('queued','running','waiting')",
            (unit_id,),
        ).fetchone()
        is not None
    )


def unit_infos(conn: Any, unit_ids: Iterable[str]) -> dict[str, UnitInfo]:
    """Work, label and source of each unit (for E46 and the engine's per-source limit)."""
    ids = list(dict.fromkeys(unit_ids))
    out: dict[str, UnitInfo] = {}
    for i in range(0, len(ids), 400):
        chunk = ids[i : i + 400]
        marks = ",".join("?" * len(chunk))
        rows = conn.execute(
            "SELECT u.id AS unit_id, w.id AS work_id, w.title AS work_title, u.title AS utitle, u.number AS unumber, u.volume AS uvolume,"  # noqa: S608
            " w.content_rating, c.source_id AS cover_source, c.cover_url AS cover_url,"
            " t.source_id AS source_id, t.id AS track_id"
            " FROM units u JOIN tracks t ON t.id = u.track_id JOIN works w ON w.id = t.work_id"
            " LEFT JOIN tracks c ON c.id = (SELECT x.id FROM tracks x WHERE x.work_id = w.id AND x.cover_url IS NOT NULL"
            "  ORDER BY x.created_at, x.id LIMIT 1)"
            f" WHERE u.id IN ({marks})",
            chunk,
        ).fetchall()
        for r in rows:
            label = r["utitle"] or (f"#{r['unumber']}" if r["unumber"] else r["work_title"])
            out[r["unit_id"]] = UnitInfo(
                r["unit_id"],
                r["work_id"],
                r["work_title"],
                label,
                r["source_id"],
                r["track_id"],
                r["unumber"],
                r["uvolume"],
                r["utitle"],
                r["content_rating"],
                cover_id_for(r["cover_source"], r["cover_url"]) if r["cover_url"] else None,
            )
    return out


def read_unit_ids(conn: Any, profile_id: str, track_id: str) -> set[str]:
    """Units of the track the profile has finished (state 'read'); 'partial' counts as unread."""
    rows = conn.execute(
        "SELECT r.unit_id FROM reading_state r JOIN units u ON u.id = r.unit_id"
        " WHERE r.profile_id = ? AND u.track_id = ? AND r.state = 'read'",
        (profile_id, track_id),
    ).fetchall()
    return {r["unit_id"] for r in rows}


def auto_download_next(conn: Any, profile_id: str) -> int:
    """The profile's ``auto_download.next_units`` (0 = off, INV-8); anything unreadable is 0."""
    row = conn.execute(
        "SELECT value_json FROM profile_settings WHERE profile_id = ? AND key = 'auto_download'",
        (profile_id,),
    ).fetchone()
    if row is None:
        return 0
    try:
        n = json.loads(row["value_json"]).get("next_units", 0)
    except (ValueError, AttributeError):
        return 0
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0


def has_active_download_other_than(conn: Any, unit_id: str, job_id: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM file_jobs WHERE unit_id = ? AND kind = 'download' AND id <> ?"
            " AND state IN ('queued','running','waiting')",
            (unit_id, job_id),
        ).fetchone()
        is not None
    )


def profile_names(conn: Any, profile_ids: Iterable[str]) -> dict[str, str]:
    """Display names of the requesting profiles (the owner's job list shows who asked)."""
    ids = list(dict.fromkeys(i for i in profile_ids if i))
    out: dict[str, str] = {}
    for i in range(0, len(ids), 400):
        chunk = ids[i : i + 400]
        marks = ",".join("?" * len(chunk))
        rows = conn.execute(f"SELECT id, name FROM profiles WHERE id IN ({marks})", chunk).fetchall()  # noqa: S608
        out.update({r["id"]: r["name"] for r in rows})
    return out
