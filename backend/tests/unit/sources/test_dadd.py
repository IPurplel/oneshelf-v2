from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.dadd import DaddAdapter
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "dadd"
URL1 = "https://dadd-initiative.org/assets/js/stories1-data.js"
URL2 = "https://dadd-initiative.org/assets/js/stories2-data.js"
BLOB = "https://daddwebmedia.blob.core.windows.net/library"
JS = "application/javascript"
ALL = ["ar", "en"]


def raw(n: int) -> str:
    return (FIX / f"stories{n}-data.js").read_text(encoding="utf-8")


def data(n: int) -> dict:  # type: ignore[type-arg]
    return json.loads(raw(n).split("=", 1)[1].rstrip().rstrip(";"))


def js(n: int, value: object) -> FakeResponse:
    body = f"window.DADD_STORIES_{n}={json.dumps(value, ensure_ascii=False)};"
    return FakeResponse(body=body.encode(), media_type=JS)


def routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", URL1): FakeResponse.from_file(FIX / "stories1-data.js", JS),
        ("GET", URL2): FakeResponse.from_file(FIX / "stories2-data.js", JS),
    }


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(
    extra: dict[tuple[str, str], FakeResponse] | None = None, clock: Clock | None = None
) -> tuple[DaddAdapter, FakeSourceHttp]:
    a = DaddAdapter(clock=clock or Clock())
    http = FakeSourceHttp({**routes(), **(extra or {})}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def code(fn) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(SourceError) as e:
        fn()
    return e.value.code


def pdf_url(n: int, story: int, kind: str) -> str:
    return next(s for s in data(n)["stories"] if s["id"] == story)["pdfs"][kind]["url"]


def test_info_and_host_classes() -> None:
    a = DaddAdapter()
    assert a.info.id == "dadd" and a.info.book_format == "pdf"
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    assert {c.name for c in a.host_classes} == {"site", "files"}
    check_caps("dadd", a.host_classes)


def test_status() -> None:
    assert DaddAdapter().status()[0] == "unavailable"
    assert make()[0].status() == ("ok", None)


def test_search_matches_title_with_arabic_folding() -> None:
    a, http = make()
    res = a.search("الاسد", 1, languages=ALL)  # written without the hamza
    assert [i.source_key for i in res.items] == ["1-019"]
    item = res.items[0]
    assert item.title == "الأسد الصغير" and item.content_type == "book"
    assert item.languages == ("ar", "en") and item.original_language is None
    assert item.creator == "ريك شان فراي"
    assert item.cover_url and item.cover_url.startswith(f"{BLOB}/dadd-stories-1/019-")
    assert item.cover_url.endswith(".webp")
    assert item.source_url == "https://dadd-initiative.org/library/dadd-stories-1/"
    assert res.next_page is None
    assert [c.url for c in http.calls] == [URL1, URL2]
    assert [c.host_classes for c in http.calls] == [("site",), ("site",)]


def test_search_covers_both_collections_and_is_cached() -> None:
    a, http = make()
    res = a.search("كيف طار", 1, languages=["ar"])
    assert [(i.source_key, i.languages, i.original_language) for i in res.items] == [("2-001", ("ar",), "ar")]
    a.search("كرتي", 1, languages=ALL)
    assert len(http.calls) == 2


def test_search_respects_profile_languages() -> None:
    a, _ = make()
    assert a.search("كيف طار", 1, languages=["en"]).items == ()
    assert a.search("كرتي", 1, languages=["en"]).items[0].source_key == "1-002"


def test_search_blank_query_makes_no_request() -> None:
    a, http = make()
    assert a.search("  ", 1, languages=ALL).items == ()
    assert http.calls == []


def test_search_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "DADD_SEARCH_PAGE_SIZE", 2)
    a, _ = make()
    first = a.search("مغامرات", 1, languages=ALL)
    every = [i.source_key for i in first.items]
    page = first.next_page
    while page is not None:
        res = a.search("مغامرات", page, languages=ALL)
        every += [i.source_key for i in res.items]
        page = res.next_page
    assert len(every) == len(set(every)) and "1-001" in every


