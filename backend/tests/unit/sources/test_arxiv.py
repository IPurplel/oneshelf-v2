"""arXiv adapter, offline: Atom API fixtures through FakeSourceHttp, and the real governed stack for pacing."""

from __future__ import annotations

import datetime
import threading
import time
from pathlib import Path

import httpx
import pytest

from oneshelf.settings import defaults
from oneshelf.sources.arxiv import ArxivAdapter
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from tests.fakes.source_http import FakeResponse, FakeSourceHttp
from tests.unit.sources._http_helpers import FakeClock, Rig, robots_ok

FX = Path(__file__).parent.parent.parent / "fixtures" / "sources" / "arxiv"
API = "https://export.arxiv.org/api/query"
ATOM = "application/atom+xml"
SEARCH_URL = f"{API}?search_query=all:diffusion&start=0&max_results=20"
WORK_URL = f"{API}?id_list=1109.2262"
ABS_URL = "https://arxiv.org/abs/1109.2262"
PDF_URL = "https://arxiv.org/pdf/1109.2262"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741


def atom(name: str) -> FakeResponse:
    return FakeResponse.from_file(FX / name, ATOM)


def make(
    routes: dict[tuple[str, str], FakeResponse] | None = None, *, reduced: bool = False
) -> tuple[ArxivAdapter, FakeSourceHttp]:
    probe = ArxivAdapter(reduced=reduced)
    http = FakeSourceHttp(routes or {}, classes=probe.host_classes)
    return ArxivAdapter(http, reduced=reduced), http


# ---- info ----------------------------------------------------------------------------------------
def test_info_full_mode() -> None:
    ad, _ = make()
    assert ad.info.id == "arxiv" and ad.info.kinds == ("paper",) and ad.info.book_format == "pdf"
    assert ad.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    assert ad.status() == ("ok", None)


def test_info_reduced_mode_has_no_search_and_no_latest() -> None:
    ad, _ = make(reduced=True)
    assert ad.info.capabilities == {"work", "catalog", "book_file"}
    with pytest.raises(SourceError) as e:
        ad.latest(1)
    assert e.value.code == "capability"


def test_reduced_follows_the_default_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "ARXIV_REDUCED", True)
    assert not {"search", "latest"} & ArxivAdapter().info.capabilities
    monkeypatch.setattr(defaults, "ARXIV_REDUCED", False)
    assert {"search", "latest"} <= ArxivAdapter().info.capabilities


def test_host_classes_obey_the_terms_of_use() -> None:
    ad, _ = make()
    by = {c.name: c for c in ad.host_classes}
    assert by["api"].hosts == ("export.arxiv.org",)
    assert by["api"].rate_per_s <= 1 / 3 and by["api"].concurrency == 1  # ToU: 1 req / 3 s, one connection
    assert by["site"].hosts == ("arxiv.org",) and by["site"].rate_per_s <= 1 / 15  # Crawl-delay 15


def test_no_settings() -> None:
    ad, _ = make()
    with pytest.raises(ValueError):
        ad.configure({"access": "read"})


# ---- latest --------------------------------------------------------------------------------------
TODAY = datetime.date(2026, 12, 23)


def latest_url(page: int = 1) -> str:
    start = (page - 1) * defaults.LATEST_ROW_LIMIT
    return (
        f"{API}?search_query=submittedDate:%5B202612160000+TO+202612232359%5D"
        f"&sortBy=submittedDate&sortOrder=descending&start={start}&max_results={defaults.LATEST_ROW_LIMIT}"
    )


def make_latest(page: int = 1) -> tuple[ArxivAdapter, FakeSourceHttp]:
    probe = ArxivAdapter()
    http = FakeSourceHttp({("GET", latest_url(page)): atom("latest.xml")}, classes=probe.host_classes)
    return ArxivAdapter(http, today=lambda: TODAY), http


def test_latest_is_newest_submissions_first() -> None:
    ad, http = make_latest()
    res = ad.latest(1)
    [call] = http.calls
    assert call.url == latest_url() and call.host_classes == ("api",)
    assert call.priority == Priority.INTERACTIVE and call.headers["Accept"] == ATOM
    assert [i.source_key for i in res.items] == ["2612.18001", "2612.17950"]
    first = res.items[0]
    assert first.title == "A Newest Paper on Sparse Attention" and first.creator == "Amal Haddad, Ben Ortiz"
    assert first.content_type == "paper" and first.source_url == "https://arxiv.org/abs/2612.18001"
    assert res.next_page == 2  # 5321 results


