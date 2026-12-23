from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.islamhouse import IslamHouseAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "islamhouse"
API = "https://api3.islamhouse.com/v3/paV29H2gm56kvLPy/main"
AR1 = f"{API}/books/ar/ar/1/50/json"
EN1 = f"{API}/books/en/en/1/50/json"
ITEM = f"{API}/get-item/2847294/ar/json"
ALL = ["ar", "en"]
PDF = "https://d1.islamhouse.com/data/ar/ih_books/single_010/ar-salat-alfajr.pdf"


def data(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def item(lang: str, item_id: int) -> Any:
    return next(x for x in data(f"books-{lang}-1.json")["data"] if x["id"] == item_id)


def routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", AR1): FakeResponse.from_file(FIX / "books-ar-1.json"),
        ("GET", EN1): FakeResponse.from_file(FIX / "books-en-1.json"),
        ("GET", ITEM): FakeResponse.from_file(FIX / "item-ar-2847294.json"),
    }


class Clock:
    now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


def make(
    extra: dict[tuple[str, str], FakeResponse] | None = None,
    *,
    data_dir: Path | None = None,
    clock: Clock | None = None,
) -> tuple[IslamHouseAdapter, FakeSourceHttp]:
    c = clock or Clock()
    a = IslamHouseAdapter(data_dir=data_dir, clock=c, monotonic=c)
    http = FakeSourceHttp({**routes(), **(extra or {})}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def built(
    extra: dict[tuple[str, str], FakeResponse] | None = None, **kw: Any
) -> tuple[IslamHouseAdapter, FakeSourceHttp]:
    a, http = make(extra, **kw)
    assert code(lambda: a.search("x", 1, languages=ALL)) == "catalog_building"
    assert a.wait_for_index(5)
    return a, http


def code(fn) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(SourceError) as e:
        fn()
    return e.value.code


def test_info_and_host_classes() -> None:
    a = IslamHouseAdapter()
    assert a.info.id == "islamhouse" and a.info.book_format == "pdf"
    assert a.info.languages == ("ar", "en")
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    assert {c.name for c in a.host_classes} == {"api", "files"}
    check_caps("islamhouse", a.host_classes)


def test_status() -> None:
    assert IslamHouseAdapter().status()[0] == "unavailable"
    assert make()[0].status() == ("ok", None)


def test_the_index_is_built_in_the_background_arabic_first() -> None:
    a, http = built()
    assert [c.url for c in http.calls] == [AR1, EN1]
    assert all(c.priority == Priority.BACKGROUND and c.host_classes == ("api",) for c in http.calls)
    assert not a.catalog_building


def test_search_with_arabic_folding() -> None:
    a, http = built()
    res = a.search("الوسائل الفجر", 1, languages=ALL)  # the title stores the hamza decomposed
    (hit,) = res.items
    assert hit.source_key == "ar-2847294" and hit.content_type == "book"
    assert hit.title == item("ar", 2847294)["title"]  # the source's text, unaltered
    assert hit.creator == "فهد بن يحيى العماري" and hit.languages == ("ar",) and hit.cover_url is None
    assert hit.source_url == "https://islamhouse.com/ar/books/2847294/"
    assert res.next_page is None and len(http.calls) == 2


def test_search_english_with_cover_and_profile_language() -> None:
    a, _ = built()
    (hit,) = a.search("fortress muslim", 1, languages=["en"]).items
    assert hit.source_key == "en-2846907" and hit.creator == "Saeed Bin Ali Bin Wahf Al-Qahtani"
    assert hit.cover_url == item("en", 2846907)["image"]
    assert a.search("fortress muslim", 1, languages=["ar"]).items == ()


def test_search_without_a_query_or_a_served_language_makes_no_request() -> None:
    a, http = make()
    assert a.search("  ", 1, languages=ALL).items == ()
    assert a.search("islam", 1, languages=["fr"]).items == ()
    assert http.calls == []


def test_search_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "ISLAMHOUSE_SEARCH_PAGE_SIZE", 1)
    a, _ = built()
    first = a.search("the", 1, languages=ALL)
    assert len(first.items) == 1 and first.next_page == 2
    assert a.search("the", 2, languages=ALL).items[0].source_key != first.items[0].source_key