def test_get_work_has_licence_and_credits() -> None:
    a, _ = make()
    w = a.get_work("1-019")
    assert w.description is not None
    assert "CC BY-NC-SA 4.0" in w.description
    assert "رنا المدهون" in w.description  # translator: CC attribution
    assert "Mustard Seed Books" in w.description  # illustrator
    assert w.reading_direction == "auto"  # the reader turns an Arabic PDF track right-to-left
    assert w.languages == ("ar", "en")
    # collection 2 has no per-story licence field: the collection page's statement applies
    w2 = a.get_work("2-001")
    assert w2.description and "CC BY-SA 4.0" in w2.description


@pytest.mark.parametrize("key", ["", "3-001", "1-1", "1-0019", "../x", "1-019-ar"])
def test_bad_work_key_makes_no_request(key: str) -> None:
    a, http = make()
    assert code(lambda: a.get_work(key)) == "not_found"
    assert http.calls == []


def test_unknown_story_is_not_found() -> None:
    assert code(lambda: make()[0].get_work("1-099")) == "not_found"


def test_one_unit_per_language() -> None:
    a, _ = make()
    for lang in ALL:
        res = a.list_units("1-002", lang)
        assert res.complete
        assert [(u.source_key, u.unit_type, u.availability) for u in res.units] == [
            (f"1-002-{lang}", "one_shot", "available")
        ]
    assert [u.source_key for u in a.list_units("2-001", "ar").units] == ["2-001-ar"]
    assert a.list_units("2-001", "en").units == ()


def test_book_file_picks_the_language_and_the_reading_pdf() -> None:
    a, _ = make()
    assert a.book_file("1-002-ar") == FileRef(url=pdf_url(1, 2, "arabic"), format="pdf")
    assert a.book_file("1-002-en").url == pdf_url(1, 2, "english")
    assert a.book_file("2-001-ar").url == pdf_url(2, 1, "reading")
    assert code(lambda: a.book_file("2-001-en")) == "not_found"
    assert code(lambda: a.book_file("1-002-de")) == "not_found"


def test_fetch_book(tmp_path: Path) -> None:
    url = pdf_url(1, 2, "arabic")
    a, http = make({("GET", url): FakeResponse.from_file(FIX / "tiny.pdf", "application/pdf")})
    seen: list[int] = []
    a.book_progress = lambda done, total: seen.append(done)
    size = a.fetch_book(
        a.book_file("1-002-ar"), tmp_path / "s.pdf", max_bytes=10**6, ticket=Ticket(Priority.VIEW)
    )
    assert size == (FIX / "tiny.pdf").stat().st_size == (tmp_path / "s.pdf").stat().st_size
    assert seen[-1] == size
    assert http.calls[-1].host_classes == ("files",) and http.calls[-1].priority == Priority.VIEW


@pytest.mark.parametrize("body", [b"<html>nope</html>", b""])
def test_fetch_book_rejects_a_non_pdf(tmp_path: Path, body: bytes) -> None:
    url = pdf_url(1, 2, "arabic")
    a, _ = make({("GET", url): FakeResponse(body=body, media_type="application/pdf")})
    dest = tmp_path / "s.pdf"
    ref = FileRef(url=url, format="pdf")
    assert (
        code(lambda: a.fetch_book(ref, dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))) == "unavailable"
    )
    assert not dest.exists()


def test_fetch_book_cap_and_preempted_partial(tmp_path: Path) -> None:
    url = pdf_url(1, 2, "arabic")
    a, http = make({("GET", url): FakeResponse(body=b"%PDF-" + b"x" * 100)})
    ref = FileRef(url=url, format="pdf")
    dest = tmp_path / "s.pdf"
    assert code(lambda: a.fetch_book(ref, dest, max_bytes=10, ticket=Ticket(Priority.VIEW))) == "too_large"
    dest.write_bytes(b"%PDF-part")
    http.fail(url, SourceError("preempted"))
    assert code(lambda: a.fetch_book(ref, dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))) == "preempted"
    assert dest.exists()


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/library/dadd-stories-1/001-a/b.pdf",
        "http://daddwebmedia.blob.core.windows.net/library/dadd-stories-1/001-a/b.pdf",
        f"{BLOB}/dadd-stories-3/001-a/b.pdf",
        f"{BLOB}/dadd-stories-1/001-a/b.exe",
        f"{BLOB}/dadd-stories-1/001-a/b.pdf?x=1",
        f"{BLOB}/dadd-stories-1/%2E%2E/b.pdf",
        f"{BLOB}/dadd-stories-1/001-a%2Fb/c.pdf",
        "https://u@daddwebmedia.blob.core.windows.net/library/dadd-stories-1/001-a/b.pdf",
        "https://daddwebmedia.blob.core.windows.net:8443/library/dadd-stories-1/001-a/b.pdf",
        "https://[bad",
    ],
)
def test_fetch_book_refuses_other_links(tmp_path: Path, url: str) -> None:
    a, http = make()
    ref = FileRef(url=url, format="pdf")
    assert code(lambda: a.fetch_book(ref, tmp_path / "x", max_bytes=10, ticket=Ticket(Priority.VIEW))) == (
        "forbidden_host"
    )
    assert http.calls == []


