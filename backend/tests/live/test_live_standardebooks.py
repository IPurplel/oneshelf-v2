"""Live check for Standard Ebooks (V-5, S-8, S-9). Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_standardebooks.py -s``.

Prints the numbers the ledger copies (section 7). Asserts shape, never a latency.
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
from oneshelf.sources.standardebooks import StandardEbooksAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[StandardEbooksAdapter]:
    a = StandardEbooksAdapter()
    a.bind_stack(
        build_http("standardebooks", Config(data_dir=tmp_path), defaults.STANDARDEBOOKS_HOSTS, a.host_classes)
    )
    yield a
    a.close()


def test_search_work_and_epub(adapter: StandardEbooksAdapter, tmp_path: Path) -> None:
    t0 = time.monotonic()
    res = adapter.search("sherlock", 1, languages=["en"])
    print(
        f"S-9 search first answer: {time.monotonic() - t0:.2f}s, {len(res.items)} items, next={res.next_page}"
    )
    assert res.items
    key = res.items[0].source_key
    work = adapter.get_work(key)
    assert work.title
    (unit,) = adapter.list_units(key, "en").units
    assert unit.availability == "available"
    ref = adapter.book_file(key)
    print("epub link:", ref.url)
    dest = tmp_path / "b.epub"
    t0 = time.monotonic()
    size = adapter.fetch_book(
        ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.INTERACTIVE)
    )
    print(f"S-8 download: {size} bytes in {time.monotonic() - t0:.2f}s")
    assert zipfile.is_zipfile(dest)
