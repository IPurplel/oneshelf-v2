"""Opt-in live check for Mimi & Eunice (ONESHELF_LIVE=1, -m live). Results go to the ledger."""

from __future__ import annotations

import os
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


def test_cover_and_first_month_decode(tmp_path):
    reg = build_registry(Config(data_dir=tmp_path))
    try:
        a = reg.get("mimieunice")
        t = Ticket(Priority.VIEW)
        found = a.search("mimi", 1, languages=["en"]).items
        assert found and found[0].cover_url
        assert Image.open(BytesIO(a.fetch_cover(found[0].cover_url, ticket=t).data)).size[0] > 0
        res = a.list_units(found[0].source_key, "en")
        assert res.units and res.complete
        key = res.units[0].source_key
        d = a.page_descriptor(key, ticket=t)
        img = a.fetch_page(key, d, 0, ticket=t)
        print(f"mimieunice: {len(res.units)} months, first month has {d.count} pages")
        assert Image.open(BytesIO(img.data)).size[0] > 0
    finally:
        reg.close()
