"""OAPEN Library adapter: OAI-PMH harvest into a local index, search, PDF download. Offline (fixtures)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.oapen import OapenAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "oapen"
BASE = "https://library.oapen.org/oai/request?verb=ListRecords"
FIRST = f"{BASE}&metadataPrefix=xoai&set=com_20.500.12657_5"
NEXT = f"{BASE}&resumptionToken=xoai%2F%2F%2Fcom_20.500.12657_5%2F100"
PDF = "https://library.oapen.org/bitstream/20.500.12657/60336/1/"


def fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type="text/xml")


def routes() -> dict[tuple[str, str], FakeResponse]:
    return {("GET", FIRST): fx("list_p1.xml"), ("GET", NEXT): fx("list_last.xml")}


class Clock:
    def __init__(self) -> None:
        self.t = 1_800_000_000.0

    def __call__(self) -> float:
        return self.t


Made = tuple[OapenAdapter, FakeSourceHttp]


@pytest.fixture
def make(tmp_path: Path) -> Iterator[object]:
    made: list[OapenAdapter] = []

    def _make(r: dict[tuple[str, str], FakeResponse] | None = None, **kw: object) -> Made:
        a = OapenAdapter(data_dir=tmp_path, **kw)  # type: ignore[arg-type]
        http = FakeSourceHttp(routes() if r is None else r, classes=a.host_classes)
        a.bind_http(http)
        made.append(a)
        return a, http

    yield _make
    for a in made:
        a.close()


def build(a: OapenAdapter) -> None:
    a.start_build()
    assert a.wait_built(5)


def ids(a: OapenAdapter, q: str, languages: tuple[str, ...] = (), page: int = 1) -> list[str]:
    return [i.source_key for i in a.search(q, page, languages=languages).items]


def test_info_and_host_classes(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    assert a.info.id == "oapen" and a.info.book_format == "pdf" and a.info.languages is None
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    check_caps("oapen", a.host_classes)
    assert [c.rate_per_s for c in a.host_classes] == [0.1]  # robots Crawl-delay: 10


def test_harvest_follows_the_token_at_background_priority(make) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    build(a)
    assert [c.url for c in http.calls] == [FIRST, NEXT]
    assert {c.priority for c in http.calls} == {Priority.BACKGROUND}
    assert all(list(c.host_classes) == ["site"] for c in http.calls)


ALL_KEYS = ("101963", "91424", "60336", "35280", "115027", "64130", "114175", "27590", "42789", "120154",
            "900001", "900002", "900003", "900004")  # fmt: skip


def test_only_open_licensed_pdf_books_are_listed(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    have = {k for k in ALL_KEYS if a.has(k)}
    # open licence on the PDF (101963, 60336, 115027, 64130, 42789, 900001) or only in dc.rights (900002)
    assert have == {"101963", "60336", "115027", "64130", "42789", "900001", "900002", "900004"}


def test_search_maps_metadata(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    a_res = a.search("تاريخ الأندلس", 1, languages=["ar"])
    (item,) = a_res.items
    assert item.source_key == "900001" and item.title == "تاريخ اللغة العربية في الأندلس"
    assert item.creator == "الخوارزمي، أحمد"
    assert item.languages == ("ar",) and item.original_language == "ar" and item.content_type == "book"
    assert item.source_url == "https://library.oapen.org/handle/20.500.12657/900001"
    assert item.description is not None and item.description.startswith("CC BY 4.0")
    assert item.cover_url is None  # search results have none: a cover costs two slots of the 10 s crawl delay


def test_editors_stand_in_for_missing_authors(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    assert a.get_work("101963").creator


def test_language_filter_and_arabic_first_for_arabic_profiles(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    assert ids(a, "Licence only", ("ar",)) == []
    assert ids(a, "Licence only", ("ar", "en")) == ["900002"]
    assert a.search("Licence only", 1, languages=["de"]).items == ()


def test_order_follows_profile_language_order(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    assert ids(a, "أحمد", ("ar", "en")) == ["900001", "900004"]
    assert ids(a, "أحمد", ("en", "ar")) == ["900004", "900001"]
    assert ids(a, "  ") == []


def test_paging(make, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(defaults, "OAPEN_PAGE_SIZE", 1)
    a, _ = make()
    build(a)
    first = a.search("أحمد", 1, languages=["ar", "en"])
    assert [i.source_key for i in first.items] == ["900001"] and first.next_page == 2
    last = a.search("أحمد", 2, languages=["ar", "en"])
    assert [i.source_key for i in last.items] == ["900004"] and last.next_page is None


def test_first_search_starts_the_harvest_and_says_building(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.search("x", 1, languages=[])
    assert e.value.code == "catalog_building"
    assert a.wait_built(5)
    assert ids(a, "Licence only") == ["900002"]


def test_harvest_resumes_from_the_stored_token_after_a_restart(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make({("GET", FIRST): fx("list_p1.xml"), ("GET", NEXT): FakeResponse(status=404)})
    a.start_build()
    a.wait_built(5)
    assert a.has("60336") and not a.has("900001")  # partial index already answers
    a.close()
    b, http = make()
    build(b)
    assert [c.url for c in http.calls] == [NEXT]
    assert b.has("900001")


def test_transient_errors_are_retried(make, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(defaults, "OAPEN_RETRY_S", 0.01)
    a, http = make()
    calls = {"n": 0}
    real = http.get_bytes

    def flaky(url: str, **kw: object):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 1:
            raise SourceError("rate_limited", "429")
        return real(url, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(http, "get_bytes", flaky)
    build(a)
    assert a.has("900001") and calls["n"] == 3


def test_a_refusal_stops_the_harvest_at_once(make) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    http.fail(FIRST, SourceError("robots_disallowed", "no"))
    a.start_build()
    a.wait_built(5)
    assert len(http.calls) == 1
    with pytest.raises(SourceError) as e:
        a.search("x", 1, languages=[])
    assert e.value.code == "unavailable"


def test_daily_request_budget_stops_and_resumes_next_day(make, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(defaults, "OAPEN_DAILY_HARVEST_REQUESTS", 1)
    clock = Clock()
    a, http = make(clock=clock)
    build(a)
    a.search("x", 1, languages=[])
    a.wait_built(5)
    assert [c.url for c in http.calls] == [FIRST]
    clock.t += 86400
    a.search("x", 1, languages=[])
    a.wait_built(5)
    assert [c.url for c in http.calls] == [FIRST, NEXT]


def old_index(directory: Path, day: str, count: int) -> None:
    """An index as the previous harvest code left it: its own request count in the meta table."""
    with closing(sqlite3.connect(directory / "oapen_catalog.sqlite")) as db, db:
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.executemany("INSERT INTO meta VALUES (?, ?)", [("day", day), ("day_count", str(count))])


@pytest.mark.parametrize(("day", "carried"), [("2027-01-15", 7), ("2027-01-14", 0)])
def test_a_new_request_counter_starts_from_the_old_harvest_count(  # type: ignore[no-untyped-def]
    make, tmp_path: Path, day: str, carried: int
) -> None:
    old_index(tmp_path, day, 7)
    a, http = make(clock=Clock())  # 2027-01-15
    build(a)
    state = json.loads((tmp_path / "oapen_requests.json").read_text(encoding="utf-8"))
    assert len(http.calls) == 2
    assert (state["harvest"], state["total"], state["covers"]) == (carried + 2, carried + 2, 0)


def test_the_old_count_stops_the_harvest_at_the_daily_cap(  # type: ignore[no-untyped-def]
    make, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "OAPEN_DAILY_HARVEST_REQUESTS", 7)
    old_index(tmp_path, "2027-01-15", 7)
    a, http = make(clock=Clock())
    build(a)
    assert http.calls == []


def test_stale_index_is_refreshed_incrementally_and_deletions_apply(make) -> None:  # type: ignore[no-untyped-def]
    clock = Clock()  # 2027-01-15
    a, http = make(clock=clock)
    build(a)
    gone = (
        fx("list_p1.xml")
        .content()
        .replace(
            b"<record><header><identifier>oai:library.oapen.org:20.500.12657/101963</identifier>",
            b'<record><header status="deleted"><identifier>oai:library.oapen.org:20.500.12657/101963</identifier>',
        )
    )
    gone = gone.replace(b"xoai///com_20.500.12657_5/100</resumptionToken>", b"</resumptionToken>")
    since = f"{FIRST}&from=2027-01-15"
    http.add("GET", since, FakeResponse(body=gone, media_type="text/xml"))
    clock.t += defaults.OAPEN_CATALOG_MAX_AGE_S + 1
    a.search("x", 1, languages=[])
    a.wait_built(5)
    assert http.calls[-1].url == since
    assert not a.has("101963") and a.has("900001")


def test_bad_resumption_token_restarts_the_harvest(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make({("GET", FIRST): fx("list_p1.xml"), ("GET", NEXT): FakeResponse(status=404)})
    a.start_build()
    a.wait_built(5)
    a.close()
    b, http = make({("GET", NEXT): fx("error_bad_token.xml"), ("GET", FIRST): fx("list_p1.xml")})
    b.start_build()
    b.wait_built(5)
    assert [c.url for c in http.calls][:2] == [NEXT, FIRST]


def test_work_units_and_book_file(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    work = a.get_work("60336")
    assert work.title and work.reading_direction == "ltr" and work.source_key == "60336"
    assert a.get_work("900001").reading_direction == "rtl"
    (unit,) = a.list_units("60336", "de").units
    assert (unit.source_key, unit.unit_type, unit.availability) == ("60336", "one_shot", "available")
    ref = a.book_file("60336")
    assert ref.format == "pdf" and ref.url.startswith(PDF) and ref.url.endswith(".pdf") and ref.size_hint


@pytest.mark.parametrize("key", ["1", "abc", "../etc", ""])
def test_unknown_key_is_not_found(make, key: str) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    with pytest.raises(SourceError) as e:
        a.get_work(key)
    assert e.value.code == "not_found"


def test_resolve_url(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    handle = "https://library.oapen.org/handle/20.500.12657/60336"
    assert a.resolve_url(handle) == "60336"
    assert a.resolve_url(a.book_file("60336").url) == "60336"
    assert a.resolve_url("https://evil.example/handle/20.500.12657/60336") is None
    assert ids(a, handle) == ["60336"]


def test_fetch_book_downloads_the_pdf(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    build(a)
    ref = a.book_file("60336")
    http.add("GET", ref.url, FakeResponse(body=b"%PDF-1.7 x", media_type="application/pdf"))
    seen: list[int] = []
    a.book_progress = lambda done, total: seen.append(done)
    dest = tmp_path / "b.pdf"
    assert a.fetch_book(ref, dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW)) == 10
    assert dest.read_bytes() == b"%PDF-1.7 x" and seen
    assert http.calls[-1].priority == Priority.VIEW


@pytest.mark.parametrize(
    "url",
    [
        "http://library.oapen.org/bitstream/20.500.12657/1/1/a.pdf",
        "https://evil.example/bitstream/20.500.12657/1/1/a.pdf",
        "https://library.oapen.org:444/bitstream/20.500.12657/1/1/a.pdf",
        "https://library.oapen.org/bitstream/20.500.12657/1/1/a.pdf?x=1",
        "https://library.oapen.org/bitstream/20.500.12657/1/1/..%2Fa.pdf",
        "https://library.oapen.org/discover/a.pdf",
        "https://library.oapen.org/bitstream/20.500.12657/1/1/a.epub",
    ],
)
def test_fetch_book_refuses_other_urls(make, tmp_path: Path, url: str) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(url, "pdf"), tmp_path / "x", max_bytes=10, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "forbidden_host" and not http.calls


def test_fetch_book_rejects_a_non_pdf_body(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    url = f"{PDF}a.pdf"
    http.add("GET", url, FakeResponse(body=b"<html>slow down</html>", media_type="text/html"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(url, "pdf"), tmp_path / "x", max_bytes=100, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "unavailable" and not (tmp_path / "x").exists()


def test_unsupported_methods(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    for call in (lambda: a.page_descriptor("1", ticket=Ticket(Priority.VIEW)),):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_status_and_building_flag(make) -> None:  # type: ignore[no-untyped-def]
    assert OapenAdapter().status()[0] == "unavailable"
    a, _ = make()
    assert a.status() == ("ok", None) and a.catalog_building is False


def test_hostile_xml_is_refused(make) -> None:  # type: ignore[no-untyped-def]
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><OAI-PMH>&a;</OAI-PMH>'
    a, _ = make({("GET", FIRST): FakeResponse(body=bomb, media_type="text/xml")})
    a.start_build()
    a.wait_built(5)
    with pytest.raises(SourceError) as e:
        a.search("x", 1, languages=[])
    assert e.value.code == "unavailable"


def test_language_filter_matches_whole_codes_only(make) -> None:  # type: ignore[no-untyped-def]
    page = (FIX / "list_last.xml").read_text()
    assert ">eng<" in page
    changed = FakeResponse(page.replace(">eng<", ">arm<").encode(), media_type="text/xml")
    a, _ = make({**routes(), ("GET", NEXT): changed})
    build(a)
    assert ids(a, "Licence only", ("arm",)) == ["900002"]
    assert ids(a, "Licence only", ("ar",)) == []


def test_a_corrupt_index_is_unavailable_not_building(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    (tmp_path / "oapen_catalog.sqlite").write_bytes(b"not a database " * 100)
    with pytest.raises(SourceError) as e:
        a.search("x", 1, languages=[])
    assert e.value.code == "unavailable"


def test_an_index_without_tables_yet_is_building(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    (tmp_path / "oapen_catalog.sqlite").write_bytes(b"")
    with pytest.raises(SourceError) as e:
        a.search("x", 1, languages=[])
    assert e.value.code == "catalog_building"
    a.wait_built(5)


def test_work_retry_hint_uses_the_building_constant(make, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("oneshelf.sources.oapen.adapter.BUILDING_RETRY_AFTER_S", 7, raising=False)
    a, _ = make()
    build(a)
    monkeypatch.setattr(a._idx(), "ensure", lambda: False)
    with pytest.raises(SourceError) as e:
        a.get_work("999999")
    assert e.value.code == "catalog_building" and e.value.retry_after == 7


def test_preempted_download_keeps_the_partial_file(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    dest = tmp_path / "b.pdf"

    def preempted(url: str, dest: Path, **kw: object) -> int:
        dest.write_bytes(b"%PDF")
        raise SourceError("preempted", "yield")

    http.download = preempted
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(f"{PDF}a.pdf", "pdf"), dest, max_bytes=100, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "preempted" and dest.read_bytes() == b"%PDF"


def test_an_interrupted_harvest_resumes_at_startup_without_a_search(make) -> None:  # type: ignore[no-untyped-def]
    # live 2026-12-22: after a container restart the harvest sat idle at record 22,300 until someone searched
    a, _ = make({("GET", FIRST): fx("list_p1.xml"), ("GET", NEXT): FakeResponse(status=404)})
    a.start_build()
    a.wait_built(5)
    a.close()
    b, http = make()
    assert b.resume_interrupted_build() is True
    assert b.wait_built(5)
    assert [c.url for c in http.calls] == [NEXT]
    assert b.has("900001")


def test_startup_resume_does_nothing_for_a_new_or_finished_index(make) -> None:  # type: ignore[no-untyped-def]
    fresh, http = make()
    assert fresh.resume_interrupted_build() is False  # never searched: no traffic at boot
    assert http.calls == []
    build(fresh)
    fresh.close()
    done, http2 = make()
    assert done.resume_interrupted_build() is False
    assert http2.calls == []


# ---- latest and covers ---------------------------------------------------------------------
def test_latest_is_newest_added_first_from_the_index(make) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    build(a)
    n = len(http.calls)
    res = a.latest(1)
    keys = [int(i.source_key) for i in res.items]
    assert keys == sorted(keys, reverse=True) and keys[0] == 900004 and res.next_page is None
    assert len(http.calls) == n  # no request


def test_latest_pages_with_the_latest_defaults(make, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 2)
    monkeypatch.setattr(defaults, "LATEST_MAX_PAGE", 2)
    a, _ = make()
    build(a)
    first, second = a.latest(1), a.latest(2)
    assert len(first.items) == 2 and first.next_page == 2
    assert len(second.items) == 2 and second.next_page is None
    assert a.latest(3).items == () and a.latest(0).items == ()


def test_listing_carries_the_thumbnail(make) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    w = a.get_work("101963")
    assert w.cover_url == "https://library.oapen.org/bitstream/20.500.12657/101963/3/9783763967605.pdf.jpg"


COVER = "https://library.oapen.org/bitstream/20.500.12657/101963/3/9783763967605.pdf.jpg"
JPEG = FakeResponse(b"\xff\xd8\xff\xd9", media_type="image/jpeg")
VIEW = Ticket(Priority.VIEW)


def covers(tmp_path: Path, clock: Clock, **kw: object) -> Made:
    a = OapenAdapter(data_dir=tmp_path, clock=clock, **kw)  # type: ignore[arg-type]
    http = FakeSourceHttp({**routes(), ("GET", COVER): JPEG}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def refused(a: OapenAdapter) -> str:
    with pytest.raises(SourceError) as e:
        a.fetch_cover(COVER, ticket=VIEW)
    return e.value.code


def test_fetch_cover_is_checked_and_capped_per_day(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "OAPEN_DAILY_COVER_FETCHES", 1)
    clock = Clock()
    a, http = covers(tmp_path, clock)
    for bad in ("https://library.oapen.org/x.jpg", "https://evil.example/a.jpg", COVER + "?x=1"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(bad, ticket=VIEW)
        assert e.value.code == "forbidden_host"
    assert a.fetch_cover(COVER, ticket=VIEW).media_type == "image/jpeg"
    assert refused(a) == "rate_limited" and len(http.calls) == 1
    clock.t += 86_400
    assert a.fetch_cover(COVER, ticket=VIEW).media_type == "image/jpeg"
    a.close()


def test_covers_are_fetched_at_background_priority_only(tmp_path: Path) -> None:
    a, http = covers(tmp_path, Clock())
    a.fetch_cover(COVER, ticket=Ticket(Priority.INTERACTIVE))
    assert [c.priority for c in http.calls] == [Priority.BACKGROUND]
    a.close()


def test_a_cover_costs_two_requests_and_the_count_survives_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "OAPEN_DAILY_REQUEST_LIMIT", 14)
    monkeypatch.setattr(defaults, "OAPEN_DAILY_READING_RESERVE", 10)  # 4 for harvest and covers
    clock = Clock()
    a, _ = covers(tmp_path, clock)
    a.fetch_cover(COVER, ticket=VIEW)
    a.close()
    b, _ = covers(tmp_path, clock)
    b.fetch_cover(COVER, ticket=VIEW)
    assert refused(b) == "rate_limited"
    b.close()
    clock.t += 86_400
    c, _ = covers(tmp_path, clock)
    c.fetch_cover(COVER, ticket=VIEW)
    c.close()


def test_harvest_and_covers_stop_before_the_reading_reserve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "OAPEN_DAILY_REQUEST_LIMIT", 12)
    monkeypatch.setattr(defaults, "OAPEN_DAILY_READING_RESERVE", 10)  # 2 for harvest and covers
    clock = Clock()
    a, http = covers(tmp_path, clock)
    a.fetch_cover(COVER, ticket=VIEW)
    build(a)
    assert [c.url for c in http.calls] == [COVER]  # nothing left for the harvest
    # reading is never refused by the counter
    url = f"{PDF}a.pdf"
    http.add("GET", url, FakeResponse(body=b"%PDF-1.7", media_type="application/pdf"))
    a.fetch_book(FileRef(url, "pdf"), tmp_path / "x.pdf", max_bytes=100, ticket=VIEW)
    assert http.calls[-1].url == url
    a.close()


def test_reading_requests_count_against_what_is_left_for_covers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "OAPEN_DAILY_REQUEST_LIMIT", 13)
    monkeypatch.setattr(defaults, "OAPEN_DAILY_READING_RESERVE", 10)  # 3 for harvest and covers
    a, http = covers(tmp_path, Clock())
    url = f"{PDF}a.pdf"
    http.add("GET", url, FakeResponse(body=b"%PDF-1.7", media_type="application/pdf"))
    a.fetch_book(FileRef(url, "pdf"), tmp_path / "x.pdf", max_bytes=100, ticket=VIEW)
    assert refused(a) == "rate_limited"
    a.close()


def test_a_cover_is_not_requested_while_the_host_is_marked_down(tmp_path: Path) -> None:
    a, http = covers(tmp_path, Clock())

    def broken(url: str, dest: Path, **kw: object) -> int:
        raise SourceError("unavailable", "no route")

    http.download = broken  # type: ignore[method-assign]
    http.last_transport_error = lambda: "connect"  # type: ignore[method-assign]
    with pytest.raises(SourceError):
        a.fetch_book(FileRef(f"{PDF}a.pdf", "pdf"), tmp_path / "x", max_bytes=100, ticket=VIEW)
    assert refused(a) == "unavailable" and http.calls == []
    a.close()


def test_only_latest_page_one_and_the_work_page_carry_covers(
    make,
    monkeypatch: pytest.MonkeyPatch,  # type: ignore[no-untyped-def]
) -> None:
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 2)
    a, _ = make()
    build(a)
    handle = "https://library.oapen.org/handle/20.500.12657/101963"
    assert [i.cover_url for i in a.search("تاريخ الأندلس", 1, languages=["ar"]).items] == [None]
    assert [i.cover_url for i in a.search(handle, 1, languages=[]).items] == [None]
    assert all(i.cover_url for i in a.latest(1).items)
    assert [i.cover_url for i in a.latest(2).items] == [None, None]
    assert a.get_work("101963").cover_url == COVER


def test_latest_out_of_range_does_not_start_a_harvest(make) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    for page in (0, defaults.LATEST_MAX_PAGE + 1):
        assert a.latest(page).items == ()
    a.wait_built(5)
    assert http.calls == []


def test_an_old_index_with_a_harvest_in_progress_starts_again(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, _ = make({("GET", FIRST): fx("list_p1.xml"), ("GET", NEXT): FakeResponse(status=404)})
    a.start_build()
    a.wait_built(5)
    a.close()
    with closing(sqlite3.connect(tmp_path / "oapen_catalog.sqlite")) as db, db:
        assert db.execute("SELECT 1 FROM meta WHERE key = 'token'").fetchone()
        db.execute("ALTER TABLE books DROP COLUMN thumb_url")
    b, http = make()
    assert b.resume_interrupted_build() is True
    assert b.wait_built(5)
    assert [c.url for c in http.calls] == [FIRST, NEXT]


def test_an_index_from_before_thumbnails_is_harvested_again(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, _ = make()
    build(a)
    a.close()
    with closing(sqlite3.connect(tmp_path / "oapen_catalog.sqlite")) as db, db:
        db.execute("ALTER TABLE books DROP COLUMN thumb_url")
        db.execute("DELETE FROM meta WHERE key = 'schema'")
    b, http = make()
    old = b._idx().get("101963")  # noqa: SLF001  (before anything starts the harvest)
    assert old is not None and old.thumb_url is None  # old rows still answer
    b.get_work("101963")
    assert b.wait_built(5)
    assert http.calls[0].url == FIRST  # a full harvest, not from=
    assert b.get_work("101963").cover_url is not None
