"""Live check for Aozora Bunko. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_aozora.py -s``.

Builds the real index from the catalogue CSV (one request) and turns one work into an EPUB (one request).
"""

from __future__ import annotations

import os
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.aozora import AozoraAdapter
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.http import build_http

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[AozoraAdapter]:
    a = AozoraAdapter(data_dir=tmp_path / "idx")
    a.bind_stack(build_http("aozora", Config(data_dir=tmp_path), defaults.AOZORA_HOSTS, a.host_classes))
    yield a
    a.close()


def test_index_search_and_epub(adapter: AozoraAdapter, tmp_path: Path) -> None:
    adapter.start_build()
    assert adapter.wait_built(300)
    print(f"{adapter.index_count()} copyright-free works")
    assert adapter.index_count() > 15000
    assert adapter.search("蜜柑", 1, languages=["ja"]).items
    dest = tmp_path / "b.epub"
    size = adapter.fetch_book(
        adapter.book_file("043017"),
        dest,
        max_bytes=defaults.BOOK_MAX_BYTES,
        ticket=Ticket(Priority.INTERACTIVE),
    )
    print(f"EPUB: {size} bytes")
    assert zipfile.ZipFile(dest).testzip() is None
