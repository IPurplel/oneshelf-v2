from __future__ import annotations

import io
import json
import logging
import os
import threading
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import Governor, check_caps
from oneshelf.sources.wolnelektury import WolneLekturyAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "wolnelektury"
BASE = "https://wolnelektury.pl"
LIST = f"{BASE}/api/books/?format=json"
EPUB = f"{BASE}/media/book/epub/antygona.epub"


def detail_url(slug: str) -> str:
    return f"{BASE}/api/books/{slug}/?format=json"


def load(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", LIST): FakeResponse.from_file(FIX / "books.json"),
        ("GET", detail_url("antygona")): FakeResponse.from_file(FIX / "book-antygona.json"),
        ("GET", detail_url("fraszki-ksiegi-pierwsze")): FakeResponse.from_file(
            FIX / "book-fraszki-ksiegi-pierwsze.json"
        ),
    }


def make(
    clock: Any = None, data_dir: Path | None = None, *, build: bool = True
) -> tuple[WolneLekturyAdapter, FakeSourceHttp]:
    """An adapter over the fixtures; with ``build`` its book list is already read (that call is forgotten)."""
    kwargs: dict[str, Any] = {} if clock is None else {"clock": clock, "monotonic": clock}
    a = WolneLekturyAdapter(data_dir=data_dir, **kwargs)
    http = FakeSourceHttp(routes(), classes=a.host_classes)
    a.bind_http(http)
    if build:
        build_list(a)
        http.calls.clear()
    return a, http


def build_list(a: WolneLekturyAdapter) -> None:
    with pytest.raises(SourceError) as e:
        a.search("antygona", 1, languages=[])
    assert e.value.code == "catalog_building" and e.value.retry_after
    assert a.wait_for_index(5)


def patched(http: FakeSourceHttp, **changes: Any) -> None:
    data = {**load("book-antygona.json"), **changes}
    http.add("GET", detail_url("antygona"), FakeResponse.json(data))


