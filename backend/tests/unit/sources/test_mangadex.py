from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.mangadex import MangaDexAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).parent.parent.parent / "fixtures" / "sources" / "mangadex"
API = "https://api.mangadex.org"
A = "0b531d71-f321-462d-b7ca-d056564bf8b3"
CH = "ch-0001"
ALL4 = "contentRating[]=safe&contentRating[]=suggestive&contentRating[]=erotica&contentRating[]=pornographic"


def fx(name: str, status: int = 200) -> FakeResponse:
    return FakeResponse.from_file(FX / name, status=status)


def search_url(
    q: str = "dungeon", page: int = 1, ratings: str = "safe&contentRating[]=suggestive", langs: str = "en"
) -> str:
    lang_part = "".join(f"&availableTranslatedLanguage[]={x}" for x in langs.split(",") if x)
    return (
        f"{API}/manga?title={q}&limit=20&offset={(page - 1) * 20}&includes[]=cover_art&includes[]=author"
        f"&contentRating[]={ratings}{lang_part}&order[relevance]=desc"
    )


class Clock:
    t = 100.0

    def __call__(self) -> float:
        return self.t


def make(
    routes: dict[tuple[str, str], FakeResponse] | None = None, **kw: Any
) -> tuple[MangaDexAdapter, FakeSourceHttp, Clock]:
    clock = Clock()
    probe = MangaDexAdapter(http=FakeSourceHttp(), clock=clock, **kw)
    http = FakeSourceHttp(routes or {}, classes=probe.host_classes)
    ad = MangaDexAdapter(http=http, clock=clock, **kw)
    return ad, http, clock


# ---- static -------------------------------------------------------------------------------------
def test_info_and_host_classes() -> None:
    ad, _, _ = make()
    assert ad.info.id == "mangadex" and ad.info.rating_scheme == "mangadex"
    # owner 2026-12-23: MangaDex is not shown on Home or Discover, so it offers no "latest" list
    assert ad.info.capabilities == {"search", "work", "catalog", "pages"}
    assert ad.info.default_settings == {"data_saver": False}
    got = {c.name: c for c in ad.host_classes}
    for name, spec in defaults.MANGADEX_CLASSES.items():
        c = got[name]
        assert (c.rate_per_s, c.burst, c.concurrency) == (
            spec["rate_per_s"],
            spec["burst"],
            spec["concurrency"],
        )
    assert got["athome"].path_prefix == "/at-home/server/" and got["nodes"].per_host
    assert got["report"].min_priority == Priority.BACKGROUND


def test_configure_rejects_content_ratings_and_unknown_keys() -> None:
    ad, _, _ = make()
    with pytest.raises(ValueError):
        ad.configure({"data_saver": False, "content_ratings": ["safe"]})
    with pytest.raises(ValueError):
        ad.configure({"data_saver": "yes"})
    with pytest.raises(ValueError):
        ad.configure({"bogus": 1})
    ad.configure({"data_saver": True})


def test_resolve_url() -> None:
    ad, _, _ = make()
    assert ad.resolve_url(f"https://mangadex.org/title/{A}/dungeon") == A
    assert ad.resolve_url(f"https://mangadex.org/title/{A}") == A
    assert ad.resolve_url(f"https://www.mangadex.org/title/{A}") == A
    assert ad.resolve_url("https://example.com/title/" + A) is None
    assert ad.resolve_url("https://mangadex.org/about") is None


