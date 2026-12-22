"""Progress service (ARCHITECTURE 8.5): optimistic concurrency on a per-(profile, unit) revision.

The server is the source of truth (LIB-FEATURE-002); a stale base revision never overwrites newer progress
(API-REL-005, DB-TXN-003, LIB-COMM-007) and ``read`` is sticky (monotonic upsert). One user action = one
``BEGIN IMMEDIATE`` transaction (DB-TXN-007).
"""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from oneshelf.api.schemas import (
    ContinueItem,
    ContinueUnit,
    Locator,
    Progress,
    ProgressWrite,
    UnitProgressState,
    WorkProgress,
    WorkSummary,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.files import auto_download
from oneshelf.library import catalog_read, track_prefs_repo
from oneshelf.progress import repo
from oneshelf.reader.navigation import neighbours
from oneshelf.settings import defaults

_LOCATOR = TypeAdapter(Locator)


class ProgressConflict(Exception):
    def __init__(self, current: Progress) -> None:
        super().__init__("progress revision conflict")
        self.current = current


def _progress(row: Any) -> Progress:
    locator = _LOCATOR.validate_json(row["locator_json"]) if row["locator_json"] else None
    return Progress(
        unit_id=row["unit_id"],
        work_id=row["work_id"],
        state=row["state"],
        locator=locator,
        fraction=row["fraction"],
        revision=row["revision"],
        client_id=row["client_id"],
        client_label=row["client_label"],
        updated_at=row["updated_at"],
    )


def _work_of(conn: Any, unit_id: str) -> str:
    work_id = repo.unit_work(conn, unit_id)
    if work_id is None:
        raise ApiError(404, "NOT_FOUND", "unit not found")
    return work_id


def get(conn: Any, profile_id: str, unit_id: str) -> Progress:
    row = repo.get_row(conn, profile_id, unit_id)
    if row is not None:
        return _progress(row)
    return Progress(unit_id=unit_id, work_id=_work_of(conn, unit_id), state="unread", revision=0)


def write(conn: Any, profile_id: str, unit_id: str, data: ProgressWrite) -> Progress:
    work_id = _work_of(conn, unit_id)
    with transaction(conn):
        current = repo.get_row(conn, profile_id, unit_id)
        cur_state = current["state"] if current is not None else "unread"
        if data.base_revision == 0:
            conflict = current is not None
        else:
            conflict = current is None or current["revision"] != data.base_revision
        if conflict:
            raise ProgressConflict(get(conn, profile_id, unit_id))
        is_read = data.state == "read" or data.fraction >= defaults.READ_THRESHOLD or cur_state == "read"
        fields: dict[str, Any] = {
            "state": "read" if is_read else "partial",
            "locator_json": data.locator.model_dump_json(),
            "fraction": data.fraction,
            "client_id": data.client_id,
            "client_label": data.client_label,
            "updated_at": clock.now_iso(),
        }
        if data.base_revision == 0:
            ok = repo.insert_new(conn, profile_id, unit_id, work_id, **fields)
        else:
            ok = repo.update_cas(conn, profile_id, unit_id, data.base_revision, **fields)
        if not ok:  # lost a race inside the lock cannot happen; kept as the CAS contract
            raise ProgressConflict(get(conn, profile_id, unit_id))
        written = get(conn, profile_id, unit_id)
    auto_download.notify_progress(profile_id, unit_id)  # after the commit; never blocks or fails the PUT
    return written


def mark(conn: Any, profile_id: str, unit_id: str, read: bool) -> Progress:
    work_id = _work_of(conn, unit_id)
    with transaction(conn):
        current = repo.get_row(conn, profile_id, unit_id)
        fields: dict[str, Any] = {
            "state": "read" if read else "unread",
            "locator_json": current["locator_json"] if (read and current is not None) else None,
            "fraction": 1.0 if read else None,
            "client_id": None,
            "client_label": None,
            "updated_at": clock.now_iso(),
        }
        if current is None:
            repo.insert_new(conn, profile_id, unit_id, work_id, **fields)
        else:
            repo.update_cas(conn, profile_id, unit_id, current["revision"], **fields)
        return get(conn, profile_id, unit_id)


def work_progress(conn: Any, profile_id: str, work_id: str) -> WorkProgress:
    if not repo.work_exists(conn, work_id):
        raise ApiError(404, "NOT_FOUND", "work not found")
    rows = repo.work_rows(conn, profile_id, work_id)
    last = next((r for r in rows if r["state"] != "unread"), None)  # marking unread is not reading
    return WorkProgress(
        work_id=work_id,
        last_unit_id=last["unit_id"] if last is not None else None,
        last_read_at=last["updated_at"] if last is not None else None,
        units={r["unit_id"]: UnitProgressState(state=r["state"], fraction=r["fraction"]) for r in rows},
    )


def continue_items(
    conn: Any,
    profile_id: str,
    limit: int,
    *,
    allowed: frozenset[str] | None,
    hidden: frozenset[str] = frozenset(),
) -> list[ContinueItem]:
    items: list[ContinueItem] = []
    units_by_track: dict[str, list[catalog_read.UnitRow]] = {}
    prefs_by_track: dict[str, list[str]] = {}
    for r in repo.continue_rows(conn, profile_id, allowed, hidden):
        if r["source_id"] in hidden:
            continue  # a work reachable through another source stays, but not through the hidden one
        next_id: str | None = None
        next_unit: ContinueUnit | None = None
        if r["state"] == "read":
            units = units_by_track.get(r["track_id"])
            if units is None:
                units = units_by_track[r["track_id"]] = catalog_read.list_units(conn, r["track_id"])
            prefs = prefs_by_track.get(r["track_id"])
            if prefs is None:
                prefs = prefs_by_track[r["track_id"]] = track_prefs_repo.get(conn, profile_id, r["track_id"])
            next_id = neighbours(units, r["unit_id"], prefs)[1]
            if next_id is None:
                continue  # finished and nothing follows
            following = next((u for u in units if u.id == next_id), None)
            if following is not None:
                next_unit = ContinueUnit(
                    id=following.id, track_id=r["track_id"], title=following.title, number=following.number
                )
        cover = catalog_read.cover_id_for(r["source_id"], r["cover_url"]) if r["cover_url"] else None
        items.append(
            ContinueItem(
                work=WorkSummary(
                    id=r["work_id"],
                    title=r["w_title"],
                    content_type=r["content_type"],
                    creator=r["creator"],
                    cover_id=cover,
                ),
                unit=ContinueUnit(
                    id=r["unit_id"], track_id=r["track_id"], title=r["u_title"], number=r["u_number"]
                ),
                state=r["state"],
                fraction=r["fraction"],
                updated_at=r["updated_at"],
                next_unit_id=next_id,
                next_unit=next_unit,
            )
        )
        if len(items) >= limit:
            break
    return items


__all__ = ["ProgressConflict", "continue_items", "get", "mark", "work_progress", "write"]