def test_info_and_host_classes():
    a = WolneLekturyAdapter()
    check_caps(a.info.id, a.host_classes)
    assert a.info.book_format == "epub"
    assert a.info.languages == ("pl",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert a.status()[0] == "unavailable"


def test_search_matches_title_and_author_without_diacritics():
    a, http = make(build=False)
    build_list(a)
    res = a.search("zeromski", 1, languages=["pl"])
    assert res.items and {i.creator for i in res.items} == {"Stefan Żeromski"}
    one = a.search("antygona sofokles", 1, languages=[]).items
    assert [i.source_key for i in one] == ["antygona"]
    assert one[0].title == "Antygona"
    assert one[0].languages == ("pl",)
    assert one[0].source_url == f"{BASE}/katalog/lektura/antygona/"
    # the list's cover_api_thumb links answer 404 on the site (server check 2026-12-23); its relative cover works
    assert one[0].cover_url == f"{BASE}/media/book/cover/antygona.jpg"
    assert [c.url for c in http.calls] == [LIST]  # one list call, then local
    assert http.calls[0].priority == Priority.BACKGROUND


def test_search_pages(monkeypatch):
    monkeypatch.setattr(defaults, "WOLNELEKTURY_SEARCH_PAGE_SIZE", 1)
    a, _ = make()
    first = a.search("zeromski", 1, languages=[])
    assert len(first.items) == 1 and first.next_page == 2
    second = a.search("zeromski", 2, languages=[])
    assert second.next_page is None
    assert second.items[0].source_key != first.items[0].source_key


def test_search_without_polish_or_query_requests_nothing():
    a, http = make(build=False)
    assert a.search("antygona", 1, languages=["ar", "en"]).items == ()
    assert a.search("  ", 1, languages=["pl"]).items == ()
    assert http.calls == []


def saved_list(tmp_path: Path, built_at: float) -> Path:
    """A list saved by an earlier run of the server, as of ``built_at``."""
    data = tmp_path / "data"
    a, _ = make(clock=lambda: built_at, data_dir=data)
    a.close()
    return data


def test_a_cold_start_with_a_saved_list_answers_without_any_request(tmp_path):
    data = saved_list(tmp_path, 1000.0)
    a, http = make(clock=lambda: 1000.0 + 3600, data_dir=data, build=False)
    assert not a.catalog_building
    res = a.search("antygona sofokles", 1, languages=["pl"])
    assert [i.source_key for i in res.items] == ["antygona"]
    assert res.items[0].creator == "Sofokles"
    assert res.items[0].cover_url == f"{BASE}/media/book/cover/antygona.jpg"
    assert a.wait_for_index(5)
    assert http.calls == []


def test_a_stale_saved_list_is_served_and_refreshed_in_the_background(tmp_path):
    data = saved_list(tmp_path, 1000.0)
    now = 1000.0 + defaults.WOLNELEKTURY_LIST_MAX_AGE_S + 1
    a, http = make(clock=lambda: now, data_dir=data, build=False)
    release = threading.Event()
    get_json = http.get_json

    def slow(url: str, *, priority: Any) -> Any:
        assert release.wait(5)
        return get_json(url, priority=priority)

    http.get_json = slow  # type: ignore[method-assign]
    assert a.search("antygona", 1, languages=[]).items  # served while the download is held
    assert a.search("antygona", 1, languages=[]).items
    assert not a.catalog_building
    release.set()
    assert a.wait_for_index(5)
    assert [(c.url, c.priority) for c in http.calls] == [(LIST, Priority.BACKGROUND)]  # one refresh
    a.close()
    # the new list was saved: the next start finds it fresh
    b, later = make(clock=lambda: now + 60, data_dir=data, build=False)
    assert b.search("antygona", 1, languages=[]).items
    assert b.wait_for_index(5) and later.calls == []


def test_a_failed_refresh_keeps_the_saved_list_and_is_not_repeated_at_once(tmp_path):
    data = saved_list(tmp_path, 1000.0)
    now = [1000.0 + defaults.WOLNELEKTURY_LIST_MAX_AGE_S + 1]
    a, http = make(clock=lambda: now[0], data_dir=data, build=False)
    http.fail(LIST, SourceError("unavailable", "HTTP 500"))
    for _ in range(2):
        assert a.search("antygona", 1, languages=[]).items
        a.wait_for_index(5)
    assert len(http.calls) == 1
    assert a.status()[0] == "ok"  # a background read does not mark the source down for people reading
    now[0] += defaults.WOLNELEKTURY_LIST_RETRY_S + 1
    a.search("antygona", 1, languages=[])
    a.wait_for_index(5)
    assert len(http.calls) == 2


def test_first_list_failure_is_reported_and_tried_again_later():
    now = [0.0]
    a, http = make(clock=lambda: now[0], build=False)
    http.fail(LIST, "connect")
    with pytest.raises(SourceError):
        a.search("antygona", 1, languages=[])
    a.wait_for_index(5)
    with pytest.raises(SourceError) as e:
        a.search("antygona", 1, languages=[])
    assert e.value.code == "unavailable" and e.value.retry_after
    assert len(http.calls) == 1
    http._failures.clear()  # noqa: SLF001
    now[0] += defaults.WOLNELEKTURY_LIST_RETRY_S + 1
    build_list(a)
    assert a.search("antygona", 1, languages=[]).items


@pytest.mark.parametrize("content", [b"{half", b"[]", b'[{"slug": "../x", "title": "t"}]', b'{"a": 1}'])
def test_an_unusable_saved_list_is_built_again(tmp_path, content):
    data = tmp_path / "data"
    data.mkdir()
    saved = data / "wolnelektury_books.json"
    saved.write_bytes(content)
    os.utime(saved, (1000.0, 1000.0))
    a, http = make(clock=lambda: 1001.0, data_dir=data, build=False)
    build_list(a)
    assert a.search("antygona", 1, languages=[]).items
    assert [c.url for c in http.calls] == [LIST]


def test_the_list_is_written_in_the_work_dir_and_installed_whole(tmp_path):
    data, work = tmp_path / "data", tmp_path / "cache" / "build" / "wolnelektury"
    a = WolneLekturyAdapter(data_dir=data, work_dir=work)
    a.bind_http(FakeSourceHttp(routes(), classes=a.host_classes))
    build_list(a)
    assert [p.name for p in data.iterdir()] == ["wolnelektury_books.json"]
    assert list(work.iterdir()) == []


def test_a_list_left_half_written_by_a_killed_server_is_removed(tmp_path):
    work = tmp_path / "cache" / "build" / "wolnelektury"
    work.mkdir(parents=True)
    (work / "wolnelektury-books-old.json").write_text("[")
    a = WolneLekturyAdapter(data_dir=tmp_path / "data", work_dir=work)
    a.bind_http(FakeSourceHttp(routes(), classes=a.host_classes))
    build_list(a)
    assert list(work.iterdir()) == []


def test_a_read_cut_by_shutdown_is_not_a_failure(caplog):
    a, http = make(build=False)
    asked, closed = threading.Event(), threading.Event()

    def cut(url: str, *, priority: Any) -> Any:
        asked.set()
        assert closed.wait(5)
        raise SourceError("unavailable", "client closed")

    http.get_json = cut  # type: ignore[method-assign]
    with caplog.at_level(logging.INFO), pytest.raises(SourceError):
        a.search("antygona", 1, languages=[])
    assert asked.wait(5)
    a._stop.set()  # noqa: SLF001  (what close() does first)
    closed.set()
    a.close()
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_get_work():
    a, _ = make()
    w = a.get_work("antygona")
    assert w.title == "Antygona"
    assert w.creator == "Sofokles"
    assert w.original_language is None  # a translation: the record names no original language
    assert w.languages == ("pl",)
    assert w.description and "Kazimierz Morawski" in w.description and "Tragedia" in w.description
    # the same picture the list showed, so opening a book does not fetch a second cover
    assert w.cover_url == f"{BASE}/media/book/cover/antygona.jpg"
    assert w.reading_direction == "ltr"


def test_list_units_and_book_file_for_a_collection():
    a, _ = make()
    res = a.list_units("fraszki-ksiegi-pierwsze", "pl")
    assert res.complete and len(res.units) == 1
    assert res.units[0].availability == "available"
    ref = a.book_file("fraszki-ksiegi-pierwsze")
    assert ref == FileRef(url=f"{BASE}/media/book/epub/fraszki-ksiegi-pierwsze.epub", format="epub")


@pytest.mark.parametrize(
    "changes",
    [
        {"preview": True},  # restricted to supporters: not fetched
        {"epub": ""},
        {"epub": "https://evil.example/book.epub"},
        {"epub": f"{BASE}/katalog/custompdf/antygona.epub"},
    ],
)
def test_book_without_a_usable_epub_is_external(changes):
    a, http = make()
    patched(http, **changes)
    unit = a.list_units("antygona", "pl").units[0]
    assert unit.availability == "external"
    assert unit.external_url == f"{BASE}/katalog/lektura/antygona/"
    with pytest.raises(SourceError) as e:
        a.book_file("antygona")
    assert e.value.code == "capability"


def test_bad_keys_and_resolve_url():
    a, http = make()
    for bad in ("../x", "a/b", "A", "", "x?y"):
        with pytest.raises(SourceError) as e:
            a.get_work(bad)
        assert e.value.code == "not_found"
    assert http.calls == []
    assert a.resolve_url(f"{BASE}/katalog/lektura/antygona/") == "antygona"
    assert a.resolve_url(f"{BASE}/api/books/antygona/") == "antygona"
    assert a.resolve_url(f"{BASE}/katalog/autor/sofokles/") is None
    assert a.resolve_url("https://example.org/katalog/lektura/antygona/") is None
    assert a.resolve_url("http://wolnelektury.pl/katalog/lektura/antygona/") is None
    assert [i.source_key for i in a.search(f"{BASE}/katalog/lektura/antygona/", 1, languages=[]).items] == [
        "antygona"
    ]


def epub_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
    return buf.getvalue()


def test_fetch_book(tmp_path):
    a, http = make()
    http.add("GET", EPUB, FakeResponse(body=epub_bytes(), media_type="application/epub+zip"))
    dest = tmp_path / "b.epub"
    n = a.fetch_book(FileRef(EPUB, "epub"), dest, max_bytes=10_000, ticket=Ticket(Priority.VIEW))
    assert n == dest.stat().st_size > 0


def test_fetch_book_refuses_non_zip_and_foreign_urls(tmp_path):
    a, http = make()
    http.add("GET", EPUB, FakeResponse(body=b"<html>no</html>", media_type="text/html"))
    dest = tmp_path / "b.epub"
    t = Ticket(Priority.VIEW)
    with pytest.raises(SourceError):
        a.fetch_book(FileRef(EPUB, "epub"), dest, max_bytes=10_000, ticket=t)
    assert not dest.exists()
    for ref in (
        FileRef("https://evil.example/media/book/epub/antygona.epub", "epub"),
        FileRef(f"{BASE}/szukaj/antygona.epub", "epub"),
        FileRef(EPUB + "?x=1", "epub"),
        FileRef(EPUB, "pdf"),
    ):
        with pytest.raises(SourceError):
            a.fetch_book(ref, dest, max_bytes=10_000, ticket=t)
    assert len(http.calls) == 1


def test_fetch_cover_only_from_media():
    a, http = make()
    url = f"{BASE}/media/book/cover/antygona.jpg"
    http.add("GET", url, FakeResponse(body=b"\xff\xd8\xff", media_type="image/jpeg"))
    assert a.fetch_cover(url, ticket=Ticket(Priority.VIEW)).media_type == "image/jpeg"
    for bad in (f"{BASE}/katalog/x.jpg", "https://evil.example/media/x.jpg", f"{BASE}/media/../szukaj/x.jpg"):
        with pytest.raises(SourceError):
            a.fetch_cover(bad, ticket=Ticket(Priority.VIEW))


def test_no_robots_disallowed_path_is_ever_requested(tmp_path):
    a, http = make()
    http.add("GET", EPUB, FakeResponse(body=epub_bytes()))
    a.search("antygona", 1, languages=[])
    a.get_work("antygona")
    a.list_units("antygona", "pl")
    a.fetch_book(a.book_file("antygona"), tmp_path / "x", max_bytes=10_000, ticket=Ticket(Priority.VIEW))
    assert all(c.url.startswith((f"{BASE}/api/", f"{BASE}/media/")) for c in http.calls)


def test_unsupported_capabilities():
    a, _ = make()
    t = Ticket(Priority.VIEW)
    for call in (lambda: a.latest(1), lambda: a.page_descriptor("antygona", ticket=t)):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_work_units_and_file_of_one_book_make_one_detail_request():
    a, http = make()
    a.list_units("antygona", "pl")
    a.get_work("antygona")
    a.book_file("antygona")
    assert [c.url for c in http.calls] == [detail_url("antygona")]  # and the list is not asked for


def test_a_book_record_is_read_again_after_its_ttl_and_a_failure_is_not_kept():
    now = [0.0]
    a, http = make(clock=lambda: now[0])
    http.fail(detail_url("antygona"), SourceError("unavailable", "HTTP 500"))
    with pytest.raises(SourceError):
        a.get_work("antygona")
    http.add("GET", detail_url("antygona"), FakeResponse.from_file(FIX / "book-antygona.json"))
    http._failures.clear()  # noqa: SLF001
    a.get_work("antygona")
    now[0] = defaults.WOLNELEKTURY_DETAIL_TTL_S + 1
    a.get_work("antygona")
    assert len(http.calls) == 3


@pytest.mark.parametrize(
    ("first", "second", "requests"),
    [
        (Priority.INTERACTIVE, Priority.INTERACTIVE, 1),  # joined
        (Priority.BACKGROUND, Priority.INTERACTIVE, 2),  # the reader never waits behind background work
    ],
)
def test_concurrent_reads_of_one_book(first, second, requests):
    a, http = make()
    entered, release = threading.Event(), threading.Event()
    get_json = http.get_json

    def slow(url: str, *, priority: Any) -> Any:
        if not entered.is_set():
            entered.set()
            assert release.wait(5)
        return get_json(url, priority=priority)

    http.get_json = slow  # type: ignore[method-assign]
    one = threading.Thread(target=a.list_units, args=("antygona", "pl"), kwargs={"ticket": Ticket(first)})
    one.start()
    assert entered.wait(5)
    two = threading.Thread(target=a.list_units, args=("antygona", "pl"), kwargs={"ticket": Ticket(second)})
    two.start()
    two.join(0.5)
    release.set()
    one.join(5)
    two.join(5)
    assert len(http.calls) == requests


def test_covers_and_files_do_not_share_the_api_budget():
    a, _ = make()
    governor = Governor(a.host_classes)
    assert governor.classes_for(httpx.URL(detail_url("antygona"))) == ["api"]
    assert governor.classes_for(httpx.URL(f"{BASE}/robots.txt")) == ["api"]
    assert governor.classes_for(httpx.URL(f"{BASE}/media/book/cover/antygona.jpg")) == ["media"]
    assert {c.name: (c.rate_per_s, c.concurrency) for c in a.host_classes} == {
        "api": (1.0, 2),
        "media": (1.0, 2),
    }