# ---- search / work ------------------------------------------------------------------------------
def test_search_maps_listings_and_filters() -> None:
    ad, http, _ = make({("GET", search_url(langs="en,ar")): fx("search_p1.json")})
    res = ad.search("dungeon", 1, languages=["en", "ar"], content_ratings=["safe", "suggestive"])
    by = {i.source_key: i for i in res.items}
    # erotica result dropped (defence if the API ignored the parameter); fr-only result dropped (no language overlap)
    assert set(by) == {A, "40a0362f-aac7-4465-bf3d-59652f7e8468"}
    a = by[A]
    assert a.title == "Dungeon" and "زنزانة" in a.alt_titles and "ダンジョン" in a.alt_titles
    assert a.languages == ("en", "ar") and a.original_language == "ja" and a.content_type == "manga"
    assert a.cover_url == f"https://uploads.mangadex.org/covers/{A}/26dcf98a.png.512.jpg"
    assert a.source_url == f"https://mangadex.org/title/{A}" and a.creator == "Blu Manga"
    assert a.content_rating == "safe" and a.description == "5 friends play a tabletop RPG."
    b = by["40a0362f-aac7-4465-bf3d-59652f7e8468"]
    assert (
        b.title == "Dungeon wo Tsukurou" and b.content_type == "manhwa" and b.content_rating == "suggestive"
    )
    assert "Let's Build a Dungeon" in b.alt_titles and b.creator == "Kim, Lee"
    assert res.next_page == 2
    assert http.calls[0].priority == Priority.INTERACTIVE and http.calls[0].host_classes == ("api",)


def test_search_url_carries_exactly_callers_ratings_and_default() -> None:
    ad, http, _ = make(
        {
            ("GET", search_url(ratings="safe&contentRating[]=erotica", langs="")): fx("search_p1.json"),
            ("GET", search_url(langs="")): fx("search_p1.json"),
        }
    )
    ad.search("dungeon", 1, languages=[], content_ratings=["safe", "erotica"])
    ad.search("dungeon", 1, languages=[])  # None -> PROFILE_CONTENT_FILTER_DEFAULT['mangadex']
    assert "contentRating[]=safe&contentRating[]=erotica" in http.calls[0].url
    assert "contentRating[]=suggestive" not in http.calls[0].url
    assert "contentRating[]=safe&contentRating[]=suggestive" in http.calls[1].url


def test_search_with_wider_filter_keeps_erotica() -> None:
    url = search_url(ratings="safe&contentRating[]=suggestive&contentRating[]=erotica", langs="en")
    ad, _, _ = make({("GET", url): fx("search_p1.json")})
    res = ad.search("dungeon", 1, languages=["en"], content_ratings=["safe", "suggestive", "erotica"])
    assert "Spicy One" in {i.title for i in res.items}


def test_search_encodes_query_and_pages() -> None:
    ad, http, _ = make({("GET", search_url("a%20%26%20b", 3, langs="")): fx("search_p3.json")})
    res = ad.search("a & b", 3, languages=[])
    assert res.next_page is None  # 40 + 20 >= 45
    assert http.calls[0].url.startswith(f"{API}/manga?title=a%20%26%20b&limit=20&offset=40")


def test_search_last_page_cap() -> None:
    ad, _, _ = make({("GET", search_url("x", 50, langs="")): fx("search_p1.json")})
    assert ad.search("x", 50, languages=[]).next_page is None  # page < 50 required


def latest_url(page: int = 1) -> str:
    return (
        f"{API}/manga?limit=20&offset={(page - 1) * 20}&includes[]=cover_art&includes[]=author&{ALL4}"
        "&hasAvailableChapters=true&order[latestUploadedChapter]=desc"
    )


def test_latest_requests_exact_url_and_maps_every_rating() -> None:
    ad, http, _ = make({("GET", latest_url()): fx("latest_p1.json")})
    res = ad.latest(1)
    assert http.calls[0].url == latest_url()
    assert http.calls[0].priority == Priority.INTERACTIVE and http.calls[0].host_classes == ("api",)
    assert [i.title for i in res.items] == [
        "Latest Safe",
        "Latest Suggestive",
        "Latest Erotica",
        "Latest Pornographic",
    ]
    assert [i.content_rating for i in res.items] == ["safe", "suggestive", "erotica", "pornographic"]
    assert res.items[1].content_type == "manhwa" and res.items[3].content_type == "manhua"
    assert res.items[0].creator == "Latest Author 1"
    assert res.items[0].cover_url and res.items[0].cover_url.endswith("/latest1.jpg.512.jpg")


def test_latest_pages_and_next_page() -> None:
    ad, http, _ = make({("GET", latest_url(2)): fx("latest_p1.json")})
    res = ad.latest(2)
    assert http.calls[0].url.startswith(f"{API}/manga?limit=20&offset=20&")
    assert res.next_page == 3  # offset 20 + limit 20 < total 45


