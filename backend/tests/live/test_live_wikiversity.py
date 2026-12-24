"""Live check for Wikiversity, on the smaller export (Arabic, ~6 MB). Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_wikiversity.py -s``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.reader.books import validate_epub
from oneshelf.settings import defaults
from oneshelf.sources.arwikiversity import ArWikiversityAdapter
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


def test_index_search_and_epub(tmp_path: Path) -> None:
    a = ArWikiversityAdapter(data_dir=tmp_path / "idx")
    a.bind_stack(
        build_http("arwikiversity", Config(data_dir=tmp_path), defaults.ARWIKIVERSITY_HOSTS, a.host_classes)
    )
    try:
        a.start_build()
        assert a.wait_built(900)
        print(f"{a.index_count()} works")
        assert a.index_count() > 0
        item = a.search("هندسة", 1, languages=["ar"]).items[0]
        unit = a.list_units(item.source_key, "ar").units[0]
        dest = tmp_path / "book.epub"
        ref = a.book_file(unit.source_key)
        a.fetch_book(ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.INTERACTIVE))
        validate_epub(dest)
    finally:
        a.close()
