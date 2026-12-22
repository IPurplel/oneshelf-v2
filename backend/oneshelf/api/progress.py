"""Progress routes E35-E39."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_corrections, get_history, get_registry, require_profile
from oneshelf.core.errors import ApiError, problem_response
from oneshelf.db.connection import LazyConnection
from oneshelf.history.types import HistorySink, ProgressNote
from oneshelf.library import shelf_repo
from oneshelf.organise import corrections_service
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles import settings_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.progress import repo as progress_repo
from oneshelf.progress import service
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry

router = APIRouter(tags=["progress"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Profile = Annotated[ProfileRow, Depends(require_profile)]
History = Annotated[HistorySink, Depends(get_history)]

log = logging.getLogger("oneshelf.api.progress")


def _note_history(
    history: HistorySink, profile: ProfileRow, p: schemas.Progress, before: schemas.Progress
) -> None:
    """Phase 5: hand the committed write to the in-memory history recorder. Never fails the request."""
    try:
        history.note(
            ProgressNote(
                profile_id=profile.id,
                unit_id=p.unit_id,
                work_id=p.work_id,
                state=p.state,
                fraction=p.fraction,
                at=p.updated_at or "",
                finished=p.state == "read" and before.state != "read",  # ``read`` is sticky
            )
        )
    except Exception:  # noqa: BLE001  (history is best effort; progress is the source of truth)
        log.warning("history note failed", exc_info=True)


def _unit_visible(conn: LazyConnection, profile: ProfileRow, unit_id: str) -> None:
    """O-8: a unit of a source the owner hid for this profile does not exist for it (404, like the reader)."""
    source = progress_repo.unit_source(conn, unit_id)
    if source is not None and source in settings_repo.get_hidden_sources(conn, profile.id):
        raise ApiError(404, "NOT_FOUND", "unit not found")


@router.get("/progress/units/{unit_id}", response_model=schemas.Progress)
def get_unit_progress(unit_id: str, conn: Conn, profile: Profile) -> schemas.Progress:
    _unit_visible(conn, profile, unit_id)
    return service.get(conn, profile.id, unit_id)


@router.put("/progress/units/{unit_id}", response_model=schemas.Progress)
def put_unit_progress(
    unit_id: str, body: schemas.ProgressWrite, conn: Conn, profile: Profile, history: History
) -> schemas.Progress | JSONResponse:
    _unit_visible(conn, profile, unit_id)
    try:
        before = service.get(conn, profile.id, unit_id)
        out = service.write(conn, profile.id, unit_id, body)
        _note_history(history, profile, out, before)
        return out
    except service.ProgressConflict as e:
        return problem_response(
            409,
            "PROGRESS_CONFLICT",
            "the progress changed on another device",
            current=e.current.model_dump(mode="json"),
        )


@router.post("/progress/units/{unit_id}/read", response_model=schemas.Progress)
def mark_unit(
    unit_id: str, body: schemas.MarkRead, conn: Conn, profile: Profile, history: History
) -> schemas.Progress:
    _unit_visible(conn, profile, unit_id)
    before = service.get(conn, profile.id, unit_id)
    out = service.mark(conn, profile.id, unit_id, body.read)
    _note_history(history, profile, out, before)
    return out


@router.get("/progress/works/{work_id}", response_model=schemas.WorkProgress)
def get_work_progress(work_id: str, conn: Conn, profile: Profile) -> schemas.WorkProgress:
    if not shelf_repo.work_visible(conn, work_id, settings_repo.get_hidden_sources(conn, profile.id)):
        raise ApiError(404, "NOT_FOUND", "work not found")
    return service.work_progress(conn, profile.id, work_id)


@router.get("/progress/continue", response_model=schemas.ContinueList)
def continue_list(
    conn: Conn,
    profile: Profile,
    registry: Annotated[SourceRegistry, Depends(get_registry)],
    corrections: Annotated[CorrectionStore, Depends(get_corrections)],
    limit: Annotated[int, Query(ge=1, le=50)] = defaults.CONTINUE_LIMIT,
) -> schemas.ContinueList:
    # 'mangadex' is the only rating scheme in phase 1: every non-NULL works.content_rating belongs to it
    allowed = settings_repo.allowed_ratings(conn, profile.id, "mangadex")
    hidden = settings_repo.get_hidden_sources(conn, profile.id)  # O-8
    items = service.continue_items(conn, profile.id, limit, allowed=allowed, hidden=hidden)
    return schemas.ContinueList(
        items=corrections_service.overlay_continue(conn, corrections, profile.id, items)
    )