def test_a_bad_link_in_the_data_is_not_offered() -> None:
    d = data(1)
    d["stories"][1]["pdfs"]["arabic"]["url"] = "https://evil.example/a.pdf"
    d["stories"][1]["cover"] = {"url": "https://evil.example/c.webp", "url_small": None}
    a, _ = make({("GET", URL1): js(1, d)})
    w = a.get_work("1-002")
    assert w.languages == ("en",) and w.cover_url is None
    assert code(lambda: a.book_file("1-002-ar")) == "not_found"


def test_a_story_without_an_open_licence_is_left_out() -> None:
    d = data(1)
    d["stories"][0]["license"] = "All rights reserved"
    d["stories"][1] = "junk"
    a, _ = make({("GET", URL1): js(1, d)})
    for key in ("1-001", "1-002"):
        assert code(lambda k=key: a.get_work(k)) == "not_found"
    assert a.get_work("1-003")


@pytest.mark.parametrize(
    "body",
    [
        b"alert(1)",
        b"window.DADD_STORIES_1={broken",
        b"window.DADD_STORIES_1=[1];",
        b'window.DADD_STORIES_1={"stories":[]};',
        b'window.DADD_STORIES_1={"stories":[]};alert(1)',
        b'window.DADD_STORIES_2={"stories":[]};',
    ],
)
def test_unexpected_data_file_is_a_parse_error(body: bytes) -> None:
    bad = FakeResponse(body=body, media_type=JS)
    a, _ = make({("GET", URL1): bad, ("GET", URL2): bad})
    assert code(lambda: a.get_work("1-001")) == "parse_error"


def test_cache_expires_and_a_failed_refresh_keeps_the_old_copy() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    a.get_work("1-001")
    clock.now += defaults.DADD_CATALOG_TTL_S + 1
    a.get_work("1-001")
    assert len(http.calls) == 4
    clock.now += defaults.DADD_CATALOG_TTL_S + 1
    http.fail(URL1, "connect")
    assert a.get_work("1-001")
    calls = len(http.calls)
    assert a.get_work("1-001")  # no new request for a while after the failure
    assert len(http.calls) == calls


def test_first_load_failure_marks_the_source_down() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    http.fail(URL1, "tls")
    assert code(lambda: a.get_work("1-001")) == "unavailable"
    assert a.status() == ("unavailable", "tls")
    assert code(lambda: a.get_work("1-001")) == "unavailable"
    assert len(http.calls) == 1


def test_fetch_cover() -> None:
    a, _ = make()
    url = a.get_work("1-002").cover_url
    assert url
    a2, http = make({("GET", url): FakeResponse(body=b"RIFF", media_type="image/webp")})
    img = a2.fetch_cover(url, ticket=Ticket(Priority.INTERACTIVE))
    assert img.data == b"RIFF" and img.media_type == "image/webp"
    assert http.calls[-1].host_classes == ("files",)
    for bad in ("https://evil.example/c.webp", f"{BLOB}/dadd-stories-1/001-a/b.pdf"):
        assert code(lambda u=bad: a2.fetch_cover(u, ticket=Ticket(Priority.INTERACTIVE))) == "forbidden_host"


def test_resolve_url_of_a_story_file() -> None:
    a = DaddAdapter()
    assert a.resolve_url(pdf_url(1, 19, "english")) == "1-019"
    assert a.resolve_url(pdf_url(2, 1, "print")) == "2-001"
    assert a.resolve_url("https://dadd-initiative.org/library/dadd-stories-1/") is None
    assert a.resolve_url("https://evil.example/library/dadd-stories-1/001-a/b.pdf") is None


