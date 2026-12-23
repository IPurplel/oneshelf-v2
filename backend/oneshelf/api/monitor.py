"""E120-E127: the owner's monitoring page (ARCHITECTURE 4.7). To anyone else none of it exists (404).

It shows what each account uses, never what anyone reads; people added by someone else are only a number."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from oneshelf.api import schemas
from oneshelf.api.deps import (
    SESSION_COOKIE,
    client_address,
    current_session,
    get_conn,
    get_content_store,
    get_pin_guard,
    get_sessions,
    get_storage_roots,
    require_owner,
    require_profile,
)
from oneshelf.api.storage import forget_local
from oneshelf.core import clock, errors
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection, transaction
from oneshelf.files import content_repo, jobs_repo, limits, limits_repo
from oneshelf.files.household_repo import get_files_settings
from oneshelf.files.storage import StorageRoots
from oneshelf.files.types import ContentStore, StorageUnavailable
from oneshelf.profiles import service
from oneshelf.profiles.models import ProfileRow, SessionView
from oneshelf.profiles.monitor_gate import MonitorGate
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore, hash_token
from oneshelf.settings import defaults

router = APIRouter(prefix="/monitor", tags=["monitor"])


def _gate(request: Request) -> MonitorGate:
    gate: MonitorGate = request.app.state.monitor_gate
    return gate


def _token_hash(request: Request) -> str:
    return hash_token(request.cookies.get(SESSION_COOKIE) or "")


def _owner(
    request: Request,
    session: SessionView | None = Depends(current_session),
    profile: ProfileRow = Depends(require_profile),
) -> ProfileRow:
    if not profile.is_owner:
        raise ApiError(404, "NOT_FOUND", "not found")
    return require_owner(request, session, profile)


def _opened(
    request: Request,
    owner: ProfileRow = Depends(_owner),
    session: SessionView | None = Depends(current_session),
) -> ProfileRow:
    pin_at = session.pin_verified_at if session is not None else None
    if not _gate(request).is_open(_token_hash(request), session_pin_at=pin_at):
        raise ApiError(401, "MONITOR_LOCKED", "type the PIN to open this page", profile_id=owner.id)
    return owner


Owner = Annotated[ProfileRow, Depends(_owner)]
Opened = Annotated[ProfileRow, Depends(_opened)]
Conn = Annotated[LazyConnection, Depends(get_conn)]
Sessions = Annotated[SessionStore, Depends(get_sessions)]
Store = Annotated[ContentStore, Depends(get_content_store)]


@router.post("/unlock", status_code=204)
def unlock(
    data: schemas.MonitorUnlock,
    request: Request,
    owner: Owner,
    conn: Conn,
    guard: Annotated[PinGuard, Depends(get_pin_guard)],
) -> Response:
    service.verify_owner_pin(conn, guard, owner.id, data.pin, client_address(request))
    _gate(request).open(_token_hash(request))
    return Response(status_code=204)


@router.post("/lock", status_code=204)
def lock(request: Request, _: Owner) -> Response:
    _gate(request).close(_token_hash(request))
    return Response(status_code=204)


# ---- reading ------------------------------------------------------------------------------------------
def _last_active(conn: Any, sessions: SessionStore) -> dict[str, str]:
    """Newest sign of life per account: a request (kept in memory until it is flushed) or a saved position."""
    out = limits_repo.last_progress(conn)
    live = sessions.activity()
    for account_id, token_hash, stored in limits_repo.last_seen(conn):
        at = max(stored, live.get(token_hash, ""))
        if at > out.get(account_id, ""):
            out[account_id] = at
    return out


def _account(row: limits_repo.AccountRow, last_active: str | None) -> schemas.MonitorAccount:
    return schemas.MonitorAccount(
        id=row.id,
        name=row.name,
        avatar=row.avatar,
        color=row.color,
        username=row.username,
        is_owner=row.is_owner,
        created_at=row.created_at,
        added_people=row.added_people,
        devices=row.devices,
        last_active_at=last_active,
        files=row.files,
        used_bytes=row.used_bytes,
        downloads_24h=row.saved_recently + row.active_downloads,
        active_downloads=row.active_downloads,
        storage_gib=row.limits.storage_gib,
        downloads_per_day=row.limits.downloads_per_day,
        downloads_blocked=row.limits.downloads_blocked,
        suspended=row.limits.suspended,
    )


def _defaults(value: limits_repo.LimitDefaults) -> schemas.MonitorDefaults:
    return schemas.MonitorDefaults(
        storage_gib=value.storage_gib,
        downloads_per_day=value.downloads_per_day,
        others_total_gib=value.others_total_gib,
    )


@router.get("", response_model=schemas.Monitor)
def get_monitor(
    request: Request,
    _: Opened,
    conn: Conn,
    sessions: Sessions,
    roots: Annotated[StorageRoots, Depends(get_storage_roots)],
) -> schemas.Monitor:
    seen = _last_active(conn, sessions)
    accounts = limits_repo.list_accounts(conn, limits.window_start())
    disk = roots.status("content")
    files, size = limits_repo.used(conn, None)
    engine = getattr(request.app.state, "download_engine", None)
    return schemas.Monitor(
        now=clock.now_iso(),
        disk_free_bytes=disk.free_bytes,
        disk_total_bytes=disk.total_bytes,
        saved_bytes=content_repo.content_summary(conn)[1],
        others_bytes=limits_repo.others_bytes(conn),
        downloads_paused=get_files_settings(conn).downloads_paused
        or bool(engine is not None and engine.paused),
        defaults=_defaults(limits_repo.get_defaults(conn)),
        accounts=[_account(a, seen.get(a.id)) for a in accounts],
        deleted_accounts=schemas.MonitorDeleted(files=files, bytes=size),
    )


# ---- stepping in ----------------------------------------------------------------------------------------
@router.put("/defaults", response_model=schemas.MonitorDefaults)
def put_defaults(data: schemas.MonitorDefaults, _: Opened, conn: Conn) -> schemas.MonitorDefaults:
    limits_repo.put_defaults(conn, limits_repo.LimitDefaults(**data.model_dump()))
    return data


def _limitable(conn: Any, account_id: str) -> None:
    if not limits_repo.is_limitable(conn, account_id):
        raise ApiError(404, "NOT_FOUND", "account not found")


def _cancel(request: Request, conn: Any, account_id: str) -> int:
    engine = getattr(request.app.state, "download_engine", None)
    ids = limits_repo.active_job_ids(conn, account_id)
    for job_id in ids:
        if engine is not None:
            engine.cancel(conn, job_id)
        else:
            jobs_repo.transition(conn, job_id, "cancelled")
    return len(ids)


@router.put("/accounts/{account_id}", response_model=schemas.MonitorLimits)
def put_limits(
    account_id: str, data: schemas.MonitorLimits, request: Request, _: Opened, conn: Conn, sessions: Sessions
) -> schemas.MonitorLimits:
    """Blocking downloads or the whole account also cancels what it has waiting. Nothing it owns is deleted."""
    with transaction(conn):
        _limitable(conn, account_id)
        limits_repo.put(conn, account_id, limits_repo.AccountLimits(**data.model_dump()))
    sessions.invalidate_all()  # the account and the people it added, on every browser, at once
    if data.downloads_blocked or data.suspended:
        _cancel(request, conn, account_id)
    return data


@router.post("/accounts/{account_id}/cancel-downloads", response_model=schemas.MonitorCancelled)
def cancel_downloads(account_id: str, request: Request, _: Opened, conn: Conn) -> schemas.MonitorCancelled:
    _limitable(conn, account_id)
    return schemas.MonitorCancelled(cancelled=_cancel(request, conn, account_id))


def _delete_files(
    request: Request, conn: LazyConnection, store: ContentStore, account_id: str | None
) -> schemas.MonitorFilesDeleted:
    """A few files per call (each costs fsyncs on the HDD); the page asks again until none remain. Shelves and reading
    positions are not touched (INV-10)."""
    deleted = 0
    try:
        for unit_id in limits_repo.unit_ids(conn, account_id, defaults.MONITOR_DELETE_BATCH):
            if store.delete(conn, unit_id):
                deleted += 1
                forget_local(request, conn, unit_id)
    except StorageUnavailable:
        raise errors.storage_unavailable() from None
    # nothing could be deleted: say so instead of having the page ask for ever
    remaining = limits_repo.used(conn, account_id)[0] if deleted else 0
    return schemas.MonitorFilesDeleted(deleted=deleted, remaining=remaining)


@router.post("/accounts/{account_id}/delete-files", response_model=schemas.MonitorFilesDeleted)
def delete_files(
    account_id: str, request: Request, _: Opened, conn: Conn, store: Store
) -> schemas.MonitorFilesDeleted:
    _limitable(conn, account_id)
    return _delete_files(request, conn, store, account_id)


@router.post("/deleted-accounts/delete-files", response_model=schemas.MonitorFilesDeleted)
def delete_orphaned_files(
    request: Request, _: Opened, conn: Conn, store: Store
) -> schemas.MonitorFilesDeleted:
    return _delete_files(request, conn, store, None)