def test_latest_window_is_the_last_days_in_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "ARXIV_LATEST_DAYS", 7)
    ad, http = make_latest()
    ad.latest(1)
    assert "submittedDate:%5B202612160000+TO+202612232359%5D" in http.calls[0].url


def test_latest_forwards_the_ticket_and_pages() -> None:
    ad, http = make_latest(3)
    ad.latest(3, ticket=Ticket(Priority.BACKGROUND))
    assert http.calls[0].priority == Priority.BACKGROUND
    assert f"start={2 * defaults.LATEST_ROW_LIMIT}&" in http.calls[0].url


def test_latest_page_bounds() -> None:
    last = defaults.LATEST_MAX_PAGE
    ad, http = make_latest(last)
    assert ad.latest(last).next_page is None
    assert ad.latest(0).items == () and ad.latest(last + 1).items == ()
    assert len(http.calls) == 1


def test_latest_papers_are_cached_for_work() -> None:
    ad, http = make_latest()
    ad.latest(1)
    assert ad.get_work("2612.17950").title == "Second Newest Paper"
    assert len(http.calls) == 1


# ---- search --------------------------------------------------------------------------------------
def test_search_url_is_exact_https_and_charged_to_api() -> None:
    ad, http = make({("GET", SEARCH_URL): atom("search.xml")})
    ad.search("diffusion", 1, languages=["en"])
    [call] = http.calls
    assert call.url == SEARCH_URL and call.host_classes == ("api",)
    assert call.priority == Priority.INTERACTIVE and call.headers["Accept"] == ATOM


def test_search_page_two_starts_at_twenty() -> None:
    url = f"{API}?search_query=all:diffusion&start=20&max_results=20"
    ad, http = make({("GET", url): atom("search.xml")})
    ad.search("diffusion", 2, languages=["en"])
    assert http.calls[0].url == url


def test_multi_word_query_is_anded_and_escaped() -> None:
    url = f"{API}?search_query=all:quantum+AND+all:r%26d&start=0&max_results=20"
    ad, http = make({("GET", url): atom("search.xml")})
    ad.search("quantum  r&d", 1, languages=["en"])
    assert http.calls[0].url == url


def test_search_maps_entries() -> None:
    ad, _ = make({("GET", SEARCH_URL): atom("search.xml")})
    res = ad.search("diffusion", 1, languages=["en"])
    first = res.items[0]
    assert first.source_key == "1109.2262"  # no version suffix
    assert first.title == "Diffusion in LanCoIn3n+2 phases studied by perturbed angular correlation"
    assert first.creator == "Randal Newhouse, Gary S. Collins"
    assert first.content_type == "paper" and first.source_url == ABS_URL
    assert first.original_language == "en" and first.cover_url is None
    assert first.description and first.description.startswith("Jump frequencies")
    assert len(res.items) == 2
    assert res.next_page == 2  # 106836 results, start 0


def test_next_page_stops_at_total_and_at_max_page() -> None:
    ad, _ = make(
        {
            ("GET", f"{API}?search_query=all:old&start=0&max_results=20"): atom("search-old-id.xml"),
            (
                "GET",
                f"{API}?search_query=all:x&start={(defaults.ARXIV_MAX_PAGE - 1) * 20}&max_results=20",
            ): atom("search.xml"),
        }
    )
    assert ad.search("old", 1, languages=["en"]).next_page is None  # total 1
    assert ad.search("x", defaults.ARXIV_MAX_PAGE, languages=["en"]).next_page is None  # page cap


def test_search_beyond_max_page_makes_no_request() -> None:
    ad, http = make()
    res = ad.search("x", defaults.ARXIV_MAX_PAGE + 1, languages=["en"])
    assert res.items == () and res.next_page is None and http.calls == []


def test_titles_collapse_whitespace_and_old_ids_and_creators() -> None:
    ad, _ = make({("GET", f"{API}?search_query=all:old&start=0&max_results=20"): atom("search-old-id.xml")})
    [item] = ad.search("old", 1, languages=["en"]).items
    assert item.source_key == "hep-th/9901001"
    assert item.title == "A Title With Newlines"
    assert item.creator == "A One, B Two, C Three"  # first three only


