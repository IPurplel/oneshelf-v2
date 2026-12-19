"""Progress routes E35-E39."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_registry, require_profile
from oneshelf.core.errors import problem_response
from oneshelf.db.connection import LazyConnection
from oneshelf.profiles import settings_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.progress import service
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry

router = APIRouter(tags=["progress"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Profile = Annotated[ProfileRow, Depends(require_profile)]


@router.get("/progress/units/{unit_id}", response_model=schemas.Progress)
def get_unit_progress(unit_id: str, conn: Conn, profile: Profile) -> schemas.Progress:
    return service.get(conn, profile.id, unit_id)


@router.put("/progress/units/{unit_id}", response_model=schemas.Progress)
def put_unit_progress(
    unit_id: str, body: schemas.ProgressWrite, conn: Conn, profile: Profile
) -> schemas.Progress | JSONResponse:
    try:
        return service.write(conn, profile.id, unit_id, body)
    except service.ProgressConflict as e:
        return problem_response(
            409,
            "PROGRESS_CONFLICT",
            "the progress changed on another device",
            current=e.current.model_dump(mode="json"),
        )


@router.post("/progress/units/{unit_id}/read", response_model=schemas.Progress)
def mark_unit(unit_id: str, body: schemas.MarkRead, conn: Conn, profile: Profile) -> schemas.Progress:
    return service.mark(conn, profile.id, unit_id, body.read)


@router.get("/progress/works/{work_id}", response_model=schemas.WorkProgress)
def get_work_progress(work_id: str, conn: Conn, profile: Profile) -> schemas.WorkProgress:
    return service.work_progress(conn, profile.id, work_id)


@router.get("/progress/continue", response_model=schemas.ContinueList)
def continue_list(
    conn: Conn,
    profile: Profile,
    registry: Annotated[SourceRegistry, Depends(get_registry)],
    limit: Annotated[int, Query(ge=1, le=50)] = defaults.CONTINUE_LIMIT,
) -> schemas.ContinueList:
    # 'mangadex' is the only rating scheme in phase 1: every non-NULL works.content_rating belongs to it
    allowed = settings_repo.allowed_ratings(conn, profile.id, "mangadex")
    hidden = settings_repo.get_hidden_sources(conn, profile.id)  # O-8
    return schemas.ContinueList(
        items=service.continue_items(conn, profile.id, limit, allowed=allowed, hidden=hidden)
    )
