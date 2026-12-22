"""Live check for Arabic Wikisource. Home server only:
``ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_wikisource.py -s``.

Downloads the whole export (~275 MB), so it takes a while. This is also the first check of the listing,
SHA256SUMS and XML layouts, which were not verified when the adapter was written (see the ledger).
"""

from __future__ import annotations

import os
import re
import time
import zipfile
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.http import build_http
from oneshelf.sources.wikisource import WikisourceAdapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONESHELF_LIVE") != "1", reason="set ONESHELF_LIVE=1 on the home server"
    ),
]


MIN_CHARS = 2000  # both works are far longer; a table of contents alone is well below


def _text_chars(epub: Path) -> int:
    with zipfile.ZipFile(epub) as z:
        pages = [z.read(n).decode() for n in z.namelist() if n.startswith("OEBPS/s")]
    return sum(len(re.sub(r"<[^>]*>", "", p.split("<body", 1)[1].split(">", 1)[1])) for p in pages)


def test_index_search_and_epub(tmp_path: Path) -> None:
    a = WikisourceAdapter(data_dir=tmp_path / "idx")
    a.bind_stack(
        build_http("wikisource", Config(data_dir=tmp_path), defaults.WIKISOURCE_HOSTS, a.host_classes)
    )
    try:
        t0 = time.monotonic()
        a.start_build()
        assert a.wait_built(3600)
        print(f"index build: {time.monotonic() - t0:.0f}s, {a.index_count()} works")
        hidden = a._idx().count(listed=False) - a.index_count()  # noqa: SLF001
        print(f"short works kept but not listed: {hidden}")
        assert a.search("المعلقات", 1, languages=["ar"]).items
        # one work split over sub-pages, one whose sub-pages only transclude scans
        for n, title in enumerate(("ألف ليلة وليلة", "ديوان الهوى والشباب")):
            key = a.resolve_url(f"https://ar.wikisource.org/wiki/{title.replace(' ', '_')}")
            assert key is not None, title
            unit = a.list_units(key, "ar").units[0]
            dest = tmp_path / f"{n}.epub"
            size = a.fetch_book(
                a.book_file(unit.source_key),
                dest,
                max_bytes=defaults.BOOK_MAX_BYTES,
                ticket=Ticket(Priority.INTERACTIVE),
            )
            chars = _text_chars(dest)
            print(f"{title}: {size} bytes, {chars} characters")
            assert chars >= MIN_CHARS, title
    finally:
        a.close()
