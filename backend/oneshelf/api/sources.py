"""E18 GET /sources, E19 PATCH /sources/{id}, E20 GET /sources/{id}/search, E21 POST /sources/{id}/catalog/rebuild,
E43 GET /sources/{id}/latest."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_fetcher, get_registry, require_owner, require_profile
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection, transaction
from oneshelf.files import household_repo
from oneshelf.files.household_repo import FilesSettings
from oneshelf.library import catalog_write
from oneshelf.library.catalog import CatalogService, get_catalog_service, not_found, validation
from oneshelf.library.latest import LatestService, get_latest_service
from oneshelf.profiles import settings_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError, SourceRegistry

router = APIRouter()

_MAX_Q = 200
_MAX_URL = 2000


def source_info(
    registry: SourceRegistry, source_id: str, files_settings: FilesSettings | None = None
) -> schemas.SourceInfo:
    info = registry.info(source_id)
    status: str = "ok"
    detail: str | None = None
    if not registry.is_enabled(source_id):
        status = "disabled"
    else:
        try:
            adapter = registry.get(source_id)
            state, detail = adapter.status()
            if state == "unavailable":
                status = "unavailable"
            elif getattr(adapter, "catalog_building", False):
                status, detail = "catalog_building", None
        except SourceError:
            status = "disabled"
    return schemas.SourceInfo(
        id=info.id,
        name=info.name,
        kinds=list(info.kinds),
        languages=None if info.languages is None else list(info.languages),
        capabilities=sorted(info.capabilities),
        homepage_url=info.homepage_url,
        search_url=info.search_url,
        attribution=info.attribution,
        enabled=registry.is_enabled(source_id),
        status=status,
        status_detail=detail if status == "unavailable" else None,
        rated=info.rating_scheme is not None,
        settings=dict(registry.settings(source_id)),
        access_levels=list(info.access_levels),
        downloads=household_repo.download_policy(files_settings or FilesSettings(), source_id),
    )


@router.get("/sources", response_model=schemas.SourceList)
def list_sources(
    include_hidden: bool = False,
    profile: ProfileRow = Depends(require_profile),
    registry: SourceRegistry = Depends(get_registry),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.SourceList:
    """O-8: sources the owner hid from this profile are omitted. ``include_hidden=true`` is honoured only for the
    owner's own (PIN-unlocked) session, so the owner can still list and un-hide them in settings."""
    hidden = settings_repo.get_hidden_sources(conn, profile.id)
    if include_hidden and profile.is_owner:
        hidden = frozenset()
    files_settings = household_repo.get_files_settings(conn)
    return schemas.SourceList(
        items=[source_info(registry, i, files_settings) for i in registry.ids() if i not in hidden]
    )


@router.patch("/sources/{source_id}", response_model=schemas.SourceInfo)
def patch_source(
    source_id: str,
    body: schemas.SourcePatch,
    _: ProfileRow = Depends(require_owner),
    registry: SourceRegistry = Depends(get_registry),
    catalog: CatalogService = Depends(get_catalog_service),
    fetcher: ReaderFetcher = Depends(get_fetcher),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.SourceInfo:
    if source_id not in registry.ids():
        raise not_found("unknown source")
    access_before = registry.settings(source_id).get("access")
    try:
        registry.apply(
            cast(sqlite3.Connection, conn), source_id, enabled=body.enabled, settings=body.settings
        )
    except ValueError as e:
        key = next(iter(body.settings or {}), "settings")
        raise validation(["body", "settings", key], str(e)) from e
    if registry.settings(source_id).get("access") != access_before:
        # the access level decides each unit's availability: re-list every track of the source on the next E26
        with transaction(conn):
            catalog_write.mark_source_stale(conn, source_id)
        fetcher.unit_memo.clear()  # the reader's per-unit decisions follow the new access level at once
    catalog.invalidate_source(source_id)
    return source_info(registry, source_id, household_repo.get_files_settings(conn))


@router.get("/sources/{source_id}/search", response_model=schemas.SearchPage)
def search(
    source_id: str,
    q: Annotated[str, Query(max_length=_MAX_URL)] = "",
    page: Annotated[int, Query(ge=1, le=50)] = 1,
    lang: Annotated[list[str] | None, Query()] = None,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.SearchPage:
    query = q.strip()
    if (
        not query and source_id != "local"
    ):  # "My files" lists every local work for an empty query (add to a work)
        raise validation(["query", "q"], "must not be empty")
    if len(query) > _MAX_Q and not query.startswith("https://"):
        raise validation(["query", "q"], f"must be at most {_MAX_Q} characters")
    return catalog.search(conn, profile.id, source_id, query, page, lang or [])


@router.get("/sources/{source_id}/latest", response_model=schemas.SearchPage)
def latest(
    source_id: str,
    page: Annotated[int, Query(ge=1, le=defaults.LATEST_MAX_PAGE)] = 1,
    profile: ProfileRow = Depends(require_profile),
    service: LatestService = Depends(get_latest_service),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.SearchPage:
    return service.latest(conn, profile.id, source_id, page)


@router.post("/sources/{source_id}/catalog/rebuild", status_code=202)
def rebuild_catalog(
    source_id: str,
    _: ProfileRow = Depends(require_owner),
    registry: SourceRegistry = Depends(get_registry),
) -> JSONResponse:
    if source_id not in registry.ids():
        raise not_found("unknown source")
    adapter: Any = registry.get(source_id)
    rebuild = getattr(adapter, "rebuild", None)
    if rebuild is None:
        raise ApiError(409, "CAPABILITY_UNAVAILABLE", "this source has no catalogue index")
    rebuild()
    return JSONResponse({"status": "building"}, status_code=202)
