import time
from pathlib import Path

import pytest

from oneshelf.core.imagecheck import check_image
from oneshelf.reader.pdf_types import FAKE_PDF_ASPECTS, FakePdfRenderer, PdfError
from oneshelf.sources.base import Priority

P = Path("/nonexistent.pdf")


def test_render_returns_valid_jpeg_matching_aspect() -> None:
    r = FakePdfRenderer()
    info = r.info(P)
    assert info.page_count == 12 and info.aspects == FAKE_PDF_ASPECTS
    assert len(set(info.aspects)) == 2  # portrait and landscape both present
    for i in (0, 1):
        data = r.render(P, i, width_px=300, priority=Priority.VIEW)
        img = check_image(data, max_bytes=10**7)
        assert img.media_type == "image/jpeg" and img.width == 300
        assert img.width / img.height == pytest.approx(info.aspects[i], abs=0.01)


def test_render_honours_delay_and_records_calls() -> None:
    r = FakePdfRenderer(delay_s=0.05)
    t0 = time.perf_counter()
    r.render(P, 3, width_px=200, priority=Priority.NEAR)
    assert time.perf_counter() - t0 >= 0.045
    assert r.calls[-1] == ("render", P, 3, 200, Priority.NEAR)


def test_out_of_range_and_fail_next_raise_pdf_error() -> None:
    r = FakePdfRenderer()
    with pytest.raises(PdfError) as e:
        r.render(P, 99, width_px=100, priority=Priority.VIEW)
    assert e.value.code == "invalid"
    r.fail_next(PdfError("timeout"))
    with pytest.raises(PdfError) as e2:
        r.render(P, 0, width_px=100, priority=Priority.VIEW)
    assert e2.value.code == "timeout"
    r.render(P, 0, width_px=100, priority=Priority.VIEW)  # only the next call fails


def test_close_is_recorded() -> None:
    r = FakePdfRenderer()
    r.close()
    assert r.closed
