"""Live check for OpenITI. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_openiti.py -s``.

Builds the real index from the release metadata TSV (~12 MB), searches it, downloads one short text and converts
it to an EPUB. Prints the numbers the ledger copies; asserts shape, never a latency.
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
from oneshelf.sources.http import build_http
from oneshelf.sources.openiti import OpenItiAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[OpenItiAdapter]:
    a = OpenItiAdapter(data_dir=tmp_path / "idx")
    a.bind_stack(build_http("openiti", Config(data_dir=tmp_path), defaults.OPENITI_HOSTS, a.host_classes))
    yield a
    a.close()


def test_index_search_and_epub(adapter: OpenItiAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    adapter.start_build()
    assert adapter.wait_built(600)
    print(f"index build: {time.monotonic() - t0:.1f}s, {adapter.index_count()} books")
    t0 = time.monotonic()
    res = adapter.search("الطبري تاريخ", 1, languages=["ar"])
    print(f"search: {(time.monotonic() - t0) * 1000:.0f} ms, {len(res.items)} items, next={res.next_page}")
    assert res.items
    key = "0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa.Shamela0027097-ara1"
    assert adapter.get_work(key).title
    dest = tmp_path / "b.epub"
    t0 = time.monotonic()
    size = adapter.fetch_book(
        adapter.book_file(key), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.INTERACTIVE)
    )
    print(f"download+convert: {size} bytes in {time.monotonic() - t0:.2f}s")
    assert zipfile.ZipFile(dest).testzip() is None
