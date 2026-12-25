from pathlib import Path
from zipfile import ZipFile

import pytest

from oneshelf.config import Config
from oneshelf.reader.epub import parse_book
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.collections import CollectionAdapter
from oneshelf.sources.registry import build_registry
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

T = Ticket(Priority.VIEW)


def test_collections_are_searchable_and_readable(tmp_path: Path) -> None:
    reg = build_registry(Config(data_dir=tmp_path))
    try:
        assert {"nashiri", "samandal", "adab", "starzmanga", "hpmor"} <= set(defaults.COLLECTIONS)
        for sid in defaults.COLLECTIONS:
            a = reg.get(sid)
            assert a.info.capabilities & {"book_file", "pages"}
            assert not a.info.access_levels
            assert not defaults.SOURCE_DOWNLOADS_DEFAULT[sid]
            for book in defaults.COLLECTIONS[sid]["works"]:
                hit = a.search(book["title"], 1, languages=[book["lang"]])
                assert any(x.source_key == book["key"] for x in hit.items), book
                assert a.get_work(book["key"]).title == book["title"]
                assert a.resolve_url(book["url"]) == book["key"]
            with pytest.raises(SourceError):
                a.get_work("../outside")
    finally:
        reg.close()


def adapter(sid: str) -> tuple[CollectionAdapter, FakeSourceHttp, defaults.CollectionWork]:

    a = CollectionAdapter(sid)
    http = FakeSourceHttp(classes=a.host_classes)
    a.bind_http(http)
    return a, http, defaults.COLLECTIONS[sid]["works"][0]


def test_no_external_file_or_signin_html(tmp_path: Path) -> None:
    a, http, book = adapter("nashiri")
    (unit,) = a.list_units(book["key"], "ar").units
    assert unit.availability == "available" and unit.external_url is None
    dest = tmp_path / "temp"
    with pytest.raises(SourceError):
        a.fetch_book(FileRef(book["url"] + "?next=x", "pdf"), dest, max_bytes=100, ticket=T)
    assert not http.calls
    http.routes["GET", book["url"]] = FakeResponse(b"<html>sign in</html>")
    with pytest.raises(SourceError):
        a.fetch_book(a.book_file(unit.source_key), dest, max_bytes=100, ticket=T)
    assert not dest.exists()


def test_serial_to_internal_epub(tmp_path: Path) -> None:
    a, http, book = adapter("hpmor")
    http.routes["GET", book["url"]] = FakeResponse(
        b'<a href="/chapter/1">One</a><a href="/chapter/1">One</a><a href="https://evil.test/chapter/2">Two</a>'
    )
    (unit,) = a.list_units(book["key"], "en", ticket=T).units
    ref = a.book_file(unit.source_key)
    assert ref.url == "https://hpmor.com/chapter/1"
    assert not unit.external_url
    http.routes["GET", ref.url] = FakeResponse(
        b'<div id="storycontent"><p>Read &amp; enjoy this full paragraph in the reader!<script>bad()</script></p></div>'
    )
    dest = tmp_path / "chapter.epub"
    a.fetch_book(ref, dest, max_bytes=100000, ticket=T)
    with ZipFile(dest) as z:
        assert parse_book(z)["spine"]
        text = z.read("OEBPS/s0001.xhtml")
        assert b"Read &amp; enjoy" in text and b"bad()" not in text and b"CC BY" not in text
    assert all(call.ticket is T for call in http.calls)
    with pytest.raises(SourceError):
        a.fetch_book(ref, dest, max_bytes=1, ticket=T)
    assert not dest.exists()


def test_explicit_network_selection_only() -> None:
    assert Config.from_env({}).warp_sources == ()
    c = Config.from_env({"ONESHELF_WARP_SOURCES": "adab, safahat"})
    assert c.warp_sources == ("adab", "safahat") and not c.noorbook_warp
    with pytest.raises(ValueError):
        Config.from_env({"ONESHELF_WARP_SOURCES": "*"})


def test_honeyfeed_uses_full_list_not_five_chapter_preview() -> None:
    a, http, work = adapter("honeyfeed")
    index = work["url"].removesuffix("/chapters") + "/chapters"
    links = "".join(f'<a href="/chapters/{i}"><div class="text-bold">Part {i}</div></a>' for i in range(1, 9))
    http.routes["GET", index] = FakeResponse(links.encode())
    result = a.list_units(work["key"], "en")
    assert result.complete and len(result.units) == 8 and result.units[-1].title == "Part 8"


def test_manga_only_returns_reading_images() -> None:
    from dataclasses import replace

    a, http, work = adapter("mangapark")
    url = "https://mangapark1.com/read/wumian-zhi-ya/chapter-1"
    img = "https://cdnx.snapvip2.xyz/wumian-zhi-ya/1/0.webp"
    http.routes["GET", work["url"]] = FakeResponse(f'<a href="{url}">1</a>'.encode())
    http.routes["GET", url] = FakeResponse(
        f'<img data-number="notice" src="/banner.gif"><img data-number="0" data-src="{img}">'.encode()
    )
    (unit,) = a.list_units(work["key"], "en").units
    desc = a.page_descriptor(unit.source_key, ticket=T)
    assert desc.items == (img,) and not unit.external_url
    for bad in ["https://evil.test/img", img.replace("xyz", "xyz:81"), img + "/../0.webp"]:
        with pytest.raises(SourceError):
            a.fetch_page(unit.source_key, replace(desc, items=(bad,)), 0, ticket=T)
    assert len(http.calls) == 2


def test_selected_source_warp_leaves_other_sources_direct() -> None:
    from unittest.mock import patch

    from oneshelf.sources.http import build_http

    cfg = Config.from_env({"ONESHELF_WARP_SOURCES": "adab"})
    for sid in ("adab", "nashiri"):
        a, _, _ = adapter(sid)
        stack = build_http(sid, cfg, a.hosts, a.host_classes)
        with patch("httpx.Client"), patch("oneshelf.sources.http._SocksTransport") as warp:
            stack.pool.client_for(a.hosts[0], max_connections=1)
            assert warp.called == (sid == "adab")
        stack.close()
