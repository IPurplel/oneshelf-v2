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
