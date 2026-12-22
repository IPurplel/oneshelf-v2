from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.fadedpage import FadedPageAdapter
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "fadedpage"
ORIGIN = "https://www.fadedpage.com"
LIST_1 = f"{ORIGIN}/allbooks.php"
LIST_2 = f"{ORIGIN}/allbooks.php?range=4&n=8"
FLAT = f"{ORIGIN}/showbook.php?pid=20140519"
FEU = f"{ORIGIN}/showbook.php?pid=20220141"
EPUB = f"{ORIGIN}/link.php?file=20140519.epub"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741


RECENT = f"{ORIGIN}/recentbooks.php"


def html(name: str) -> FakeResponse:
    return FakeResponse((FX / name).read_bytes(), media_type="text/html")


def routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", RECENT): html("recentbooks.html"),
        ("GET", LIST_1): html("allbooks_1.html"),
        ("GET", LIST_2): html("allbooks_2.html"),
        ("GET", FLAT): html("showbook_20140519.html"),
        ("GET", FEU): html("showbook_20220141.html"),
        ("GET", EPUB): FakeResponse((FX / "book.epub").read_bytes(), media_type="application/epub+zip"),
    }


def make(
    data_dir: Path | None, extra: dict[tuple[str, str], FakeResponse] | None = None, **kw: object
) -> tuple[FadedPageAdapter, FakeSourceHttp]:
    probe = FadedPageAdapter()
    http = FakeSourceHttp({**routes(), **(extra or {})}, classes=probe.host_classes)
    return FadedPageAdapter(data_dir=data_dir, http=http, **kw), http  # type: ignore[arg-type]


def built(data_dir: Path | None) -> tuple[FadedPageAdapter, FakeSourceHttp]:
    ad, http = make(data_dir)
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def test_info_and_host_classes() -> None:
    a = FadedPageAdapter()
    assert a.info.id == "fadedpage" and a.info.book_format == "epub"
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    assert "public domain in Canada" in a.info.attribution
    check_caps("fadedpage", a.host_classes)


def test_search_before_build_raises_catalog_building_and_builds(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("flatland", 1, languages=["en"])
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)
    assert not ad.catalog_building


