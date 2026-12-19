"""E55 GET/PUT /api/settings/files and E56 GET/POST /api/backups (owner only; plan 4.5, P3-5)."""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from oneshelf.api import schemas
from oneshelf.api.deps import get_backup_scheduler, get_conn, require_owner
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection, transaction
from oneshelf.files import household_repo
from oneshelf.files.scheduler import BackupScheduler
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.backup")

router = APIRouter(tags=["files"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Owner = Annotated[ProfileRow, Depends(require_owner)]
Scheduler = Annotated[BackupScheduler, Depends(get_backup_scheduler)]


@router.get("/settings/files", response_model=schemas.FilesSettings)
def get_files_settings(conn: Conn, _: Owner) -> schemas.FilesSettings:
    return schemas.FilesSettings(**asdict(household_repo.get_files_settings(conn)))


@router.put("/settings/files", response_model=schemas.FilesSettings)
def put_files_settings(
    body: schemas.FilesSettings, request: Request, conn: Conn, _: Owner
) -> schemas.FilesSettings:
    # WEBTOON and Tapas are never downloadable (terms): an override for them is not stored
    overrides = {k: v for k, v in body.source_downloads.items() if k not in defaults.DOWNLOADS_NEVER}
    new = household_repo.FilesSettings(**{**body.model_dump(), "source_downloads": overrides})
    old = household_repo.get_files_settings(conn)
    with transaction(conn):
        household_repo.put_files_settings(conn, new)
    if new.downloads_paused != old.downloads_paused:
        _apply_pause(request, new.downloads_paused)
    return schemas.FilesSettings(**asdict(new))


def _apply_pause(request: Request, paused: bool) -> None:
    """The engine reads the floor and the source policy from the database on each decision; the pause is pushed so
    it takes effect now."""
    engine = getattr(request.app.state, "download_engine", None)
    if engine is None:
        return
    try:
        engine.pause() if paused else engine.resume()
    except NotImplementedError:  # P3-2 not merged yet
        log.debug("download engine has no pause yet")


@router.get("/backups", response_model=schemas.BackupList)
def list_backups(_: Owner, scheduler: Scheduler) -> schemas.BackupList:
    return _listing(scheduler)


@router.post("/backups", response_model=schemas.BackupList, status_code=202)
def start_backup(_: Owner, scheduler: Scheduler) -> JSONResponse:
    if not scheduler.run_now():
        raise ApiError(409, "VALIDATION_FAILED", "a backup is already running")
    return JSONResponse(status_code=202, content=_listing(scheduler).model_dump(mode="json"))


def _listing(scheduler: BackupScheduler) -> schemas.BackupList:
    state = scheduler.state()
    return schemas.BackupList(
        items=scheduler.list_items(),
        running=state.running,
        last_error_code=state.last_error_code,
        next_run_at=state.next_run_at,
        location_state=state.location_state,
    )