def test_the_walk_reads_every_page() -> None:
    d = data("books-ar-1.json")
    two = {"data": d["data"][1:], "links": {**d["links"], "pages_number": 2}}
    d["data"], d["links"]["pages_number"] = d["data"][:1], 2
    a, http = built(
        {("GET", AR1): FakeResponse.json(d), ("GET", AR1.replace("/1/50", "/2/50")): FakeResponse.json(two)}
    )
    assert len(http.calls) == 3
    assert a.search("الفجر", 1, languages=ALL).items


def test_the_index_is_kept_on_disk_and_refreshed_when_stale(tmp_path: Path) -> None:
    clock = Clock()
    built(data_dir=tmp_path, clock=clock)
    a, http = make(data_dir=tmp_path, clock=clock)
    assert a.search("الفجر", 1, languages=ALL).items  # no rebuild after a restart
    assert http.calls == []
    clock.now += defaults.ISLAMHOUSE_INDEX_MAX_AGE_S + 1
    assert a.search("الفجر", 1, languages=ALL).items  # the old copy answers during the refresh
    assert a.wait_for_index(5)
    assert [c.url for c in http.calls] == [AR1, EN1]


@pytest.mark.parametrize(
    "bad",
    [
        {"error": "Error: There is no Data"},
        {"data": [], "links": {"pages_number": 10**6, "total_items": 1}},
        {"data": [], "links": {"pages_number": 1, "total_items": 500}},  # the walk missed the books
        [],
    ],
)
def test_a_bad_list_fails_the_build_and_waits_before_retrying(bad: object) -> None:
    clock = Clock()
    a, http = make({("GET", AR1): FakeResponse.json(bad)}, clock=clock)
    assert code(lambda: a.search("x", 1, languages=ALL)) == "catalog_building"
    assert not a.wait_for_index(5)
    sent = len(http.calls)
    assert code(lambda: a.search("x", 1, languages=ALL)) == "unavailable"
    assert len(http.calls) == sent


def test_items_without_a_usable_pdf_are_left_out() -> None:
    d = data("books-ar-1.json")
    d["data"][0]["attachments"] = [{"extension_type": "DOC", "url": PDF.replace(".pdf", ".doc")}]
    d["data"][1]["attachments"][0]["url"] = "https://evil.example/a.pdf"
    del d["data"][1]["attachments"][1:]
    a, _ = built({("GET", AR1): FakeResponse.json(d)})
    for gone in d["data"][:2]:
        word = gone["title"].split()[0]
        assert gone["id"] not in [int(i.source_key[3:]) for i in a.search(word, 1, languages=["ar"]).items]


def test_get_work_cites_the_source_and_needs_no_index() -> None:
    a, http = make()
    w = a.get_work("ar-2847294")
    raw = data("item-ar-2847294.json")
    assert w.title == raw["title"] and w.creator == "فهد بن يحيى العماري"
    assert w.description is not None and w.description.startswith(raw["description"])
    assert "IslamHouse.com" in w.description and "تأليف: فهد بن يحيى العماري" in w.description
    assert w.source_url == "https://islamhouse.com/ar/books/2847294/"
    assert w.reading_direction == "rtl" and w.languages == ("ar",)
    a.list_units("ar-2847294", "ar")
    a.book_file("ar-2847294-1")
    assert [c.url for c in http.calls] == [ITEM]  # cached


@pytest.mark.parametrize("key", ["", "fr-1", "ar-", "ar-1-1", "../x", "ar-12345678901"])
def test_bad_work_key_makes_no_request(key: str) -> None:
    a, http = make()
    assert code(lambda: a.get_work(key)) == "not_found"
    assert http.calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"error": "Error: There is no Data"},
        {"type": "articles"},
        {"source_language": "ur"},
        {"translation_language": "en"},
        {"id": 5},
    ],
)
def test_an_item_that_is_not_that_arabic_book_is_not_found(change: dict[str, Any]) -> None:
    raw = data("item-ar-2847294.json")
    raw = change if "error" in change else {**raw, **change}
    a, _ = make({("GET", ITEM): FakeResponse.json(raw)})
    assert code(lambda: a.get_work("ar-2847294")) == "not_found"


