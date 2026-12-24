"""E22 POST /works/resolve, E23 GET /works/{id}, E24 languages, E25 POST /works/{id}/tracks, E26 units, E27 refresh,
E44 GET/PUT /tracks/{id}/preferences."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_corrections, get_fetcher, get_local_index, require_profile
from oneshelf.db.connection import LazyConnection
from oneshelf.files.local_index import LocalIndex
from oneshelf.library.catalog import CatalogService, get_catalog_service
from oneshelf.organise import corrections_service
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.reader.local import local_state, track_local_units

router = APIRouter()


def _with_local(out: schemas.UnitList, index: LocalIndex) -> schemas.UnitList:
    for u in out.units:
        u.local = local_state(index, u.id)
        if u.local == "ready":
            u.availability = (
                "available"  # it opens from the server's own file, whatever the source says (INV-11)
            )
    return out


@router.post("/works/resolve", response_model=schemas.ResolveResponse)
def resolve(
    body: schemas.ResolveRequest,
    response: Response,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.ResolveResponse:
    out, created = catalog.resolve(conn, profile.id, body)
    if created:
        response.status_code = 201
    return out


@router.get("/works/{work_id}", response_model=schemas.WorkDetail)
def work_detail(
    work_id: str,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
    corrections: CorrectionStore = Depends(get_corrections),
    index: LocalIndex = Depends(get_local_index),
) -> schemas.WorkDetail:
    detail = catalog.work_detail(conn, profile.id, work_id)
    for t in detail.tracks:
        t.local_units = track_local_units(conn, index, t.id)  # memory only (INV-11)
    return corrections_service.overlay_work_detail(conn, corrections, profile.id, detail)  # E96 overlay


@router.get("/works/{work_id}/languages", response_model=schemas.WorkLanguages)
def work_languages(
    work_id: str,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.WorkLanguages:
    return catalog.work_languages(conn, profile.id, work_id)


@router.post("/works/{work_id}/tracks", response_model=schemas.Track)
def add_track(
    work_id: str,
    body: schemas.TrackCreate,
    response: Response,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
    index: LocalIndex = Depends(get_local_index),
) -> schemas.Track:
    track, created = catalog.add_track(conn, profile.id, work_id, body)
    track.local_units = track_local_units(conn, index, track.id)
    if created:
        response.status_code = 201
    return track


@router.get("/tracks/{track_id}/units", response_model=schemas.UnitList)
def units(
    track_id: str,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
    index: LocalIndex = Depends(get_local_index),
) -> schemas.UnitList:
    return _with_local(catalog.units(conn, profile.id, track_id), index)


@router.post("/tracks/{track_id}/refresh", response_model=schemas.UnitList)
def refresh(
    track_id: str,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
    index: LocalIndex = Depends(get_local_index),
) -> schemas.UnitList:
    return _with_local(catalog.units(conn, profile.id, track_id, force=True), index)


@router.get("/tracks/{track_id}/preferences", response_model=schemas.TrackPreferences)
def get_track_preferences(
    track_id: str,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.TrackPreferences:
    return catalog.track_preferences(conn, profile.id, track_id)


@router.put("/tracks/{track_id}/preferences", response_model=schemas.TrackPreferences)
def put_track_preferences(
    track_id: str,
    body: schemas.TrackPreferencesWrite,
    profile: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    fetcher: ReaderFetcher = Depends(get_fetcher),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.TrackPreferences:
    out = catalog.set_track_preferences(conn, profile.id, track_id, body)
    fetcher.unit_memo.clear()  # memoised neighbours / next-unit warm-up must follow the new preference (as E45)
    return out
