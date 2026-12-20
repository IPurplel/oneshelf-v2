"""Opt-in live checks for Pepper&Carrot (ONESHELF_LIVE=1, -m live). Home server only; results go to the ledger."""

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


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_listing_cover_and_first_pages_decode(tmp_path, lang):
    reg = build_registry(Config(data_dir=tmp_path))
    try:
        a = reg.get("peppercarrot")
        t0 = time.monotonic()
        work = a.get_work(lang)
        res = a.list_units(lang, lang)
        t_list = time.monotonic() - t0
        assert work.title and res.units and res.complete
        t = Ticket(Priority.VIEW)
        assert (
            work.cover_url and Image.open(BytesIO(a.fetch_cover(work.cover_url, ticket=t).data)).size[0] > 0
        )
        key = res.units[0].source_key
        t0 = time.monotonic()
        d = a.page_descriptor(key, ticket=t)
        img = a.fetch_page(key, d, 1, ticket=t)
        print(
            f"peppercarrot {lang}: list {t_list:.2f}s, {len(res.units)} episodes; first page {time.monotonic() - t0:.2f}s"
        )
        assert Image.open(BytesIO(img.data)).size[0] > 0
    finally:
        reg.close()