def test_empty_query_is_empty_without_a_request() -> None:
    ad, http = make()
    assert ad.search("   ", 1, languages=["en"]).items == ()
    assert http.calls == []


def test_error_feed_entry_is_not_a_result() -> None:
    ad, _ = make({("GET", SEARCH_URL): atom("error.xml")})
    assert ad.search("diffusion", 1, languages=["en"]).items == ()


def test_malformed_and_hostile_xml_is_parse_error() -> None:
    ad, _ = make(
        {
            ("GET", SEARCH_URL): FakeResponse(b"<feed><entry>", media_type=ATOM),
            ("GET", f"{API}?search_query=all:evil&start=0&max_results=20"): atom("xxe.xml"),
        }
    )
    for q in ("diffusion", "evil"):
        with pytest.raises(SourceError) as e:
            ad.search(q, 1, languages=["en"])
        assert e.value.code == "parse_error"


def test_oversize_body_is_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "HTTP_MAX_JSON_BYTES", 100)
    ad, _ = make({("GET", SEARCH_URL): atom("search.xml")})
    with pytest.raises(SourceError) as e:
        ad.search("diffusion", 1, languages=["en"])
    assert e.value.code == "too_large"


@pytest.mark.parametrize(
    "q",
    [
        "1109.2262",
        "1109.2262v3",
        "arXiv:1109.2262",
        "https://arxiv.org/abs/1109.2262v2",
        "http://arxiv.org/pdf/1109.2262v1.pdf",
    ],
)
def test_id_or_link_as_query_resolves_directly(q: str) -> None:
    ad, http = make({("GET", WORK_URL): atom("work.xml")})
    res = ad.search(q, 1, languages=["en"])
    assert [i.source_key for i in res.items] == ["1109.2262"] and res.next_page is None
    assert [c.url for c in http.calls] == [WORK_URL]


def test_id_query_page_two_is_empty() -> None:
    ad, http = make()
    assert ad.search("1109.2262", 2, languages=["en"]).items == ()
    assert http.calls == []


# ---- resolve_url ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://arxiv.org/abs/1109.2262", "1109.2262"),
        ("https://arxiv.org/abs/1109.2262v3", "1109.2262"),
        ("https://www.arxiv.org/abs/2101.00001v12", "2101.00001"),
        ("http://arxiv.org/pdf/1109.2262v1", "1109.2262"),
        ("https://arxiv.org/pdf/1109.2262v1.pdf", "1109.2262"),
        ("https://arxiv.org/pdf/1109.2262.pdf", "1109.2262"),
        ("https://arxiv.org/abs/hep-th/9901001", "hep-th/9901001"),
        ("https://arxiv.org/abs/hep-th/9901001v2", "hep-th/9901001"),
        ("https://arxiv.org/pdf/math.GT/0309136v1.pdf", "math.GT/0309136"),
        ("https://export.arxiv.org/abs/1109.2262", "1109.2262"),
        ("https://arxiv.org/abs/1109.2262?context=cs", "1109.2262"),
    ],
)
def test_resolve_url(url: str, key: str) -> None:
    ad, _ = make()
    assert ad.resolve_url(url) == key


@pytest.mark.parametrize(
    "url",
    [
        "https://arxiv.org/",
        "https://arxiv.org/list/cs.CL/recent",
        "https://arxiv.org/abs/",
        "https://arxiv.org/abs/12345",
        "https://evil.example/abs/1109.2262",
        "https://arxiv.org.evil.example/abs/1109.2262",
        "https://example.com/?u=https://arxiv.org/abs/1109.2262",
        "not a url",
    ],
)
def test_resolve_url_rejects(url: str) -> None:
    ad, _ = make()
    assert ad.resolve_url(url) is None


# ---- work / catalogue ----------------------------------------------------------------------------
def test_get_work_full_mode_uses_id_list() -> None:
    ad, http = make({("GET", WORK_URL): atom("work.xml")})
    w = ad.get_work("1109.2262")
    assert [(c.url, c.host_classes) for c in http.calls] == [(WORK_URL, ("api",))]
    assert w.source_key == "1109.2262" and w.reading_direction == "ltr" and w.content_type == "paper"
    assert w.creator == "Randal Newhouse, Gary S. Collins"


