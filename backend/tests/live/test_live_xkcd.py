"""Opt-in live checks for xkcd (ONESHELF_LIVE=1, -m live). Home server only; results go to the ledger."""

from __future__ import annotations

import os
import time
from io import BytesIO

import pytest
from PIL import Image

from oneshelf.config import Config
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.registry import build_registry

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("ONESHELF_LIVE") != "1", reason="live tests need ONESHELF_LIVE=1"),
]


def test_index_cover_and_first_page_decode(tmp_path):
    reg = build_registry(Config(data_dir=tmp_path))
    try:
        a = reg.get("xkcd")
        t = Ticket(Priority.VIEW)
        t0 = time.monotonic()
        res = a.list_units("xkcd", "en")
        t_list = time.monotonic() - t0
        assert res.units and res.complete
        work = a.get_work("xkcd")
        assert (
            work.cover_url and Image.open(BytesIO(a.fetch_cover(work.cover_url, ticket=t).data)).size[0] > 0
        )
        t0 = time.monotonic()
        d = a.page_descriptor("v1", ticket=t)
        img = a.fetch_page("v1", d, 0, ticket=t)
        print(f"xkcd: list {t_list:.2f}s, {len(res.units)} volumes; first page {time.monotonic() - t0:.2f}s")
        assert Image.open(BytesIO(img.data)).size[0] > 0
    finally:
        reg.close()