def test_latest_last_page_by_total_and_by_cap() -> None:
    ad, _, _ = make({("GET", latest_url(3)): fx("latest_p1.json")})
    assert ad.latest(3).next_page is None  # 40 + 20 >= 45
    last = defaults.LATEST_MAX_PAGE
    ad2, _, _ = make({("GET", latest_url(last)): fx("latest_p1.json")})
    assert ad2.latest(last).next_page is None  # total would allow more; page cap wins


def test_latest_uses_the_callers_ticket() -> None:
    ad, http, _ = make({("GET", latest_url()): fx("latest_p1.json")})
    t = Ticket(Priority.BACKGROUND)
    ad.latest(1, ticket=t)
    assert http.calls[0].priority == Priority.BACKGROUND


def test_latest_parse_error() -> None:
    ad, _, _ = make({("GET", latest_url()): FakeResponse.json({"data": [{"id": "x"}], "total": 1})})
    with pytest.raises(SourceError) as e:
        ad.latest(1)
    assert e.value.code == "parse_error"


def test_get_work() -> None:
    ad, http, _ = make({("GET", f"{API}/manga/{A}?includes[]=cover_art&includes[]=author"): fx("work.json")})
    w = ad.get_work(A)
    assert w.source_key == A and w.title == "Dungeon" and w.content_rating == "safe"
    assert w.reading_direction == "auto" and w.cover_url and w.cover_url.endswith(".512.jpg")
    with pytest.raises(AssertionError):
        ad.get_work("other")  # unrouted: FakeSourceHttp refuses silent network
    assert http.calls[0].priority == Priority.INTERACTIVE


# ---- catalogue ----------------------------------------------------------------------------------
def feed_url(offset: int, limit: int, lang: str = "en") -> str:
    return (
        f"{API}/manga/{A}/feed?translatedLanguage[]={lang}&limit={limit}&offset={offset}"
        f"&order[volume]=asc&order[chapter]=asc&includes[]=scanlation_group&{ALL4}"
    )


def feed_routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", feed_url(0, 2)): fx("feed_p1.json"),
        ("GET", feed_url(2, 2)): fx("feed_p2.json"),
        ("GET", feed_url(4, 2)): fx("feed_p3.json"),
    }


def test_catalog_paginates_and_maps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "MANGADEX_FEED_PAGE", 2)
    ad, http, _ = make(feed_routes())
    res = ad.list_units(A, "en")
    assert res.complete and not res.stopped_early and len(http.calls) == 3
    u = {x.source_key: x for x in res.units}
    assert [x.source_key for x in res.units] == ["ch-0001", "ch-0002", "ch-0003", "ch-0004", "ch-0005"]
    c1 = u["ch-0001"]
    assert (c1.number, c1.volume, c1.title, c1.availability, c1.page_count) == (
        "1",
        "1",
        "The Start",
        "available",
        18,
    )
    assert c1.groups == ("Group A", "Group B") and c1.published_at == "2023-10-28T18:13:12+00:00"
    assert (
        u["ch-0002"].availability == "external" and u["ch-0002"].external_url == "https://publisher.test/c2"
    )
    assert u["ch-0003"].number is None and u["ch-0003"].unit_type == "one_shot"
    assert u["ch-0004"].availability == "unavailable"
    assert u["ch-0005"].availability == "unknown"


def test_catalog_priorities_interactive_then_background(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "MANGADEX_FEED_PAGE", 2)
    ad, http, _ = make(feed_routes())
    ad.list_units(A, "en", ticket=Ticket(Priority.INTERACTIVE))
    pr = [c.priority for c in http.calls]
    assert (
        pr[: defaults.CATALOG_INTERACTIVE_PAGES]
        == [Priority.INTERACTIVE] * defaults.CATALOG_INTERACTIVE_PAGES
    )
    assert pr[defaults.CATALOG_INTERACTIVE_PAGES :] == [Priority.BACKGROUND]


def test_catalog_failing_second_page_is_incomplete(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "MANGADEX_FEED_PAGE", 2)
    ad, http, _ = make({("GET", feed_url(0, 2)): fx("feed_p1.json")})
    http.fail(feed_url(2, 2), SourceError("unavailable", "boom"))
    res = ad.list_units(A, "en")
    assert not res.complete and [x.source_key for x in res.units] == ["ch-0001", "ch-0002"]


