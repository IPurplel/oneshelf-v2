"""E85-E87 tags."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, require_profile
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import tags
from oneshelf.profiles.models import ProfileRow

router = APIRouter(tags=["tags"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Profile = Annotated[ProfileRow, Depends(require_profile)]


@router.get("/tags", response_model=schemas.TagList)
def list_tags(conn: Conn, profile: Profile) -> schemas.TagList:
    return tags.list_tags(conn, profile.id)


@router.post("/tags", response_model=schemas.Tag, status_code=201)
def create_tag(body: schemas.TagCreate, response: Response, conn: Conn, profile: Profile) -> schemas.Tag:
    tag, created = tags.create(conn, profile.id, body)
    if not created:
        response.status_code = 200
    return tag


@router.patch("/tags/{tag_id}", response_model=schemas.Tag)
def rename_tag(tag_id: str, body: schemas.TagPatch, conn: Conn, profile: Profile) -> schemas.Tag:
    return tags.rename(conn, profile.id, tag_id, body)


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: str, conn: Conn, profile: Profile) -> Response:
    tags.delete(conn, profile.id, tag_id)
    return Response(status_code=204)


@router.get("/works/{work_id}/tags", response_model=schemas.WorkTags)
def get_work_tags(work_id: str, conn: Conn, profile: Profile) -> schemas.WorkTags:
    return tags.of_work(conn, profile.id, work_id)


@router.put("/works/{work_id}/tags", response_model=schemas.WorkTags)
def put_work_tags(
    work_id: str, body: schemas.WorkTagsWrite, conn: Conn, profile: Profile
) -> schemas.WorkTags:
    return tags.set_work_tags(conn, profile.id, work_id, body)
