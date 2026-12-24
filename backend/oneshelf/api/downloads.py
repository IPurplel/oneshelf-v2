"""E46-E49: the download queue. Routes are thin; the engine and ``files.eligibility`` hold the logic.

Members see and cancel only their own jobs (P-1; another member's job is a 404, never a 403); the owner sees and
cancels all while accounts are off, and only their own once they are on (4.6). Every job shown honours the viewer's hidden sources and content filter (P-9)."""

from __future__ import annotations

import sqlite3
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request

from oneshelf.api.deps import (
    get_caches,
    get_conn,
    get_corrections,
    get_local_index,
    get_registry,
    require_profile,
)
from oneshelf.api.schemas import (
    DownloadRequest,
    DownloadResult,
    DownloadSkip,
    FileJob,
    FileJobList,
)
from oneshelf.core.caches import Caches
from oneshelf.core.errors import ApiError, not_downloadable
from oneshelf.db.connection import LazyConnection, transaction
from oneshelf.files import downloads_repo, eligibility, importer, jobs_repo, limits
from oneshelf.files.downloads import DownloadEngine, JobProgress
from oneshelf.files.household_repo import get_files_settings
from oneshelf.files.jobs_repo import JobRow
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import ContentStore
from oneshelf.library import catalog_read
from oneshelf.profiles import accounts_repo, settings_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry

router = APIRouter(tags=["files"])


def _engine(request: Request) -> DownloadEngine | None:
    engine: DownloadEngine | None = getattr(request.app.state, "download_engine", None)
    return engine


def _store(request: Request) -> ContentStore | None:
    store: ContentStore | None = getattr(request.app.state, "content_store", None)
    return store


def _not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "not found")


class _Viewer:
    """What the viewing profile may see (P-9), memoised per request."""

    def __init__(self, conn: LazyConnection, registry: SourceRegistry, me: ProfileRow) -> None:
        self._conn, self._registry, self._me = conn, registry, me
        self._hidden = settings_repo.get_hidden_sources(conn, me.id)
        self._work: dict[str, bool] = {}

    def sees(self, info: downloads_repo.UnitInfo) -> bool:
        if info.source_id in self._hidden:
            return False
        ok = self._work.get(info.work_id)
        if ok is None:
            work = catalog_read.get_work(self._conn, info.work_id)
            try:
                scheme = self._registry.info(info.source_id).rating_scheme
            except KeyError:
                scheme = None
            allowed = settings_repo.allowed_ratings(self._conn, self._me.id, scheme)
            ok = work is not None and catalog_read.rating_allowed(work.content_rating, allowed)
            self._work[info.work_id] = ok
        return ok


def _schema(
    row: JobRow,
    info: downloads_repo.UnitInfo | None,
    progress: JobProgress | None,
    me: ProfileRow,
    requester: str | None = None,
) -> FileJob:
    title: Any = info.work_title if info is not None else None
    if title is None and row.kind == "import":
        title = (
            importer.stem_of(str(row.import_meta.get("name", ""))) if row.import_meta.get("name") else None
        )
    return FileJob(
        id=row.id,
        kind=row.kind,
        state=row.state,
        wait_reason=row.wait_reason,
        unit_id=row.unit_id,
        work_id=info.work_id if info else None,
        work_title=title if isinstance(title, str) else None,
        unit_label=info.unit_label if info else None,
        unit_number=info.unit_number if info else None,
        unit_volume=info.unit_volume if info else None,
        unit_title=info.unit_title if info else None,
        source_id=info.source_id if info else None,
        pages_done=progress.pages_done if progress else None,
        pages_total=progress.pages_total if progress else None,
        received_bytes=progress.received_bytes if progress else None,
        total_bytes=progress.total_bytes if progress else None,
        attempts=row.attempts,
        next_attempt_at=row.next_attempt_at,
        error_code=row.error_code,
        error_reason=row.error_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
        mine=row.requested_by == me.id,
        requested_by_name=requester,
    )