def test_one_unit_per_pdf() -> None:
    a, _ = make()
    res = a.list_units("ar-2847294", "ar")
    assert res.complete
    assert [(u.source_key, u.unit_type, u.number, u.availability) for u in res.units] == [
        ("ar-2847294-1", "one_shot", None, "available")
    ]
    assert a.list_units("ar-2847294", "en").units == ()
    many = item("en", 2843289)
    many["translation_language"] = many.pop("translated_language")
    a, _ = make({("GET", f"{API}/get-item/2843289/en/json"): FakeResponse.json(many)})
    units = a.list_units("en-2843289", "en").units
    assert [(u.source_key, u.number) for u in units] == [(f"en-2843289-{n}", str(n)) for n in range(1, 5)]
    assert units[0].title == many["attachments"][0]["description"]
    assert a.book_file("en-2843289-3").url == many["attachments"][2]["url"]
    assert code(lambda: a.book_file("en-2843289-5")) == "not_found"
    assert code(lambda: a.book_file("en-2843289-0")) == "not_found"


def test_book_file_and_fetch(tmp_path: Path) -> None:
    a, http = make({("GET", PDF): FakeResponse.from_file(FIX / "tiny.pdf", "application/pdf")})
    ref = a.book_file("ar-2847294-1")
    assert ref == FileRef(url=PDF, format="pdf", size_hint=int(9.94 * 1024 * 1024))
    seen: list[int] = []
    a.book_progress = lambda done, total: seen.append(done)
    size = a.fetch_book(ref, tmp_path / "b.pdf", max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert size == (FIX / "tiny.pdf").stat().st_size and seen[-1] == size
    assert http.calls[-1].host_classes == ("files",) and http.calls[-1].priority == Priority.VIEW


@pytest.mark.parametrize("body", [b"<html>nope</html>", b""])
def test_fetch_book_rejects_a_non_pdf(tmp_path: Path, body: bytes) -> None:
    a, _ = make({("GET", PDF): FakeResponse(body=body, media_type="application/pdf")})
    ref = FileRef(url=PDF, format="pdf")
    dest = tmp_path / "b.pdf"
    assert (
        code(lambda: a.fetch_book(ref, dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))) == "unavailable"
    )
    assert not dest.exists()


def test_fetch_book_cap_and_preempted_partial(tmp_path: Path) -> None:
    a, http = make({("GET", PDF): FakeResponse(body=b"%PDF-" + b"x" * 100)})
    ref = FileRef(url=PDF, format="pdf")
    dest = tmp_path / "b.pdf"
    assert code(lambda: a.fetch_book(ref, dest, max_bytes=10, ticket=Ticket(Priority.VIEW))) == "too_large"
    dest.write_bytes(b"%PDF-part")
    http.fail(PDF, SourceError("preempted"))
    assert code(lambda: a.fetch_book(ref, dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))) == "preempted"
    assert dest.exists()


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/data/a.pdf",
        "http://d1.islamhouse.com/data/a.pdf",
        "https://d1.islamhouse.com/tasks/a.pdf",
        "https://d1.islamhouse.com/data/../tasks/a.pdf",
        "https://d1.islamhouse.com/data/%2E%2E/tasks/a.pdf",
        "https://d1.islamhouse.com/data/a%2Fb.pdf",
        "https://d1.islamhouse.com/data/a.pdf?x=1",
        "https://u@d1.islamhouse.com/data/a.pdf",
        "https://d1.islamhouse.com:8443/data/a.pdf",
        "https://d1.islamhouse.com/data/a.doc",
        "https://[bad",
    ],
)
def test_other_links_are_refused(tmp_path: Path, url: str) -> None:
    a, http = make()
    ref = FileRef(url=url, format="pdf")
    t = Ticket(Priority.VIEW)
    assert code(lambda: a.fetch_book(ref, tmp_path / "x", max_bytes=10, ticket=t)) == "forbidden_host"
    assert code(lambda: a.fetch_cover(url.replace(".pdf", ".jpg").replace(".doc", ".svg"), ticket=t)) == (
        "forbidden_host"
    )
    assert http.calls == []


def test_fetch_cover() -> None:
    url = item("en", 2846907)["image"]
    a, _ = make({("GET", url): FakeResponse(body=b"png", media_type="image/png")})
    assert a.fetch_cover(url, ticket=Ticket(Priority.INTERACTIVE)).data == b"png"


