"""E96 logic: read, replace and delete a profile's metadata correction of one work (P5-5).

Every call first asks ``visibility.require_work`` (a work the profile may not see is a 404). Writes commit, then
drop the profile's memo so the next read reloads (INV-4: the catalogue never writes ``work_corrections``).
"""

from __future__ import annotations

from typing import Any

from oneshelf.api.schemas import (
    ContinueItem,
    ReaderContext,
    WorkCorrection,
    WorkCorrectionWrite,
    WorkDetail,
)
from oneshelf.db.connection import transaction
from oneshelf.library import catalog_read
from oneshelf.organise import corrections_repo, visibility
from oneshelf.organise.corrections import CorrectionStore, corrected_direction, overlay_summary
from oneshelf.organise.corrections_repo import CorrectionRow


def _view(work: catalog_read.WorkRow, row: CorrectionRow | None) -> WorkCorrection:
    return WorkCorrection(
        work_id=work.id,
        title=None if row is None else row.title,
        content_type=None if row is None else row.content_type,
        reading_direction=None if row is None else row.reading_direction,
        source_title=work.title,
        source_content_type=work.content_type,
        updated_at=None if row is None else row.updated_at,
    )


def get(conn: Any, store: CorrectionStore, profile_id: str, work_id: str) -> WorkCorrection:
    work = visibility.require_work(conn, profile_id, work_id)
    return _view(work, store.get(conn, profile_id, work_id))


def put(
    conn: Any, store: CorrectionStore, profile_id: str, work_id: str, body: WorkCorrectionWrite
) -> WorkCorrection:
    work = visibility.require_work(conn, profile_id, work_id)
    try:
        with transaction(conn):
            corrections_repo.upsert(
                conn,
                profile_id,
                work_id,
                title=body.title,
                content_type=body.content_type,
                reading_direction=body.reading_direction,
            )
    finally:
        store.invalidate(profile_id)
    return _view(work, corrections_repo.get(conn, profile_id, work_id))


def delete(conn: Any, store: CorrectionStore, profile_id: str, work_id: str) -> None:
    visibility.require_work(conn, profile_id, work_id)
    try:
        with transaction(conn):
            corrections_repo.delete(conn, profile_id, work_id)
    finally:
        store.invalidate(profile_id)


# ---- overlay of phase-1 responses (E23, E29): small helpers the routers call -----------------------------------------
def _direction(
    conn: Any,
    correction: CorrectionRow | None,
    track_id: str,
    shown: str,
    source_type: str,
    *,
    arabic_pdf: bool = False,
) -> str:
    """The direction to show for one track. Title-only corrections and an explicit direction need no query; only a
    corrected content type must see the track's own (possibly ``auto``) value to re-resolve it."""
    if correction is None:
        return shown
    if correction.reading_direction is not None:
        return correction.reading_direction
    if correction.content_type is None:
        return shown
    track = catalog_read.get_track(conn, track_id)
    raw = shown if track is None else track.reading_direction
    if arabic_pdf and raw == "auto":
        return "rtl"  # the reader's PDF rule (reader/service.py): an auto Arabic PDF track reads RTL
    return corrected_direction(raw, source_type, correction)


def overlay_work_detail(conn: Any, store: CorrectionStore, profile_id: str, detail: WorkDetail) -> WorkDetail:
    correction = store.get(conn, profile_id, detail.id)
    if correction is None:
        return detail
    source_type = detail.content_type
    summary = overlay_summary(detail, correction)
    tracks = [
        t.model_copy(
            update={"reading_direction": _direction(conn, correction, t.id, t.reading_direction, source_type)}
        )
        for t in detail.tracks
    ]
    return detail.model_copy(
        update={"title": summary.title, "content_type": summary.content_type, "tracks": tracks}
    )


def overlay_reader_context(
    conn: Any, store: CorrectionStore, profile_id: str, ctx: ReaderContext
) -> ReaderContext:
    correction = store.get(conn, profile_id, ctx.work.id)
    if correction is None:
        return ctx
    arabic_pdf = ctx.page_source == "pdf" and ctx.track.language.lower().split("-")[0] == "ar"
    direction = _direction(
        conn, correction, ctx.track.id, ctx.reading_direction, ctx.work.content_type, arabic_pdf=arabic_pdf
    )
    return ctx.model_copy(
        update={
            "work": overlay_summary(ctx.work, correction),
            "reading_direction": direction,
            "track": ctx.track.model_copy(update={"reading_direction": direction}),
        }
    )


def overlay_continue(
    conn: Any, store: CorrectionStore, profile_id: str, items: list[ContinueItem]
) -> list[ContinueItem]:
    corr = store.for_profile(conn, profile_id)
    return [
        i.model_copy(update={"work": overlay_summary(i.work, corr.get(i.work.id))})
        if i.work.id in corr
        else i
        for i in items
    ]
