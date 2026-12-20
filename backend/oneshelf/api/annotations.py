"""E89-E92 bookmarks and highlights (P5-3). Thin routes; logic in ``organise.annotations``."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, require_profile
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import annotations as service
from oneshelf.profiles.models import ProfileRow

router = APIRouter(tags=["annotations"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Profile = Annotated[ProfileRow, Depends(require_profile)]


@router.get("/units/{unit_id}/annotations", response_model=schemas.UnitAnnotations)
def unit_annotations(unit_id: str, conn: Conn, profile: Profile) -> schemas.UnitAnnotations:
    return service.unit_annotations(conn, profile.id, unit_id)


@router.get("/works/{work_id}/annotations", response_model=schemas.WorkAnnotations)
def work_annotations(work_id: str, conn: Conn, profile: Profile) -> schemas.WorkAnnotations:
    return service.work_annotations(conn, profile.id, work_id)


@router.post("/units/{unit_id}/bookmarks", response_model=schemas.Bookmark, status_code=201)
def create_bookmark(
    unit_id: str, body: schemas.BookmarkCreate, response: Response, conn: Conn, profile: Profile
) -> schemas.Bookmark:
    out, created = service.create_bookmark(conn, profile.id, unit_id, body)
    response.status_code = 201 if created else 200
    return out


@router.patch("/bookmarks/{bookmark_id}", response_model=schemas.Bookmark)
def patch_bookmark(
    bookmark_id: str, body: schemas.BookmarkPatch, conn: Conn, profile: Profile
) -> schemas.Bookmark:
    return service.patch_bookmark(conn, profile.id, bookmark_id, body)


@router.delete("/bookmarks/{bookmark_id}", status_code=204)
def delete_bookmark(bookmark_id: str, conn: Conn, profile: Profile) -> Response:
    service.delete_bookmark(conn, profile.id, bookmark_id)
    return Response(status_code=204)


@router.post("/units/{unit_id}/highlights", response_model=schemas.Highlight, status_code=201)
def create_highlight(
    unit_id: str, body: schemas.HighlightCreate, response: Response, conn: Conn, profile: Profile
) -> schemas.Highlight:
    out, created = service.create_highlight(conn, profile.id, unit_id, body)
    response.status_code = 201 if created else 200
    return out


@router.patch("/highlights/{highlight_id}", response_model=schemas.Highlight)
def patch_highlight(
    highlight_id: str, body: schemas.HighlightPatch, conn: Conn, profile: Profile
) -> schemas.Highlight:
    return service.patch_highlight(conn, profile.id, highlight_id, body)


@router.delete("/highlights/{highlight_id}", status_code=204)
def delete_highlight(highlight_id: str, conn: Conn, profile: Profile) -> Response:
    service.delete_highlight(conn, profile.id, highlight_id)
    return Response(status_code=204)