def test_get_work_normalises_the_key() -> None:
    ad, http = make({("GET", WORK_URL): atom("work.xml")})
    assert ad.get_work("1109.2262v1").source_key == "1109.2262"
    assert http.calls[0].url == WORK_URL


def test_get_work_unknown_is_not_found() -> None:
    ad, _ = make({("GET", f"{API}?id_list=1109.9999"): atom("error.xml")})
    with pytest.raises(SourceError) as e:
        ad.get_work("1109.9999")
    assert e.value.code == "not_found"


def test_get_work_bad_key_is_not_found_without_request() -> None:
    ad, http = make()
    for bad in ("", "../etc/passwd", "1109.2262&max_results=500", "hello"):
        with pytest.raises(SourceError) as e:
            ad.get_work(bad)
        assert e.value.code == "not_found"
    assert http.calls == []


def test_list_units_is_one_shot_with_published_date() -> None:
    ad, _ = make({("GET", WORK_URL): atom("work.xml")})
    res = ad.list_units("1109.2262", "en")
    [u] = res.units
    assert res.complete is True
    assert (u.source_key, u.unit_type, u.availability) == ("1109.2262", "one_shot", "available")
    assert u.published_at == "2011-09-10T21:29:55Z"
    assert u.title and u.title.startswith("Diffusion")


def test_work_then_units_is_one_api_request() -> None:
    ad, http = make({("GET", WORK_URL): atom("work.xml")})
    ad.get_work("1109.2262")
    ad.list_units("1109.2262", "en")
    assert len(http.calls) == 1  # arXiv asks clients to cache; metadata changes once a day


def test_reduced_work_from_abs_page_meta_tags() -> None:
    ad, http = make(
        {("GET", ABS_URL): FakeResponse(path=FX / "abs.html", media_type="text/html")}, reduced=True
    )
    w = ad.get_work("1109.2262v1")
    [call] = http.calls
    assert call.url == ABS_URL and call.host_classes == ("site",)
    assert w.title == "Diffusion in LanCoIn3n+2 phases studied by perturbed angular correlation"
    assert w.creator == "Randal Newhouse, Gary S. Collins"  # "Last, First" flipped
    assert w.description and w.description.startswith("Jump frequencies of 111In/Cd")
    assert "\n" not in w.description
    assert w.source_url == ABS_URL and w.reading_direction == "ltr"
    [u] = ad.list_units("1109.2262", "en").units
    assert u.published_at == "2011-09-10"
    assert len(http.calls) == 1


def test_reduced_page_without_meta_is_not_found() -> None:
    ad, _ = make(
        {("GET", ABS_URL): FakeResponse(b"<html><body>nope</body></html>", media_type="text/html")},
        reduced=True,
    )
    with pytest.raises(SourceError) as e:
        ad.get_work("1109.2262")
    assert e.value.code == "not_found"


def test_reduced_search_is_unavailable_and_makes_no_request() -> None:
    ad, http = make(reduced=True)
    with pytest.raises(SourceError) as e:
        ad.search("diffusion", 1, languages=["en"])
    assert e.value.code == "capability" and http.calls == []


# ---- book file -----------------------------------------------------------------------------------
@pytest.mark.parametrize("key", ["1109.2262", "1109.2262v1", "1109.2262v7"])
def test_book_file_is_https_without_version_and_without_a_request(key: str) -> None:
    ad, http = make()
    assert ad.book_file(key) == FileRef(PDF_URL, "pdf")
    assert http.calls == []


def test_book_file_old_style_id() -> None:
    ad, _ = make()
    assert ad.book_file("hep-th/9901001v3").url == "https://arxiv.org/pdf/hep-th/9901001"


def test_book_file_bad_key() -> None:
    ad, _ = make()
    with pytest.raises(SourceError) as e:
        ad.book_file("x/../y")
    assert e.value.code == "not_found"


def test_feed_pdf_link_and_version_suffix_normalise_to_the_same_ref() -> None:
    ad, _ = make()
    key = ad.resolve_url("http://arxiv.org/pdf/1109.2262v1")
    assert key is not None and ad.book_file(key) == ad.book_file("1109.2262v1")


