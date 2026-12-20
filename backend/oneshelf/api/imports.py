"""Phase 3 routes (imports): E54 PUT /files/imports (owner only, O-18).

The body is streamed to ``staging/{job}/upload.part`` on the content disk (never ``/tmp``) with a running byte count;
validation then runs on the ``ImportWorker``. A request that cannot be accepted (no ``Content-Length``, over the cap,
wrong magic, no space, disk unmounted) is answered before or while reading and leaves nothing behind.
"""

from __future__ import annotations

import os
from typing import Any

import anyio.to_thread
from fastapi import APIRouter, Depends, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_content_store, get_import_worker, require_owner
from oneshelf.core import errors
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection, transaction
from oneshelf.files import importer, jobs_repo
from oneshelf.files.importer import ImportWorker
from oneshelf.files.jobs_repo import JobRow
from oneshelf.files.types import ContentStore, StorageFull, StorageUnavailable
from oneshelf.library import catalog_local
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults

router = APIRouter(tags=["files"])

_DIRECTIONS = frozenset({"auto", "ltr", "rtl", "vertical"})
_WRITE_BLOCK = 1 << 20


def job_view(job: JobRow, *, mine: bool, requester: str | None = None) -> schemas.FileJob:
    """An import job as the API shows it (no work/unit labels: the file name stands for the title until done)."""
    meta = job.import_meta
    size = meta.get("size")
    return schemas.FileJob(
        id=job.id,
        kind=job.kind,
        state=job.state,
        wait_reason=job.wait_reason,
        unit_id=job.unit_id,
        work_title=importer.stem_of(str(meta.get("name", ""))),
        total_bytes=size if isinstance(size, int) else None,
        received_bytes=size if isinstance(size, int) and job.state != "queued" else None,
        attempts=job.attempts,
        next_attempt_at=job.next_attempt_at,
        error_code=job.error_code,
        error_reason=job.error_reason,
        created_at=job.created_at,
        updated_at=job.updated_at,
        mine=mine,
        requested_by_name=requester,
    )


def _invalid(msg: str) -> ApiError:
    return ApiError(422, "VALIDATION_FAILED", msg)


def _content_length(request: Request) -> int:
    raw = request.headers.get("content-length")
    if raw is None:
        raise ApiError(411, "VALIDATION_FAILED", "Content-Length is required")
    try:
        length = int(raw)
    except ValueError:
        raise _invalid("bad Content-Length") from None
    if length <= 0:
        raise _invalid("empty body")
    return length


def _fsync_dir(path: Any) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@router.put("/files/imports", status_code=202, response_model=schemas.FileJob)
async def import_file(
    request: Request,
    name: str = Query(min_length=1),
    type: str | None = Query(default=None),  # noqa: A002  (the E54 query parameter is called `type`)
    direction: str | None = Query(default=None),
    language: str | None = Query(default=None),
    work_id: str | None = Query(default=None),
    owner: ProfileRow = Depends(require_owner),
    conn: LazyConnection = Depends(get_conn),
    store: ContentStore = Depends(get_content_store),
    worker: ImportWorker = Depends(get_import_worker),
) -> schemas.FileJob:
    if len(name) > defaults.IMPORT_NAME_MAX_CHARS:
        raise _invalid("name too long")
    fmt = importer.type_for_name(name)
    if fmt is None or (type is not None and type != fmt):
        raise _invalid("the file type is not supported")
    if direction is not None and direction not in _DIRECTIONS:
        raise _invalid("bad direction")
    lang = None
    if language:
        lang = importer.normalise_language(language)
        if lang == "und":
            raise _invalid("bad language")
    length = _content_length(request)
    if length > defaults.IMPORT_MAX_BYTES[fmt]:
        raise errors.import_too_large()
    if work_id is not None:
        track = await run_in_threadpool(catalog_local.local_track_for_work, conn, work_id)
        if track is None:
            raise _invalid("work_id is not a local work")
    try:
        await run_in_threadpool(store.ensure_space, length)
    except StorageUnavailable:
        raise errors.storage_unavailable() from None
    except StorageFull:
        raise errors.storage_full() from None

    meta: dict[str, Any] = {"name": name, "type": fmt, "size": length}
    if direction and direction != "auto":
        meta["direction"] = direction
    if lang:
        meta["language"] = lang
    if work_id:
        meta["work_id"] = work_id

    def create() -> JobRow:
        # 'running' while the bytes arrive, in the same commit as the insert: the worker never sees a half upload
        with transaction(conn):
            job = jobs_repo.insert_import(conn, owner.id, meta)
            return jobs_repo.transition(conn, job.id, "running")

    job = await run_in_threadpool(create)
    code: str | None = "INTERNAL"
    try:
        try:
            dest = (await run_in_threadpool(store.staging_dir, job.id)) / importer.UPLOAD_NAME
        except StorageUnavailable:
            code = "STORAGE_UNAVAILABLE"
            raise errors.storage_unavailable() from None
        await _receive(request, dest, fmt, length)
    except ClientDisconnect:
        # the browser went away mid-upload: nothing is wrong on our side, so no INTERNAL, no traceback
        await run_in_threadpool(_abort, conn, store, job.id, None)
        return Response(status_code=499)  # type: ignore[return-value]
    except BaseException as e:
        code = (
            "IMPORT_TOO_LARGE"
            if isinstance(e, ApiError) and e.code == "IMPORT_TOO_LARGE"
            else ("IMPORT_INVALID" if isinstance(e, ApiError) and e.code == "IMPORT_INVALID" else code)
        )
        await run_in_threadpool(_abort, conn, store, job.id, code)
        raise
    queued = await run_in_threadpool(jobs_repo.transition, conn, job.id, "queued")
    worker.kick()
    return job_view(queued, mine=True, requester=owner.name)


def _abort(conn: Any, store: ContentStore, job_id: str, code: str | None) -> None:
    store.discard_staging(job_id)
    jobs_repo.transition(conn, job_id, "cancelled", error_code=code)


async def _receive(request: Request, dest: Any, fmt: str, length: int) -> None:
    """Write the body to ``dest`` in 1 MiB blocks off the event loop; enforce the declared length and the magic."""
    received = 0
    head = b""
    need = len(importer.MAGIC[fmt])
    buf = bytearray()
    f = await run_in_threadpool(open, dest, "wb")
    try:
        async for chunk in request.stream():
            received += len(chunk)
            if received > length:
                raise errors.import_too_large()
            if len(head) < need:
                head += chunk[: need - len(head)]
                if len(head) >= need and not importer.magic_ok(fmt, head):
                    raise errors.import_invalid("type_mismatch")
            buf += chunk
            if len(buf) >= _WRITE_BLOCK:
                await anyio.to_thread.run_sync(f.write, bytes(buf))
                buf.clear()
        if received != length:
            raise errors.import_invalid("incomplete_upload")
        if len(head) < need or not importer.magic_ok(fmt, head):
            raise errors.import_invalid("type_mismatch")
        await anyio.to_thread.run_sync(f.write, bytes(buf))
        await anyio.to_thread.run_sync(f.flush)
        await anyio.to_thread.run_sync(os.fsync, f.fileno())
    finally:
        await anyio.to_thread.run_sync(f.close)
    await run_in_threadpool(_fsync_dir, dest.parent)