def test_catalog_failing_first_page_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "MANGADEX_FEED_PAGE", 2)
    ad, http, _ = make()
    http.fail(feed_url(0, 2), SourceError("unavailable", "boom"))
    with pytest.raises(SourceError):
        ad.list_units(A, "en")


# ---- pages --------------------------------------------------------------------------------------
def athome_url(chapter: str = CH) -> str:
    return f"{API}/at-home/server/{chapter}"


def img(base: str, quality: str, h: str, f: str) -> str:
    return f"{base}/{quality}/{h}/{f}"


HASH = "9e5e3dbd88387a2bb89acd21aefd91a6"
NODE_A = "https://cmdxd98sb0x3yprd.mangadex.network"
NODE_B = "https://other-node.mangadex.network"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def page_routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", athome_url()): fx("at-home_a.json"),
        ("GET", img(NODE_A, "data", HASH, "1-aaa1.png")): FakeResponse(PNG, media_type="image/png"),
        ("GET", img(NODE_A, "data", HASH, "2-aaa2.png")): FakeResponse(PNG, media_type="image/png"),
        ("GET", img(NODE_A, "data-saver", HASH, "1-bbb1.jpg")): FakeResponse(PNG, media_type="image/jpeg"),
    }


def test_page_descriptor_data_and_data_saver() -> None:
    ad, http, _ = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.PREFETCH))
    assert (d.unit_key, d.version, d.quality, d.count) == (CH, HASH, "data", 3)
    assert d.items[0] == "1-aaa1.png"
    assert http.calls[0].host_classes == ("api", "athome") and http.calls[0].priority == Priority.PREFETCH
    ad.configure({"data_saver": True})
    d2 = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    assert d2.quality == "data-saver" and d2.items[0] == "1-bbb1.jpg"


def test_fetch_page_uses_memoised_baseurl_no_athome_call() -> None:
    ad, http, clock = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    n = len(http.calls)
    out = ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert out.data == PNG and out.media_type == "image/png"
    ad.fetch_page(CH, d, 1, ticket=Ticket(Priority.NEAR))
    assert [c.url for c in http.calls[n:]] == [
        img(NODE_A, "data", HASH, "1-aaa1.png"),
        img(NODE_A, "data", HASH, "2-aaa2.png"),
    ]
    assert http.calls[n].priority == Priority.VIEW and http.calls[n + 1].priority == Priority.NEAR
    assert "nodes" in http.calls[n].host_classes


def test_baseurl_expiry_one_athome_call() -> None:
    ad, http, clock = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    clock.t += defaults.ATHOME_BASEURL_TTL_S + 1
    before = len([c for c in http.calls if "/at-home/" in c.url])
    ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    ad.fetch_page(CH, d, 1, ticket=Ticket(Priority.VIEW))
    assert len([c for c in http.calls if "/at-home/" in c.url]) == before + 1


def test_fetch_page_without_memo_calls_athome_first_with_same_ticket() -> None:
    ad, http, _ = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    ad2, http2, _ = make(
        page_routes()
    )  # fresh adapter: no baseUrl in memory (e.g. descriptor came from disk)
    ad2.fetch_page(CH, d, 0, ticket=Ticket(Priority.NEAR))
    assert "/at-home/" in http2.calls[0].url and http2.calls[0].priority == Priority.NEAR
    assert http2.calls[1].url == img(NODE_A, "data", HASH, "1-aaa1.png")


def test_node_failure_refreshes_baseurl_and_retries_once() -> None:
    routes = page_routes()
    ad, http, _ = make(routes)
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    http.fail(img(NODE_A, "data", HASH, "1-aaa1.png"), SourceError("unavailable", "HTTP 403"))
    http.add("GET", athome_url(), fx("at-home_b.json"))
    http.add("GET", img(NODE_B, "data", HASH, "1-aaa1.png"), FakeResponse(PNG, media_type="image/png"))
    n = len(http.calls)
    out = ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert out.data == PNG
    urls = [c.url for c in http.calls[n:]]
    assert urls == [
        img(NODE_A, "data", HASH, "1-aaa1.png"),
        athome_url(),
        img(NODE_B, "data", HASH, "1-aaa1.png"),
    ]


