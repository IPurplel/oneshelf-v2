"""Live check: one download of the pinned commit's archive, the index build, a search and the largest book.
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_openhadith.py -s``."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.http import build_http
from oneshelf.sources.openhadith import OpenHadithAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1"),
]


def test_build_search_and_read(tmp_path: Path) -> None:
    a = OpenHadithAdapter(data_dir=tmp_path / "data", work_dir=tmp_path / "work")
    config = Config(data_dir=tmp_path)
    a.bind_stack(build_http("openhadith", config, defaults.OPENHADITH_HOSTS, a.host_classes))
    try:
        t0 = time.monotonic()
        assert a.start_build() and a.wait_built(600)
        t1 = time.monotonic()
        found = a.search("إنما الأعمال بالنيات", 1, languages=["ar"]).items
        t2 = time.monotonic()
        size = a.fetch_book(
            a.book_file("ahmad"),
            tmp_path / "ahmad.epub",
            max_bytes=defaults.BOOK_MAX_BYTES,
            ticket=Ticket(Priority.INTERACTIVE),
        )
        t3 = time.monotonic()
        index_size = (tmp_path / "data" / "openhadith_index.sqlite").stat().st_size
        print(f"\nhadiths {a.index_count()}; download+index {t1 - t0:.1f}s ({index_size / 1e6:.0f} MB)")
        print(f"search {t2 - t1:.2f}s {[(i.source_key, i.description) for i in found]}")
        print(f"Musnad Ahmad EPUB {size / 1e6:.1f} MB in {t3 - t2:.2f}s")
        assert "bukhari" in [i.source_key for i in found]
    finally:
        a.close()
