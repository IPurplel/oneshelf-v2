"""E88 notes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, require_profile
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import notes
from oneshelf.profiles.models import ProfileRow

router = APIRouter(tags=["notes"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Profile = Annotated[ProfileRow, Depends(require_profile)]


@router.get("/works/{work_id}/note", response_model=schemas.Note)
def get_note(work_id: str, conn: Conn, profile: Profile) -> schemas.Note:
    return notes.get(conn, profile.id, work_id)


@router.put("/works/{work_id}/note", response_model=schemas.Note)
def put_note(work_id: str, body: schemas.NoteWrite, conn: Conn, profile: Profile) -> schemas.Note:
    return notes.put(conn, profile.id, work_id, body)