def test_changed_hash_raises_not_found() -> None:
    ad, http, _ = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    http.fail(img(NODE_A, "data", HASH, "1-aaa1.png"), SourceError("not_found", "404"))
    http.add("GET", athome_url(), fx("at-home_newhash.json"))
    with pytest.raises(SourceError) as e:
        ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"


def test_uploads_baseurl_is_charged_to_uploads_class() -> None:
    routes = page_routes()
    routes[("GET", athome_url())] = fx("at-home_uploads.json")
    routes[("GET", img("https://uploads.mangadex.org", "data", HASH, "1-aaa1.png"))] = FakeResponse(
        PNG, media_type="image/png"
    )
    ad, http, _ = make(routes)
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert http.calls[-1].host_classes == ("uploads",)


def test_index_out_of_range_is_not_found() -> None:
    ad, _, _ = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    with pytest.raises(SourceError) as e:
        ad.fetch_page(CH, d, 9, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"


def test_athome_is_single_flight_per_chapter() -> None:
    ad, http, _ = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    ad2, http2, _ = make(page_routes())
    barrier = threading.Barrier(4)

    def go() -> None:
        barrier.wait()
        ad2.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))

    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len([c for c in http2.calls if "/at-home/" in c.url]) == 1


# ---- reports ------------------------------------------------------------------------------------
REPORT = "https://api.mangadex.network/report"


def test_reports_queued_at_background_and_never_block(monkeypatch: pytest.MonkeyPatch) -> None:
    ad, http, _ = make(page_routes(), report_images=True)
    http.add("POST", REPORT, FakeResponse(b""))
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert ad.wait_reports_idle(2.0)
    posts = [c for c in http.calls if c.method == "POST"]
    assert len(posts) == 1 and posts[0].priority == Priority.BACKGROUND
    body: Any = posts[0].data
    assert body["url"] == img(NODE_A, "data", HASH, "1-aaa1.png") and body["success"] is True
    assert body["bytes"] == len(PNG) and body["cached"] is False and isinstance(body["duration"], int)
    ad.close()


def test_report_queue_full_drops_without_blocking() -> None:
    ad, http, _ = make(page_routes(), report_images=True, start_report_worker=False)
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    for _ in range(defaults.ATHOME_REPORT_QUEUE_MAX + 20):
        ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert ad.pending_reports() == defaults.ATHOME_REPORT_QUEUE_MAX
    assert not [c for c in http.calls if c.method == "POST"]


def test_no_reports_by_default() -> None:
    ad, http, _ = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert ad.pending_reports() == 0 and not [c for c in http.calls if c.method == "POST"]


# ---- covers / status ---------------------------------------------------------------------------
def test_fetch_cover_and_status() -> None:
    url = f"https://uploads.mangadex.org/covers/{A}/x.png.512.jpg"
    ad, http, _ = make({("GET", url): FakeResponse(PNG, media_type="image/jpeg")})
    out = ad.fetch_cover(url, ticket=Ticket(Priority.INTERACTIVE))
    assert out.data == PNG and http.calls[0].host_classes == ("uploads",)
    assert ad.status() == ("ok", None)
    http.fail("https://uploads.mangadex.org/y", "tls")
    with pytest.raises(SourceError):
        ad.fetch_cover("https://uploads.mangadex.org/y", ticket=Ticket(Priority.INTERACTIVE))
    assert ad.status() == ("unavailable", "tls")


def test_book_file_unsupported() -> None:
    ad, _, _ = make()
    with pytest.raises(SourceError) as e:
        ad.book_file("x")
    assert e.value.code == "capability"


# ---- review M2 / S3: one at-home answer serves the descriptor and the pages ---------------------
def athome_calls(http: FakeSourceHttp) -> int:
    return len([c for c in http.calls if "/at-home/" in c.url])


def test_descriptor_then_page_within_ttl_is_one_athome_call() -> None:
    ad, http, _ = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.PREFETCH))
    ad.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    assert athome_calls(http) == 1