def test_fetch_book_downloads_on_site_class(tmp_path: Path) -> None:
    body = (FX / "paper.pdf").read_bytes()
    ad, http = make({("GET", PDF_URL): FakeResponse(body, media_type="application/pdf")})
    dest = tmp_path / "p.pdf"
    n = ad.fetch_book(ad.book_file("1109.2262"), dest, max_bytes=defaults.PDF_MAX_BYTES, ticket=I)
    assert n == len(body) and dest.read_bytes() == body
    assert http.calls[0].host_classes == ("site",)


def test_fetch_book_rewrites_http_and_refuses_foreign_hosts(tmp_path: Path) -> None:
    body = (FX / "paper.pdf").read_bytes()
    ad, http = make({("GET", PDF_URL): FakeResponse(body, media_type="application/pdf")})
    ad.fetch_book(
        FileRef("http://arxiv.org/pdf/1109.2262v1", "pdf"), tmp_path / "a.pdf", max_bytes=10**9, ticket=I
    )
    assert http.calls[0].url == PDF_URL
    for url in (
        "https://evil.example/pdf/1109.2262",
        "https://arxiv.org.evil.example/pdf/1109.2262",
        "https://arxiv.org/e-print/1109.2262",
        "https://arxiv.org/pdf/../api/x",
    ):
        with pytest.raises(SourceError) as e:
            ad.fetch_book(FileRef(url, "pdf"), tmp_path / "b.pdf", max_bytes=10**9, ticket=I)
        assert e.value.code == "forbidden_host", url
    assert len(http.calls) == 1


def test_non_pdf_body_is_refused_and_removed(tmp_path: Path) -> None:
    html = b"<!doctype html><html><body>Rate exceeded</body></html>"
    ad, _ = make({("GET", PDF_URL): FakeResponse(html, media_type="text/html")})
    dest = tmp_path / "p.pdf"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file("1109.2262"), dest, max_bytes=10**9, ticket=I)
    assert e.value.code == "unavailable" and "not a PDF" in e.value.detail
    assert not dest.exists()


def test_fetch_book_too_large(tmp_path: Path) -> None:
    ad, _ = make(
        {("GET", PDF_URL): FakeResponse((FX / "paper.pdf").read_bytes(), media_type="application/pdf")}
    )
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file("1109.2262"), tmp_path / "p.pdf", max_bytes=100, ticket=I)
    assert e.value.code == "too_large"


def test_no_pages_no_cover() -> None:
    ad, _ = make()
    with pytest.raises(SourceError) as e:
        ad.page_descriptor("1109.2262", ticket=I)
    assert e.value.code == "capability"
    with pytest.raises(SourceError):
        ad.fetch_cover("https://arxiv.org/x.jpg", ticket=I)


# ---- pacing on the real governed stack -----------------------------------------------------------
def rig(
    tmp_path: Path, log: list[tuple[float, str]], *, arxiv_robots: str = "robots-arxiv.txt"
) -> tuple[ArxivAdapter, Rig]:
    ad = ArxivAdapter()

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            if req.url.host == "arxiv.org":
                return httpx.Response(
                    200, text=(FX / arxiv_robots).read_text(), headers={"content-type": "text/plain"}
                )
            return robots_ok()
        log.append((r.clock(), str(req.url)))
        if req.url.host == "export.arxiv.org":
            return httpx.Response(
                200, content=(FX / "search.xml").read_bytes(), headers={"content-type": ATOM}
            )
        return httpx.Response(
            200, content=(FX / "paper.pdf").read_bytes(), headers={"content-type": "application/pdf"}
        )

    r = Rig(tmp_path, handler, hosts=defaults.ARXIV_HOSTS, classes=ad.host_classes)
    ad.bind_http(r.http)
    return ad, r


