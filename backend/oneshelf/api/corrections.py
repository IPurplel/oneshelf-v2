"""E96 GET/PUT/DELETE /works/{work_id}/correction (P5-5). Thin: logic in organise/corrections_service.py."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_corrections, require_profile
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import corrections_service
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow

router = APIRouter(tags=["corrections"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Profile = Annotated[ProfileRow, Depends(require_profile)]
Store = Annotated[CorrectionStore, Depends(get_corrections)]


@router.get("/works/{work_id}/correction", response_model=schemas.WorkCorrection)
def get_correction(work_id: str, conn: Conn, profile: Profile, store: Store) -> schemas.WorkCorrection:
    return corrections_service.get(conn, store, profile.id, work_id)


@router.put("/works/{work_id}/correction", response_model=schemas.WorkCorrection)
def put_correction(
    work_id: str, body: schemas.WorkCorrectionWrite, conn: Conn, profile: Profile, store: Store
) -> schemas.WorkCorrection:
    return corrections_service.put(conn, store, profile.id, work_id, body)


@router.delete("/works/{work_id}/correction", status_code=204)
def delete_correction(work_id: str, conn: Conn, profile: Profile, store: Store) -> Response:
    corrections_service.delete(conn, store, profile.id, work_id)
    return Response(status_code=204)