def test_resolve_url_and_capabilities() -> None:
    a, _ = make()
    assert a.resolve_url("https://islamhouse.com/ar/books/203277/") == "ar-203277"
    assert a.resolve_url("https://www.islamhouse.com/en/books/2380") == "en-2380"
    assert a.resolve_url("https://islamhouse.com/ar/articles/2380/") is None
    assert a.resolve_url("https://example.com/ar/books/2380/") is None
    t = Ticket(Priority.VIEW)
    assert code(lambda: a.page_descriptor("ar-1-1", ticket=t)) == "capability"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_a_transport_failure_marks_the_source_down() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    http.fail(ITEM, "tls")
    assert code(lambda: a.get_work("ar-2847294")) == "unavailable"
    assert a.status()[0] == "unavailable"
    assert code(lambda: a.get_work("ar-2847294")) == "unavailable"
    assert len(http.calls) == 1


def test_robots_allow_the_requested_paths() -> None:
    ua = "OneShelf/2"
    api = Protego.parse((FIX / "robots-api.txt").read_text(encoding="utf-8"))
    files = Protego.parse((FIX / "robots-files.txt").read_text(encoding="utf-8"))
    assert api.can_fetch(AR1, ua) and api.can_fetch(ITEM, ua)
    assert files.can_fetch(PDF, ua)
    assert not files.can_fetch("https://d1.islamhouse.com/tasks/x", ua)


def test_list_pages_are_streamed_to_a_file_with_their_own_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Home server 2026-12-23: a list page carries whole book texts in full_description (Arabic page 40: 81.5 MB),
    # far above the JSON cap of get_json; the walk downloads each page into a file under its own cap instead.
    d = data("books-ar-1.json")
    d["data"][0]["full_description"] = "نص " * 50_000
    a, _ = built({("GET", AR1): FakeResponse.json(d)}, data_dir=tmp_path)
    assert a.search("الفجر", 1, languages=ALL).items
    a.close()
    assert "full_description" not in (tmp_path / "islamhouse_index.json").read_text(encoding="utf-8")
    assert not [
        p for p in tmp_path.iterdir() if p.name != "islamhouse_index.json"
    ]  # no list file left behind
    monkeypatch.setattr(defaults, "ISLAMHOUSE_LIST_MAX_BYTES", 1000)
    b, _ = make({("GET", AR1): FakeResponse.json(d)})
    assert code(lambda: b.search("x", 1, languages=ALL)) == "catalog_building"
    assert not b.wait_for_index(5)  # too_large fails the build, which then waits before retrying
    assert b._failed_at is not None
    b.close()


def test_latest_is_newest_added_first_in_both_languages(monkeypatch: pytest.MonkeyPatch) -> None:
    a, http = built()
    res = a.latest(1)
    assert [i.source_key for i in res.items] == [
        "ar-2847294",  # 1797759422
        "ar-2847248",  # 1795918652
        "ar-2847195",  # 1795097760
        "en-2847107",  # 1794759240
        "en-2846907",  # 1792419398
        "en-2843289",  # 1766493377
    ]
    assert res.next_page is None and len(http.calls) == 2
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 4)
    assert a.latest(1).next_page == 2 and len(a.latest(2).items) == 2
    monkeypatch.setattr(defaults, "LATEST_MAX_PAGE", 1)
    assert a.latest(1).next_page is None and a.latest(2).items == () and a.latest(0).items == ()


def test_latest_before_the_index_exists_is_catalog_building() -> None:
    a, _ = make()
    assert code(lambda: a.latest(1)) == "catalog_building"
    assert a.wait_for_index(5)
    assert a.latest(1).items


def test_latest_from_an_index_saved_without_dates_orders_by_id(tmp_path: Path) -> None:
    clock = Clock()
    built(data_dir=tmp_path, clock=clock)
    path = tmp_path / "islamhouse_index.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        del row["added"]
    path.write_text(json.dumps(rows), encoding="utf-8")
    os.utime(path, (clock.now, clock.now))
    a, http = make(data_dir=tmp_path, clock=clock)
    ids = [int(i.source_key[3:]) for i in a.latest(1).items]
    assert ids == sorted(ids, reverse=True) and http.calls == []