def _jobs(
    conn: LazyConnection,
    request: Request,
    registry: SourceRegistry,
    me: ProfileRow,
    rows: list[JobRow],
    *,
    check_visibility: bool,
) -> list[FileJob]:
    infos = downloads_repo.unit_infos(conn, [r.unit_id for r in rows if r.unit_id])
    engine = _engine(request)
    progress = engine.progress() if engine is not None else {}
    viewer = _Viewer(conn, registry, me) if check_visibility else None
    names = (  # only the owner sees who asked; a member's list holds their own jobs, no names
        downloads_repo.profile_names(conn, [r.requested_by for r in rows if r.requested_by])
        if me.is_owner
        else {}
    )
    corrections = get_corrections(request).for_profile(
        conn, me.id
    )  # INV-4: the viewer's own titles (phase 5)
    out: list[FileJob] = []
    for row in rows:
        info = infos.get(row.unit_id or "")
        if viewer is not None and info is not None and not viewer.sees(info):
            continue
        job = _schema(row, info, progress.get(row.id), me, names.get(row.requested_by or ""))
        fix = corrections.get(job.work_id) if job.work_id else None
        if fix is not None and fix.title is not None:
            job.work_title = fix.title
        out.append(job)
    return out


def _sees_all(conn: LazyConnection, me: ProfileRow) -> bool:
    """The owner sees the whole queue only while accounts are off; after that everyone, the owner too, sees their
    own downloads (ARCHITECTURE 4.6)."""
    return me.is_owner and not accounts_repo.accounts_on(conn)


@router.get("/files/jobs", response_model=FileJobList)
def list_jobs(
    request: Request,
    scope: Literal["active", "finished"] = "active",
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    registry: SourceRegistry = Depends(get_registry),
) -> FileJobList:
    rows = jobs_repo.list_for(conn, None if _sees_all(conn, me) else me.id, scope)
    engine = _engine(request)
    paused = get_files_settings(conn).downloads_paused or (engine is not None and engine.paused)
    return FileJobList(jobs=_jobs(conn, request, registry, me, rows, check_visibility=True), paused=paused)


@router.post("/files/downloads", response_model=DownloadResult)
def request_downloads(
    request: Request,
    body: DownloadRequest,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    registry: SourceRegistry = Depends(get_registry),
    local_index: LocalIndex = Depends(get_local_index),
    caches: Caches = Depends(get_caches),
) -> DownloadResult:
    settings = get_files_settings(conn)
    if body.unit_ids is not None:
        unit_ids = list(dict.fromkeys(body.unit_ids))
    else:
        unit_ids = _track_units(conn, registry, me, body)
    created: list[JobRow] = []
    skipped: list[DownloadSkip] = []
    eligible: list[str] = []
    for unit_id in unit_ids:
        if len(eligible) >= defaults.DOWNLOAD_REQUEST_MAX_UNITS:
            break
        verdict = eligibility.check(conn, registry, local_index, settings, me.id, unit_id, caches=caches)
        if verdict != "ok":
            skipped.append(DownloadSkip(unit_id=unit_id, reason=verdict))
        else:
            eligible.append(unit_id)
    with transaction(conn):  # one commit (one fsync on the HDD) for the whole request, not one per unit
        allowed = limits.allowance(conn, me.id)
        room = len(eligible) if allowed.units is None else allowed.units
        for unit_id in eligible:
            if len(created) >= room:
                skipped.append(DownloadSkip(unit_id=unit_id, reason="limit"))
                continue
            job = _insert(conn, unit_id, me)
            if job is None:  # lost a race with another request for the same unit
                skipped.append(DownloadSkip(unit_id=unit_id, reason="queued"))
            else:
                created.append(job)
    if not created and skipped and all(s.reason == "source_policy" for s in skipped):
        raise not_downloadable()
    if not created and eligible and allowed.refusal is not None:
        raise limits.refused(allowed.refusal)
    engine = _engine(request)
    if created and engine is not None:
        engine.wake()
    return DownloadResult(
        created=_jobs(conn, request, registry, me, created, check_visibility=False), skipped=skipped
    )


