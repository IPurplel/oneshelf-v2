"""corrections_service: put/delete invalidate the memo; the catalogue never writes work_corrections (P5-5)."""

from __future__ import annotations

from typing import Any

import pytest

from oneshelf.api.schemas import WorkCorrectionWrite
from oneshelf.core.errors import ApiError
from oneshelf.organise import corrections_service
from oneshelf.organise.corrections import CorrectionStore
from tests import factories


def test_put_then_delete_refreshes_the_memo(conn: Any) -> None:
    p = factories.make_profile(conn, name="P")
    w = factories.make_work(conn, title="Source")
    conn.commit()
    store = CorrectionStore()
    assert store.get(conn, p.id, w.id) is None  # memo primed empty
    out = corrections_service.put(conn, store, p.id, w.id, WorkCorrectionWrite(title="Mine"))
    assert out.title == "Mine" and out.source_title == "Source"
    row = store.get(conn, p.id, w.id)
    assert row is not None and row.title == "Mine"
    corrections_service.delete(conn, store, p.id, w.id)
    assert store.get(conn, p.id, w.id) is None


def test_unknown_work_is_404(conn: Any) -> None:
    p = factories.make_profile(conn, name="P")
    conn.commit()
    with pytest.raises(ApiError) as e:
        corrections_service.get(conn, CorrectionStore(), p.id, "nope")
    assert e.value.status == 404


def _pdf_ctx(conn: Any, *, language: str, page_source: str | None, shown: str) -> Any:
    from oneshelf.api.schemas import CatalogStatus, ReaderContext, Track, Unit, WorkSummary

    w = factories.make_work(conn, content_type="book")
    t = factories.make_track(conn, w.id, language=language, reading_direction="auto")
    u = factories.make_units(conn, t.id, 1)[0]
    conn.commit()
    track = Track(
        id=t.id,
        work_id=w.id,
        source_id=t.source_id,
        source_key=t.source_key,
        language=language,
        title=t.title,
        reading_direction=shown,  # type: ignore[arg-type]
        catalog=CatalogStatus(fetched_at=None, complete=True, unit_count=1),
    )
    unit = Unit(
        id=u.id,
        track_id=t.id,
        unit_type="chapter",
        order=1.0,
        availability="available",
        groups=[],
        missing=False,
    )
    work = WorkSummary(id=w.id, title=w.title, content_type="book", creator=None, cover_id=None)
    ctx = ReaderContext(
        unit=unit,
        track=track,
        work=work,
        kind="pages",
        page_source=page_source,  # type: ignore[arg-type]
        reading_direction=shown,  # type: ignore[arg-type]
        attribution="a",
    )
    return w, ctx


@pytest.mark.parametrize("corrected", ["book", "comic", "manga"])
def test_type_correction_keeps_an_arabic_pdf_rtl(conn: Any, corrected: str) -> None:
    p = factories.make_profile(conn, name="P")
    w, ctx = _pdf_ctx(conn, language="ar", page_source="pdf", shown="rtl")
    store = CorrectionStore()
    corrections_service.put(conn, store, p.id, w.id, WorkCorrectionWrite(content_type=corrected))  # type: ignore[arg-type]
    out = corrections_service.overlay_reader_context(conn, store, p.id, ctx)
    assert out.reading_direction == "rtl"
    assert out.track.reading_direction == "rtl"


def test_explicit_direction_still_beats_the_arabic_pdf_rule(conn: Any) -> None:
    p = factories.make_profile(conn, name="P")
    w, ctx = _pdf_ctx(conn, language="ar", page_source="pdf", shown="rtl")
    store = CorrectionStore()
    corrections_service.put(
        conn, store, p.id, w.id, WorkCorrectionWrite(content_type="book", reading_direction="ltr")
    )
    out = corrections_service.overlay_reader_context(conn, store, p.id, ctx)
    assert out.reading_direction == "ltr"


def test_non_arabic_pdf_type_correction_re_resolves(conn: Any) -> None:
    p = factories.make_profile(conn, name="P")
    w, ctx = _pdf_ctx(conn, language="en", page_source="pdf", shown="ltr")
    store = CorrectionStore()
    corrections_service.put(conn, store, p.id, w.id, WorkCorrectionWrite(content_type="manga"))
    out = corrections_service.overlay_reader_context(conn, store, p.id, ctx)
    assert out.reading_direction == "rtl"  # auto + manga, as before
