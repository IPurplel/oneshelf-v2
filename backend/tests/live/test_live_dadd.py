"""Live check for حكايات ض (DADD). Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_dadd.py -s``.

Asserts shape, never a latency; prints the numbers the ledger copies.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.dadd import DaddAdapter
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[DaddAdapter]:
    a = DaddAdapter()
    a.bind_stack(build_http("dadd", Config(data_dir=tmp_path), defaults.DADD_HOSTS, a.host_classes))
    yield a
    a.close()


def test_search_work_cover_and_pdf(adapter: DaddAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    res = adapter.search("كرتي", 1, languages=["ar", "en"])
    print(f"search (both data files): {time.monotonic() - t0:.2f}s, {len(res.items)} items")
    assert res.items
    work = adapter.get_work(res.items[0].source_key)
    assert work.title and work.cover_url
    cover = adapter.fetch_cover(work.cover_url, ticket=Ticket(Priority.INTERACTIVE))
    print(f"cover: {len(cover.data)} bytes, {cover.media_type}")
    for lang in work.languages:
        (unit,) = adapter.list_units(work.source_key, lang).units
        dest = tmp_path / f"{lang}.pdf"
        t0 = time.monotonic()
        size = adapter.fetch_book(
            adapter.book_file(unit.source_key),
            dest,
            max_bytes=defaults.PDF_MAX_BYTES,
            ticket=Ticket(Priority.INTERACTIVE),
        )
        print(f"{lang} download: {size} bytes in {time.monotonic() - t0:.2f}s")
        assert dest.read_bytes()[:5] == b"%PDF-"
