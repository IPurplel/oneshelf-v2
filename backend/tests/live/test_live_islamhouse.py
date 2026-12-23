"""Live check for دار الإسلام (IslamHouse). Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_islamhouse.py -s``.

The first search walks both book lists (about 120 requests, two minutes). Asserts shape, never a latency; prints
the numbers the ledger copies.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.http import build_http
from oneshelf.sources.islamhouse import IslamHouseAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[IslamHouseAdapter]:
    a = IslamHouseAdapter(data_dir=tmp_path)
    a.bind_stack(
        build_http("islamhouse", Config(data_dir=tmp_path), defaults.ISLAMHOUSE_HOSTS, a.host_classes)
    )
    yield a
    a.close()


def test_index_work_and_pdf(adapter: IslamHouseAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    with pytest.raises(SourceError) as e:
        adapter.search("التوحيد", 1, languages=["ar", "en"])
    assert e.value.code == "catalog_building"
    assert adapter.wait_for_index(900)
    res = adapter.search("التوحيد", 1, languages=["ar", "en"])
    print(f"index: {time.monotonic() - t0:.0f}s, {len(res.items)} hits on the first page")
    assert res.items
    work = adapter.get_work(res.items[0].source_key)
    assert work.title and work.description and "IslamHouse.com" in work.description
    unit = adapter.list_units(work.source_key, work.languages[0]).units[0]
    dest = tmp_path / "book.pdf"
    t0 = time.monotonic()
    size = adapter.fetch_book(
        adapter.book_file(unit.source_key),
        dest,
        max_bytes=defaults.PDF_MAX_BYTES,
        ticket=Ticket(Priority.INTERACTIVE),
    )
    print(f"download: {size} bytes in {time.monotonic() - t0:.2f}s")
    assert dest.read_bytes()[:5] == b"%PDF-"