def test_build_walks_the_list_pages_at_background_priority(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    assert [(c.url, c.priority) for c in http.calls] == [
        (LIST_1, Priority.BACKGROUND),
        (LIST_2, Priority.BACKGROUND),
    ]
    assert ad.index_count() == 8
    assert (tmp_path / "fadedpage_catalog.sqlite").exists()


def test_a_failed_page_keeps_no_half_built_index(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    http.fail(LIST_2, "timeout")
    ad.start_build()
    ad.wait_built(10)
    assert not (tmp_path / "fadedpage_catalog.sqlite").exists()
    with pytest.raises(SourceError) as e:
        ad.search("flatland", 1, languages=["en"])
    assert e.value.code == "unavailable" and e.value.retry_after


def test_a_list_page_without_the_expected_markup_fails_the_build(tmp_path: Path) -> None:
    ad, _ = make(tmp_path, {("GET", LIST_1): FakeResponse(b"<html>blocked</html>", media_type="text/html")})
    ad.start_build()
    ad.wait_built(10)
    assert not (tmp_path / "fadedpage_catalog.sqlite").exists()


def test_search_by_title_and_author_locally(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    before = len(http.calls)
    keys = lambda q: [i.source_key for i in ad.search(q, 1, languages=["en"]).items]  # noqa: E731
    assert keys("flatland") == ["20140519"]
    assert set(keys("edwin abbott")) == {
        "20140519",
        "20170817",
    }
    assert keys("a beckett comic") == ["20130913"]  # accents folded
    assert keys("zzzz") == [] and keys("   ") == [] and keys("100% _") == []
    assert len(http.calls) == before  # no request for a search (csearc2.php is disallowed)
    item = ad.search("flatland", 1, languages=["en"]).items[0]
    assert item.title == "Flatland--A Romance of Many Dimensions"
    assert item.creator == "Edwin Abbott Abbott"
    assert item.source_url == FLAT
    assert item.languages == ()  # the list carries no language
    assert ad.search("flatland", 1, languages=["ar"]).items == ()


def test_search_pages(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    ad.page_size = 1
    first = ad.search("abbott", 1, languages=[])
    assert len(first.items) == 1 and first.next_page == 2  # 3 matches (one is "Gilbert Abbott")
    last = ad.search("abbott", 3, languages=[])
    assert len(last.items) == 1 and last.next_page is None


def test_resolve_url() -> None:
    a = FadedPageAdapter()
    assert a.resolve_url(FLAT) == "20140519"
    for bad in (
        "http://www.fadedpage.com/showbook.php?pid=20140519",
        "https://evil.example/showbook.php?pid=20140519",
        f"{ORIGIN}/showbook.php?pid=../x",
        f"{ORIGIN}/csearc2.php?pid=20140519",
        f"{ORIGIN}:8443/showbook.php?pid=20140519",
    ):
        assert a.resolve_url(bad) is None


def test_get_work_from_the_book_page(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    w = ad.get_work("20140519")
    assert w.title == "Flatland--A Romance of Many Dimensions"
    assert w.creator == "Edwin Abbott Abbott"
    assert w.languages == ("en",) and w.original_language == "en"
    assert w.description and w.description.startswith("This masterpiece")
    assert "Suggest" not in w.description
    assert w.cover_url == f"{ORIGIN}/books/20140519/cover.jpg"
    fr = ad.get_work("20220141")
    assert fr.languages == ("fr",) and fr.description is None and fr.creator == "Berthe Abraham"


def test_bad_key_and_unknown_book(tmp_path: Path) -> None:
    ad, http = make(
        tmp_path, {("GET", f"{ORIGIN}/showbook.php?pid=20000000"): FakeResponse(b"<html></html>")}
    )
    for key, sent in (("../etc", 0), ("20000000", 1)):
        with pytest.raises(SourceError) as e:
            ad.get_work(key)
        assert e.value.code == "not_found"
        assert len(http.calls) == sent


def test_units_and_book_file(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    (unit,) = ad.list_units("20140519", "en").units
    assert unit.availability == "available" and unit.unit_type == "one_shot"
    ref = ad.book_file("20140519")
    assert ref == FileRef(url=EPUB, format="epub")


def test_no_epub_link_is_external(tmp_path: Path) -> None:
    page = (FX / "showbook_20140519.html").read_text().replace("20140519.epub", "20140519.zzz")
    ad, _ = make(tmp_path, {("GET", FLAT): FakeResponse(page.encode(), media_type="text/html")})
    (unit,) = ad.list_units("20140519", "en").units
    assert unit.availability == "external" and unit.external_url == FLAT
    with pytest.raises(SourceError) as e:
        ad.book_file("20140519")
    assert e.value.code == "capability"


def test_fetch_book_downloads_the_epub(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    dest = tmp_path / "b.epub"
    size = ad.fetch_book(FileRef(EPUB, "epub"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I)
    assert size == len((FX / "book.epub").read_bytes()) and dest.read_bytes()[:2] == b"PK"


def test_fetch_book_rejects_other_urls_and_non_epub_bodies(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    dest = tmp_path / "b.epub"
    for url in (
        "https://evil.example/link.php?file=20140519.epub",
        f"{ORIGIN}/link.php?file=20140519.mobi",
        f"{ORIGIN}/link.php?file=20140519.epub&x=1",
        f"{ORIGIN}/uploads/x.epub",
        f"{ORIGIN}/csearc2.php?file=20140519.epub",
    ):
        with pytest.raises(SourceError) as e:
            ad.fetch_book(FileRef(url, "epub"), dest, max_bytes=10**6, ticket=I)
        assert e.value.code == "forbidden_host"
    assert http.calls == []
    http.add("GET", EPUB, FakeResponse(b"<html>error</html>"))
    with pytest.raises(SourceError) as e:
        ad.fetch_book(FileRef(EPUB, "epub"), dest, max_bytes=10**6, ticket=I)
    assert e.value.code == "unavailable" and not dest.exists()


def test_fetch_cover_only_from_the_books_folder(tmp_path: Path) -> None:
    url = f"{ORIGIN}/books/20140519/cover.jpg"
    ad, _ = make(tmp_path, {("GET", url): FakeResponse(b"\xff\xd8x", media_type="image/jpeg")})
    assert ad.fetch_cover(url, ticket=I).media_type == "image/jpeg"
    with pytest.raises(SourceError) as e:
        ad.fetch_cover(f"{ORIGIN}/uploads/a.jpg", ticket=I)
    assert e.value.code == "forbidden_host"


def test_a_missing_cover_is_not_asked_for_again_for_a_day(tmp_path: Path) -> None:
    url = f"{ORIGIN}/books/20140519/cover.jpg"
    now = [1000.0]
    ad, http = make(tmp_path, {("GET", url): FakeResponse(status=404)}, monotonic=lambda: now[0])
    for _ in range(3):
        with pytest.raises(SourceError) as e:
            ad.fetch_cover(url, ticket=I)
        assert e.value.code == "not_found"
    assert len(http.calls) == 1
    now[0] += defaults.FADEDPAGE_COVER_MISSING_TTL_S + 1
    with pytest.raises(SourceError):
        ad.fetch_cover(url, ticket=I)
    assert len(http.calls) == 2


def test_unsupported_methods(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    for call in (lambda: ad.page_descriptor("20140519", ticket=I),):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"


def list_page(first: int, last: int, total: int, pids: list[int]) -> FakeResponse:
    rows = "".join(f'<tr><td><a href="showbook.php?pid={p}">T{p}</a></td></tr>' for p in pids)
    text = f"<html><p>rows {first} through {last} of {total} total books</p><table>{rows}</table></html>"
    return FakeResponse(text.encode(), media_type="text/html")


def test_walk_step_is_the_sites_page_size_not_the_parsed_row_count(tmp_path: Path) -> None:
    first = list(range(20000000, 20000019))  # 19 of 20 rows parse
    second = list(range(20000100, 20000120))
    ad, http = make(
        tmp_path,
        {
            ("GET", LIST_1): list_page(1, 20, 40, first),
            ("GET", f"{ORIGIN}/allbooks.php?range=20&n=40"): list_page(21, 40, 40, second),
        },
    )
    ad.start_build()
    assert ad.wait_built(10)
    assert len(http.calls) == 2 and ad.index_count() == 39


def test_a_walk_that_collects_too_few_books_fails(tmp_path: Path) -> None:
    ad, _ = make(
        tmp_path,
        {
            ("GET", LIST_1): list_page(1, 4, 8, [20000001, 20000002, 20000003, 20000004]),
            ("GET", LIST_2): list_page(5, 8, 8, [20000001, 20000002]),  # repeats only
        },
    )
    ad.start_build()
    assert not ad.wait_built(10)


def test_a_list_claiming_a_tiny_page_size_is_refused_after_one_request(tmp_path: Path) -> None:
    ad, http = make(tmp_path, {("GET", LIST_1): list_page(1, 1, 9000, [20000001])})
    ad.start_build()
    assert not ad.wait_built(10)
    assert len(http.calls) == 1


def test_preempted_download_keeps_the_partial_file(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    dest = tmp_path / "b.epub"

    def preempted(url: str, dest: Path, **kw: object) -> int:
        dest.write_bytes(b"PK")
        raise SourceError("preempted", "yield")

    http.download = preempted  # type: ignore[method-assign]
    with pytest.raises(SourceError) as e:
        ad.fetch_book(FileRef(EPUB, "epub"), dest, max_bytes=10**6, ticket=I)
    assert e.value.code == "preempted" and dest.read_bytes() == b"PK"


def test_close_removes_the_temporary_directory() -> None:
    ad, _ = built(None)
    directory = ad._idx().path.parent
    ad.close()
    assert not directory.exists()


def test_latest_is_the_recent_books_fragment(tmp_path: Path) -> None:
    a, http = make(tmp_path)
    res = a.latest(1)
    assert [i.source_key for i in res.items] == [f"202612{n:02d}" for n in (10, 9, 8, 7, 6)] + ["20261137"]
    assert res.items[-1].creator == "Albert Anderton"  # the pseudonym after the author link is not read
    first = res.items[0]
    assert first.title == "Spawn of the Comet" and first.creator == "Otis Adelbert Kline"
    assert first.cover_url == f"{ORIGIN}/books/20261210/cover-small.jpg"
    assert first.source_url == f"{ORIGIN}/showbook.php?pid=20261210"
    assert res.next_page is None and [c.url for c in http.calls] == [RECENT]


def test_latest_pages_with_the_latest_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 4)
    a, _ = make(tmp_path)
    assert a.latest(1).next_page == 2 and len(a.latest(2).items) == 2 and a.latest(2).next_page is None


def test_latest_without_books_is_a_parse_error(tmp_path: Path) -> None:
    a, _ = make(tmp_path, {("GET", RECENT): html("allbooks_1.html")})
    with pytest.raises(SourceError) as e:
        a.latest(1)
    assert e.value.code == "parse_error"


def test_search_results_carry_the_cover(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    n = len(http.calls)
    item = ad.search("flatland", 1, languages=("en",)).items[0]
    assert item.cover_url == f"{ORIGIN}/books/20140519/cover.jpg" and len(http.calls) == n
