"""Per-work private note service (E88)."""

from __future__ import annotations

import unicodedata
from typing import Any

from oneshelf.api import schemas
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.organise import notes_repo, visibility


def _empty(work_id: str) -> schemas.Note:
    return schemas.Note(work_id=work_id, text="", revision=0, updated_at=None)


def _note(row: notes_repo.NoteRow | None, work_id: str) -> schemas.Note:
    if row is None or row.body == notes_repo.TOMBSTONE:
        return _empty(work_id)
    return schemas.Note(work_id=work_id, text=row.body, revision=row.revision, updated_at=row.updated_at)


def get(conn: Any, profile_id: str, work_id: str) -> schemas.Note:
    visibility.require_work(conn, profile_id, work_id)
    return _note(notes_repo.get(conn, profile_id, work_id), work_id)


def _conflict() -> ApiError:
    return ApiError(409, "EDIT_CONFLICT", "the note changed; reload it")


def put(conn: Any, profile_id: str, work_id: str, body: schemas.NoteWrite) -> schemas.Note:
    visibility.require_work(conn, profile_id, work_id)
    text = unicodedata.normalize("NFC", body.text)  # line breaks and inner whitespace kept
    blank = not text.strip()
    base = body.base_revision
    with transaction(conn):
        current = notes_repo.get(conn, profile_id, work_id)
        deleted = current is not None and current.body == notes_repo.TOMBSTONE
        if (0 if current is None or deleted else current.revision) != base:
            raise _conflict()
        if blank:
            if current is not None and not deleted:
                notes_repo.delete(conn, profile_id, work_id, base)
            return _empty(work_id)
        now = clock.now_iso()
        ok = (
            notes_repo.insert(conn, profile_id, work_id, text, now)
            if current is None
            else notes_repo.update(conn, profile_id, work_id, text, current.revision, now)
        )
        if not ok:
            raise _conflict()
        return _note(notes_repo.get(conn, profile_id, work_id), work_id)