def test_page_then_descriptor_within_ttl_is_one_athome_call() -> None:
    ad, http, clock = make(page_routes())
    d = ad.page_descriptor(CH, ticket=Ticket(Priority.PREFETCH))
    ad2, http2, _ = make(page_routes())  # no memo: the page asks first
    ad2.fetch_page(CH, d, 0, ticket=Ticket(Priority.VIEW))
    again = ad2.page_descriptor(CH, ticket=Ticket(Priority.PREFETCH))
    assert again == d or again.items == d.items
    assert athome_calls(http2) == 1


def test_descriptor_after_ttl_asks_again() -> None:
    ad, http, clock = make(page_routes())
    ad.page_descriptor(CH, ticket=Ticket(Priority.PREFETCH))
    clock.t += defaults.ATHOME_BASEURL_TTL_S + 1
    ad.page_descriptor(CH, ticket=Ticket(Priority.PREFETCH))
    assert athome_calls(http) == 2


def test_a_waiting_view_raises_the_ticket_of_the_at_home_holder() -> None:
    """S3: the chapter lock holder runs at AHEAD; a VIEW for the same chapter must not wait behind that priority."""
    gate = threading.Event()
    entered = threading.Event()

    class SlowHttp(FakeSourceHttp):
        def get_json(self, url: str, *, priority: Priority | Ticket) -> Any:
            if "/at-home/" in url:
                entered.set()
                gate.wait(5)
            return super().get_json(url, priority=priority)

    clock = Clock()
    probe = MangaDexAdapter(http=FakeSourceHttp(), clock=clock)
    http = SlowHttp(page_routes(), classes=probe.host_classes)
    ad = MangaDexAdapter(http=http, clock=clock)
    d = MangaDexAdapter(
        http=FakeSourceHttp(page_routes(), classes=probe.host_classes), clock=clock
    ).page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    holder = Ticket(Priority.AHEAD)
    t1 = threading.Thread(target=lambda: ad.fetch_page(CH, d, 0, ticket=holder))
    t1.start()
    assert entered.wait(5)
    view = Ticket(Priority.VIEW)
    t2 = threading.Thread(target=lambda: ad.fetch_page(CH, d, 1, ticket=view))
    t2.start()
    deadline = threading.Event()
    for _ in range(100):
        if holder.priority == Priority.VIEW:
            break
        deadline.wait(0.02)
    assert holder.priority == Priority.VIEW
    gate.set()
    t1.join(5)
    t2.join(5)
    assert athome_calls(http) == 1


# ---- 2026-12-23: a dead node must not cost one at-home call per page ------------------------------
def test_pages_failing_on_one_dead_node_share_one_new_node() -> None:
    ad, http, _ = make(page_routes())
    desc = ad.page_descriptor(CH, ticket=Ticket(Priority.VIEW))
    old = ad._base[CH][0]
    http.add("GET", athome_url(), fx("at-home_b.json"))
    before = athome_calls(http)
    gate = threading.Barrier(2, timeout=5)
    good = ad._image
    failed: set[int] = set()

    def image(base: str, d: Any, index: int, ticket: Ticket) -> Any:
        if base == old:
            gate.wait()  # both pages are already on the dead node when it fails
            failed.add(index)
            raise SourceError("unavailable", "HTTP 502")
        return base

    ad._image = image  # type: ignore[method-assign]
    out: list[Any] = []
    threads = [
        threading.Thread(
            target=lambda i=i: out.append(ad.fetch_page(CH, desc, i, ticket=Ticket(Priority.VIEW)))
        )
        for i in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert good and failed == {0, 1} and len(out) == 2 and len(set(out)) == 1
    assert athome_calls(http) == before + 1


def test_old_chapters_are_forgotten() -> None:
    routes = {("GET", athome_url(f"c{i}")): fx("at-home_a.json") for i in range(3)}
    ad, _, clock = make(routes)
    ad.page_descriptor("c0", ticket=Ticket(Priority.VIEW))
    ad.page_descriptor("c1", ticket=Ticket(Priority.VIEW))
    clock.t += defaults.ATHOME_BASEURL_TTL_S + 1
    ad.page_descriptor("c2", ticket=Ticket(Priority.VIEW))
    assert set(ad._base) == {"c2"} and set(ad._locks) == {"c2"}
