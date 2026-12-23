"""Opt-in live checks for Wolne Lektury (ONESHELF_LIVE=1, -m live). Home server only; results go to the ledger."""

from __future__ import annotations

import os
import time
import zipfile

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, Ticket
from oneshelf.sources.registry import build_registry

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("ONESHELF_LIVE") != "1", reason="live tests need ONESHELF_LIVE=1"),
]


def test_search_work_cover_and_epub(tmp_path):
    reg = build_registry(Config(data_dir=tmp_path))
    try:
        a = reg.get("wolnelektury")
        t = Ticket(Priority.VIEW)
        t0 = time.monotonic()
        hits = a.search("antygona", 1, languages=["pl"]).items
        t_list = time.monotonic() - t0
        assert hits
        work = a.get_work("antygona")
        assert work.cover_url and a.fetch_cover(work.cover_url, ticket=t).data
        assert a.list_units("antygona", "pl").units[0].availability == "available"
        dest = tmp_path / "book.epub"
        t0 = time.monotonic()
        size = a.fetch_book(a.book_file("antygona"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=t)
        print(f"wolnelektury: list+search {t_list:.2f}s; EPUB {size} bytes in {time.monotonic() - t0:.2f}s")
        assert zipfile.ZipFile(dest).read("mimetype") == b"application/epub+zip"
    finally:
        reg.close()