def test_api_calls_are_never_concurrent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Root cause of an earlier flake: while thread B waits for the slot thread A still holds (real time), the
    # governor polls with the *fake* sleep (0.25 s per poll), so B's fake-clock wait ages 15 s in microseconds
    # and raises rate_limited. Make each fake sleep also yield a few real milliseconds so A can finish.
    original = FakeClock.sleep

    def yielding_sleep(self: FakeClock, s: float) -> None:
        original(self, s)
        time.sleep(0.005)

    monkeypatch.setattr(FakeClock, "sleep", yielding_sleep)
    log: list[tuple[float, str]] = []
    ad, _ = rig(tmp_path, log)
    errs: list[BaseException] = []

    def go(q: str) -> None:
        try:
            ad.search(q, 1, languages=["en"])
        except BaseException as e:  # noqa: BLE001
            errs.append(e)

    threads = [threading.Thread(target=go, args=(q,)) for q in ("diffusion", "graphene")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert not errs
    times = sorted(t for t, _ in log)
    assert len(times) == 2 and times[1] - times[0] >= 3.0 - 1e-6


V = Ticket(Priority.VIEW)


def test_two_pdf_downloads_are_15_seconds_apart(tmp_path: Path) -> None:
    log: list[tuple[float, str]] = []
    ad, _ = rig(tmp_path, log)
    for key in ("1109.2262", "2101.00001"):
        ad.fetch_book(ad.book_file(key), tmp_path / f"{key[:4]}.pdf", max_bytes=10**9, ticket=V)
    assert log[1][0] - log[0][0] >= 15.0 - 1e-6


def test_a_longer_robots_crawl_delay_is_honoured_not_skipped(tmp_path: Path) -> None:
    log: list[tuple[float, str]] = []
    ad, _ = rig(tmp_path, log, arxiv_robots="robots-arxiv-30.txt")
    # the robots.txt fetch is itself charged to the site class, so the PDF waits one Crawl-delay (30 s) behind
    # it; the governor refuses to wait past the VIEW limit (20 s) and answers rate_limited instead of skipping
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file("1109.2262"), tmp_path / "a.pdf", max_bytes=10**9, ticket=V)
    assert e.value.code == "rate_limited" and (e.value.retry_after or 0) >= 1.0
    assert log == []


def test_owner_exception_lets_the_api_through_a_robots_disallow(tmp_path: Path) -> None:
    # owner 2026-12-23: export.arxiv.org/robots.txt disallows everything; /api/query is the owner's exception
    ad = ArxivAdapter()
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\nDisallow: /\n", headers={"content-type": "text/html"}
            )
        seen.append(req.url.path)
        body = (FX / "search.xml").read_bytes()
        return httpx.Response(200, content=body, headers={"content-type": "application/atom+xml"})

    r = Rig(tmp_path, handler, hosts=defaults.ARXIV_HOSTS, classes=ad.host_classes)
    ad.bind_http(r.http)
    assert ad.search("diffusion", 1, languages=["en"]).items
    assert seen == ["/api/query"]


# ---- first-use wait (P2-4 review): the robots fetch is paid in the background, not on the reader's request ---
def test_warmed_robots_fetch_does_not_delay_the_first_pdf(tmp_path: Path) -> None:
    log: list[tuple[float, str]] = []
    ad, r = rig(tmp_path, log)
    ad.get_work("1109.2262")  # opening the paper's page warms the arxiv.org robots.txt in the background
    for t in list(r.http.warming):
        t.join(5)
    r.clock.t += 15.0  # the reader spends a Crawl-delay on the paper page before pressing "read"
    before = r.clock()
    ad.fetch_book(ad.book_file("1109.2262"), tmp_path / "a.pdf", max_bytes=10**9, ticket=V)
    assert log[-1][0] - before < 1.0  # no sleep behind the (already cached) robots fetch
    assert sum(r.clock.sleeps) < 3.5  # only the api-class wait of the work lookup itself


def test_warm_still_obeys_the_crawl_delay(tmp_path: Path) -> None:
    log: list[tuple[float, str]] = []
    ad, r = rig(tmp_path, log)
    start = r.clock()
    ad.get_work("1109.2262")
    for t in list(r.http.warming):
        t.join(5)
    # the PDF must still come a full Crawl-delay after the robots fetch (the budget is never raised)
    ad.fetch_book(ad.book_file("1109.2262"), tmp_path / "a.pdf", max_bytes=10**9, ticket=V)
    assert log[-1][0] - start >= 15.0 - 1e-6


def test_warm_asks_the_http_layer_once_per_half_ttl() -> None:
    ad = ArxivAdapter()
    http = FakeSourceHttp(classes=ad.host_classes)
    ad.bind_http(http)
    ad._warm_pdf_robots()
    ad._warm_pdf_robots()
    assert http.warmed == ["https://arxiv.org/pdf/"]