def _insert(conn: LazyConnection, unit_id: str, me: ProfileRow) -> JobRow | None:
    return jobs_repo.insert_download(conn, unit_id, me.id)


def _track_units(
    conn: LazyConnection, registry: SourceRegistry, me: ProfileRow, body: DownloadRequest
) -> list[str]:
    track = catalog_read.get_track(conn, body.track_id or "")
    if track is None or track.source_id in settings_repo.get_hidden_sources(conn, me.id):
        raise _not_found()
    work = catalog_read.get_work(conn, track.work_id)
    try:
        scheme = registry.info(track.source_id).rating_scheme
    except KeyError:  # a source taken out of the app: each unit is skipped as not readable
        scheme = None
    if work is None or not catalog_read.rating_allowed(
        work.content_rating, settings_repo.allowed_ratings(conn, me.id, scheme)
    ):
        raise _not_found()
    read = downloads_repo.read_unit_ids(conn, me.id, track.id) if body.scope == "unread" else set()
    return [u.id for u in catalog_read.list_units(conn, track.id) if u.id not in read]


def _own_job(conn: LazyConnection, me: ProfileRow, job_id: str, *, imports: bool = False) -> JobRow:
    row = jobs_repo.get(conn, job_id)
    if row is None or not (row.requested_by == me.id or row.kind == "import" or _sees_all(conn, me)):
        raise _not_found()  # another member's job does not exist for this profile
    if row.kind == "import" and not (imports and me.is_owner):
        raise _not_found()  # imports are the owner's (O-18); only cancel reaches them
    return row


def _one(
    conn: LazyConnection, request: Request, registry: SourceRegistry, me: ProfileRow, row: JobRow
) -> FileJob:
    return _jobs(conn, request, registry, me, [row], check_visibility=False)[0]


@router.post("/files/jobs/{job_id}/cancel", response_model=FileJob)
def cancel_job(
    job_id: str,
    request: Request,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    registry: SourceRegistry = Depends(get_registry),
) -> FileJob:
    row = _own_job(conn, me, job_id, imports=True)
    if row.kind == "import":
        # Queued or waiting: no byte of it is being handled, so the job and its staging simply go. A running one is
        # either still receiving the upload (the client aborts the request, which cancels it) or being validated.
        if row.state == "running":
            raise ApiError(409, "VALIDATION_FAILED", "the file is being processed")
        if row.state in ("queued", "waiting"):
            store = _store(request)
            if store is not None:
                store.discard_staging(row.id)
            row = jobs_repo.transition(conn, row.id, "cancelled")
        return _one(conn, request, registry, me, row)
    engine = _engine(request)
    if engine is not None:
        row = engine.cancel(conn, row.id)
    elif row.state in ("queued", "running", "waiting"):
        row = jobs_repo.transition(conn, row.id, "cancelled")
    return _one(conn, request, registry, me, row)


@router.post("/files/jobs/{job_id}/retry", response_model=FileJob)
def retry_job(
    job_id: str,
    request: Request,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    registry: SourceRegistry = Depends(get_registry),
) -> FileJob:
    row = _own_job(conn, me, job_id)
    if row.state not in ("failed", "cancelled"):
        raise ApiError(409, "VALIDATION_FAILED", "only a failed or cancelled job can be retried")
    if (refusal := limits.refusal(conn, me.id)) is not None:
        raise limits.refused(refusal)
    try:
        row = jobs_repo.transition(conn, row.id, "queued", attempts=0)
    except sqlite3.IntegrityError as e:  # another active job for the unit holds the partial unique index
        raise ApiError(409, "VALIDATION_FAILED", "the unit already has an active download") from e
    engine = _engine(request)
    if engine is not None:
        engine.wake()
    return _one(conn, request, registry, me, row)
