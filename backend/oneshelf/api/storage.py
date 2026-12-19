"""E50-E53: storage status, adopt, delete local files (owner only; plan 4.5). Deleting files never touches the
shelf, progress or units (INV-10) and is refused while the content root is not mounted (INV-18)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn as _get_conn
from oneshelf.api.deps import (
    get_content_store,
    get_storage_roots,
    require_owner,
)
from oneshelf.core import errors
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.files import content_repo
from oneshelf.files.content import ContentStoreImpl
from oneshelf.files.storage import KINDS, AdoptRefused, StorageRoots
from oneshelf.files.types import ContentStore, RootKind, RootStatus, StorageUnavailable
from oneshelf.library import catalog_local
from oneshelf.profiles.models import ProfileRow

router = APIRouter(tags=["files"])

Conn = Annotated[LazyConnection, Depends(_get_conn)]
Owner = Annotated[ProfileRow, Depends(require_owner)]
Roots = Annotated[StorageRoots, Depends(get_storage_roots)]
Store = Annotated[ContentStore, Depends(get_content_store)]


def _root(s: RootStatus) -> schemas.StorageRoot:
    return schemas.StorageRoot(kind=s.kind, state=s.state, free_bytes=s.free_bytes, total_bytes=s.total_bytes)


@router.get("/storage", response_model=schemas.StorageStatus)
def get_storage(conn: Conn, _: Owner, roots: Roots, store: Store) -> schemas.StorageStatus:
    roots.refresh()  # four tiny marker reads; the listeners stay on the recheck thread
    files, size = content_repo.content_summary(conn)
    strays = len(store.strays) if isinstance(store, ContentStoreImpl) else 0
    return schemas.StorageStatus(
        roots=[_root(roots.status(k)) for k in KINDS], content_files=files, content_bytes=size, strays=strays
    )


@router.post("/storage/{kind}/adopt", response_model=schemas.StorageRoot)
def adopt_root(kind: RootKind, _: Owner, roots: Roots) -> schemas.StorageRoot:
    try:
        return _root(roots.adopt(kind))
    except AdoptRefused as e:
        raise ApiError(409, "VALIDATION_FAILED", "this root cannot be adopted", reason=e.reason) from None


def _forget_local(request: Request, conn: Conn, unit_id: str) -> None:
    """An imported file has no other source: its catalogue rows go with it unless a profile references them
    (``catalog_local.prune_after_file_delete``); the in-memory title index follows."""
    key = catalog_local.prune_after_file_delete(conn, unit_id)
    titles = getattr(request.app.state, "local_titles", None)
    if key is not None and titles is not None:
        titles.reload_work(conn, key)


@router.delete("/files/units/{unit_id}", status_code=204)
def delete_unit_file(unit_id: str, request: Request, conn: Conn, _: Owner, store: Store) -> Response:
    try:
        deleted = store.delete(conn, unit_id)
    except StorageUnavailable:
        raise errors.storage_unavailable() from None
    if not deleted:
        raise ApiError(404, "NOT_FOUND", "not found")
    _forget_local(request, conn, unit_id)
    return Response(status_code=204)


@router.delete("/files/works/{work_id}", response_model=schemas.DeleteFilesResult)
def delete_work_files(
    work_id: str, request: Request, conn: Conn, _: Owner, store: Store
) -> schemas.DeleteFilesResult:
    if not content_repo.work_exists(conn, work_id):
        raise ApiError(404, "NOT_FOUND", "not found")
    deleted = 0
    try:
        for unit_id in content_repo.local_unit_ids_for_work(conn, work_id):
            if store.delete(conn, unit_id):  # one journal op per file
                deleted += 1
                _forget_local(request, conn, unit_id)
    except StorageUnavailable:
        raise errors.storage_unavailable() from None
    return schemas.DeleteFilesResult(deleted=deleted)
