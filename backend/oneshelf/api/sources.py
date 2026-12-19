"""E18 GET /sources, E19 PATCH /sources/{id}, E20 GET /sources/{id}/search, E21 POST /sources/gutenberg/catalog/rebuild."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_registry, require_owner, require_profile
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.library.catalog import CatalogService, get_catalog_service, not_found, validation
from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.base import SourceError, SourceRegistry

router = APIRouter()

_MAX_Q = 200
_MAX_URL = 2000


def source_info(registry: SourceRegistry, source_id: str) -> schemas.SourceInfo:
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
        attribution=info.attribution,
        enabled=registry.is_enabled(source_id),
        status=status,
        status_detail=detail if status == "unavailable" else None,
        rated=info.rating_scheme is not None,
        settings=dict(registry.settings(source_id)),
        access_levels=list(info.access_levels),
    )


@router.get("/sources", response_model=schemas.SourceList)
def list_sources(
    _: ProfileRow = Depends(require_profile), registry: SourceRegistry = Depends(get_registry)
) -> schemas.SourceList:
    return schemas.SourceList(items=[source_info(registry, i) for i in registry.ids()])


@router.patch("/sources/{source_id}", response_model=schemas.SourceInfo)
def patch_source(
    source_id: str,
    body: schemas.SourcePatch,
    _: ProfileRow = Depends(require_owner),
    registry: SourceRegistry = Depends(get_registry),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.SourceInfo:
    if source_id not in registry.ids():
        raise not_found("unknown source")
    try:
        registry.apply(
            cast(sqlite3.Connection, conn), source_id, enabled=body.enabled, settings=body.settings
        )
    except ValueError as e:
        key = next(iter(body.settings or {}), "settings")
        raise validation(["body", "settings", key], str(e)) from e
    catalog.search_cache.clear_source(source_id)
    return source_info(registry, source_id)


@router.get("/sources/{source_id}/search", response_model=schemas.SearchPage)
def search(
    source_id: str,
    q: Annotated[str, Query(min_length=1, max_length=_MAX_URL)],
    page: Annotated[int, Query(ge=1, le=50)] = 1,
    lang: Annotated[list[str] | None, Query()] = None,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.SearchPage:
    query = q.strip()
    if not query:
        raise validation(["query", "q"], "must not be empty")
    if len(query) > _MAX_Q and not query.startswith("https://"):
        raise validation(["query", "q"], f"must be at most {_MAX_Q} characters")
    return catalog.search(conn, profile.id, source_id, query, page, lang or [])


@router.post("/sources/gutenberg/catalog/rebuild", status_code=202)
def rebuild_gutenberg(
    _: ProfileRow = Depends(require_owner), registry: SourceRegistry = Depends(get_registry)
) -> JSONResponse:
    if "gutenberg" not in registry.ids():
        raise not_found("unknown source")
    adapter: Any = registry.get("gutenberg")
    rebuild = getattr(adapter, "rebuild", None)
    if rebuild is None:
        raise ApiError(409, "CAPABILITY_UNAVAILABLE", "this source has no catalogue index")
    rebuild()
    return JSONResponse({"status": "building"}, status_code=202)
