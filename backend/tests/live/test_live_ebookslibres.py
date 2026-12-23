"""Live check for Ebooks libres et gratuits. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_ebookslibres.py -s``.

Walks the real OPDS catalogue at one page per 10 s (robots Crawl-delay; this can take a long time), then downloads
one EPUB. Prints the numbers the ledger copies; asserts shape, never a latency.
"""

from __future__ import annotations

import os
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.ebookslibres import EbooksLibresAdapter
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[EbooksLibresAdapter]:
    a = EbooksLibresAdapter(data_dir=tmp_path / "idx")
    a.bind_stack(
        build_http("ebookslibres", Config(data_dir=tmp_path), defaults.EBOOKSLIBRES_HOSTS, a.host_classes)
    )
    yield a
    a.close()


def test_index_search_and_epub(adapter: EbooksLibresAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    adapter.start_build()
    finished = adapter.wait_built(3600)
    print(f"walk: {time.monotonic() - t0:.0f}s, complete={finished}, {adapter.index_count()} books")
    assert adapter.index_count() > 1000  # the site counted 3288 in December 2026
    print(f"latest: {[w.title for w in adapter.latest(1).items[:3]]}")
    items = adapter.search("candide", 1, languages=["fr"]).items
    assert items
    dest = tmp_path / "b.epub"
    size = adapter.fetch_book(
        adapter.book_file(items[0].source_key),
        dest,
        max_bytes=defaults.BOOK_MAX_BYTES,
        ticket=Ticket(Priority.INTERACTIVE),
    )
    print(f"EPUB: {size} bytes")
    assert zipfile.ZipFile(dest).testzip() is None
