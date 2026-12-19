"""Opt-in live checks for Tapas (ONESHELF_LIVE=1, -m live). Home server only; results go to the ledger."""

from __future__ import annotations

import os
import time

import pytest

from oneshelf.config import Config
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.registry import build_registry

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("ONESHELF_LIVE") != "1", reason="live tests need ONESHELF_LIVE=1"),
]

SERIES = "534"  # "Groovy, Kinda" (v1 fixture series)


def test_work_and_first_two_episode_pages(tmp_path):
    reg = build_registry(Config(data_dir=tmp_path))
    try:
        a = reg.get("tapas")
        a.configure({"access": "catalog"})
        t0 = time.monotonic()
        work = a.get_work(SERIES)
        t_work = time.monotonic() - t0
        assert work.title and work.reading_direction == "vertical"
        pages: list[int] = []
        t0 = time.monotonic()
        res = a.list_units(
            SERIES,
            "en",
            ticket=Ticket(Priority.INTERACTIVE),
            progress=lambda b: pages.append(len(b)) or len(pages) < 2,
        )
        print(f"tapas work {t_work:.2f}s; 2 episode pages {time.monotonic() - t0:.2f}s; first={res.units[0]}")
        assert res.units and res.units[0].external_url
    finally:
        reg.close()


def test_read_first_image_decodes(tmp_path):
    from io import BytesIO

    from PIL import Image

    reg = build_registry(Config(data_dir=tmp_path))
    try:
        a = reg.get("tapas")
        a.configure({"access": "read"})
        res = a.list_units(SERIES, "en", progress=lambda b: False)
        free = next(u for u in res.units if u.availability == "available")
        t = Ticket(Priority.VIEW)
        d = a.page_descriptor(free.source_key, ticket=t)
        img = a.fetch_page(free.source_key, d, 0, ticket=t)
        assert Image.open(BytesIO(img.data)).size[0] > 0
    finally:
        reg.close()
