"""Live check for the Internet Archive. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_archive.py -s``.

Prints the numbers the ledger copies. Asserts shape, never a latency.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.archive import ArchiveAdapter
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[ArchiveAdapter]:
    a = ArchiveAdapter()
    a.bind_stack(build_http("archive", Config(data_dir=tmp_path), defaults.ARCHIVE_HOSTS, a.host_classes))
    yield a
    a.close()


def test_search_work_and_pdf(adapter: ArchiveAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    res = adapter.search("تداول", 1, languages=["ar", "en"])
    print(f"search: {time.monotonic() - t0:.2f}s, {len(res.items)} items, next={res.next_page}")
    assert res.items
    for item in res.items:
        try:
            unit = adapter.list_units(item.source_key, "ar").units[0]
        except SourceError:  # an item may vanish between search and metadata
            continue
        if unit.availability != "available":
            continue
        assert adapter.get_work(item.source_key).title
        ref = adapter.book_file(item.source_key)
        dest = tmp_path / "b.pdf"
        t0 = time.monotonic()
        size = adapter.fetch_book(
            ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.INTERACTIVE)
        )
        print(f"download {ref.url}: {size} bytes in {time.monotonic() - t0:.2f}s")
        assert dest.read_bytes()[:5] == b"%PDF-"
        return
    pytest.fail("no item with a PDF among the first results")