def test_latest_is_the_catalogue_arabic_originals_first() -> None:
    a, http = make()
    res = a.latest(1)
    # no dates in the data: collection 2 (original Arabic, the later collection) first, each in file order
    keys = ["2-001", "2-002", "2-003", "1-001", "1-002", "1-003", "1-019"]
    assert [i.source_key for i in res.items] == keys
    assert res.next_page is None
    lion = res.items[-1]
    assert lion == a.search("الاسد", 1, languages=ALL).items[0]  # the same fields as search, cover included
    assert lion.cover_url and lion.cover_url.endswith(".webp")
    assert [c.url for c in http.calls] == [URL1, URL2]
    assert {c.priority for c in http.calls} == {Priority.INTERACTIVE}


def test_latest_pages_with_the_latest_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 3)
    a, http = make()
    first, second, third = a.latest(1), a.latest(2), a.latest(3)
    assert (first.next_page, second.next_page, third.next_page) == (2, 3, None)
    assert [len(r.items) for r in (first, second, third)] == [3, 3, 1]
    assert a.latest(0).items == () and a.latest(defaults.LATEST_MAX_PAGE + 1).items == ()
    assert len(http.calls) == 2  # the catalogue in memory serves every page


def test_latest_last_page_is_the_latest_max_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 1)
    monkeypatch.setattr(defaults, "LATEST_MAX_PAGE", 2)
    a, _ = make()
    assert a.latest(2).next_page is None and a.latest(3).items == ()


def test_latest_forwards_the_ticket() -> None:
    a, http = make()
    t = Ticket(Priority.BACKGROUND)
    a.latest(1, ticket=t)
    assert [c.ticket for c in http.calls] == [t, t]


def test_unsupported_capabilities() -> None:
    a, _ = make()
    assert code(lambda: a.page_descriptor("1-001-ar", ticket=Ticket(Priority.VIEW))) == "capability"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


@pytest.mark.parametrize(("broken", "works", "gone"), [(URL1, "2-001", "1-001"), (URL2, "1-001", "2-001")])
def test_one_unusable_data_file_leaves_the_other_collection(broken: str, works: str, gone: str) -> None:
    a, _ = make({("GET", broken): FakeResponse(body=b"alert(1)", media_type=JS)})
    assert a.get_work(works)
    assert code(lambda: a.get_work(gone)) == "not_found"


def test_a_refresh_with_one_unusable_file_keeps_that_collection() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    a.get_work("2-001")
    clock.now += defaults.DADD_CATALOG_TTL_S + 1
    http.add("GET", URL2, FakeResponse(body=b"alert(1)", media_type=JS))
    assert a.get_work("2-001") and a.get_work("1-001")
    calls = len(http.calls)
    clock.now += 601  # looked at again soon, not only after a day
    a.get_work("2-001")
    assert len(http.calls) == calls + 2


def test_a_running_refresh_does_not_block_readers_of_the_old_copy() -> None:
    clock = Clock()
    a, _ = make(clock=clock)
    a.get_work("1-001")
    clock.now += defaults.DADD_CATALOG_TTL_S + 1
    got: list[str] = []
    with a._lock:  # another caller is refreshing
        t = threading.Thread(target=lambda: got.append(a.get_work("1-001").source_key), daemon=True)
        t.start()
        t.join(2)
        assert got == ["1-001"]


@pytest.mark.parametrize("language", ["ar-SA", "AR"])
def test_search_normalises_profile_language_codes(language: str) -> None:
    a, _ = make()
    assert [i.source_key for i in a.search("كيف طار", 1, languages=[language]).items] == ["2-001"]


@pytest.mark.parametrize("folder", ["dadd-stories-1/003-a", "dadd-stories-2/002-a"])
def test_a_file_of_another_story_is_not_offered(folder: str) -> None:
    d = data(1)
    d["stories"][1]["pdfs"]["arabic"]["url"] = f"{BLOB}/{folder}/b.pdf"
    d["stories"][1]["cover"] = {"url": f"{BLOB}/{folder}/c.webp", "url_small": None}
    a, _ = make({("GET", URL1): js(1, d)})
    w = a.get_work("1-002")
    assert w.languages == ("en",) and w.cover_url is None
    assert code(lambda: a.book_file("1-002-ar")) == "not_found"


def test_robots_allows_the_data_files() -> None:
    rules = Protego.parse((FIX / "robots-site.txt").read_text(encoding="utf-8"))
    assert rules.can_fetch(URL1, "OneShelf") and rules.can_fetch(URL2, "OneShelf")
    assert not rules.can_fetch("https://dadd-initiative.org/admin/", "OneShelf")
