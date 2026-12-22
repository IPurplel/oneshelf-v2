"""Live check for Faded Page. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_fadedpage.py -s``.

Builds the real index from allbooks.php (~37 requests at 0.5 rps), reads one book page and downloads its EPUB.
Prints the numbers the ledger copies; asserts shape, never a latency.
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
from oneshelf.sources.fadedpage import FadedPageAdapter
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[FadedPageAdapter]:
    a = FadedPageAdapter(data_dir=tmp_path / "idx")
    a.bind_stack(build_http("fadedpage", Config(data_dir=tmp_path), defaults.FADEDPAGE_HOSTS, a.host_classes))
    yield a
    a.close()


def test_index_search_and_epub(adapter: FadedPageAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    adapter.start_build()
    assert adapter.wait_built(900)
    print(f"index build: {time.monotonic() - t0:.1f}s, {adapter.index_count()} books")
    assert adapter.index_count() > 5000
    assert adapter.search("flatland", 1, languages=["en"]).items
    assert adapter.get_work("20140519").title
    dest = tmp_path / "b.epub"
    size = adapter.fetch_book(
        adapter.book_file("20140519"),
        dest,
        max_bytes=defaults.BOOK_MAX_BYTES,
        ticket=Ticket(Priority.INTERACTIVE),
    )
    print(f"EPUB: {size} bytes")
    assert zipfile.ZipFile(dest).testzip() is None
