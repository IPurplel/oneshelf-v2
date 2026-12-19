from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.parse import quote

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.threeasq import ThreeAsqAdapter, host_classes_from_defaults
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "3asq"
BASE = "https://3asq.online"
HTML = "text/html; charset=UTF-8"


def fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=HTML)


def html(body: str) -> FakeResponse:
    return FakeResponse(body=body.encode(), media_type=HTML)


def search_url(q: str, page: int = 1) -> str:
    qs = f"s={quote(q)}&post_type=wp-manga"
    return f"{BASE}/?{qs}" if page == 1 else f"{BASE}/page/{page}/?{qs}"


def ajax(slug: str, n: int) -> str:
    return f"{BASE}/manga/{slug}/ajax/chapters/?t={n}"


def make(routes: dict[tuple[str, str], FakeResponse] | None = None) -> tuple[ThreeAsqAdapter, FakeSourceHttp]:
    adapter = ThreeAsqAdapter()
    http = FakeSourceHttp(routes or {}, classes=adapter.host_classes)
    adapter.bind_http(http)
    return adapter, http


# ---- identity -------------------------------------------------------------------------------
def test_info_and_host_classes_follow_the_contract():
    a = ThreeAsqAdapter()
    assert a.info.id == "3asq"
    assert a.info.languages == ("ar",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert a.info.rating_scheme is None
    assert a.info.progressive_catalog is True
    names = {c.name: c for c in a.host_classes}
    assert set(names) == {"site", "uploads"}
    assert names["site"].exclude_prefixes == ("/wp-content/uploads/",)
    assert names["uploads"].path_prefix == "/wp-content/uploads/"
    assert names["site"].hosts == defaults.THREEASQ_HOSTS
    assert host_classes_from_defaults() == a.host_classes


def test_unbound_adapter_is_unavailable_not_a_crash():
    a = ThreeAsqAdapter()
    with pytest.raises(SourceError) as e:
        a.search("x", 1, languages=["ar"])
    assert e.value.code == "unavailable"


# ---- search ---------------------------------------------------------------------------------
def test_search_page_1_and_2_urls_and_card_mapping():
    q = "البطل"
    a, http = make({("GET", search_url(q)): fx("search.html"), ("GET", search_url(q, 2)): fx("search.html")})
    res = a.search(q, 1, languages=["ar"])
    a.search(q, 2, languages=["ar"])
    assert [c.url for c in http.calls] == [search_url(q), search_url(q, 2)]
    assert len(res.items) == 4
    first = res.items[0]
    assert first.source_key == "2-nen-b-gumi-yuusha-destroyers"
    assert first.title == "Ni nen B gumi Yuusha Destroyers"
    assert first.languages == ("ar",)
    assert first.cover_url and first.cover_url.startswith(
        "https://3asq.online/wp-content/uploads/2026/04/90931d66"
    )
    assert first.source_url == f"{BASE}/manga/2-nen-b-gumi-yuusha-destroyers/"
    assert first.content_type == "manga"
    assert first.content_rating is None
    assert first.creator == "سوراتشي هيدياكي"
    assert first.alt_titles == ("Hero destroyer class 2-B",)
    assert res.next_page is None
    assert http.calls[0].host_classes == ("site",)
    assert http.calls[0].priority == Priority.INTERACTIVE


def test_search_cover_prefers_data_src_over_lazy_placeholder():
    a, _ = make({("GET", search_url("x")): fx("search-lazy.html")})
    res = a.search("x", 1, languages=[])
    assert res.items
    for item in res.items:
        assert item.cover_url is None or "dflazy" not in item.cover_url
    assert res.items[0].cover_url and "/wp-content/uploads/2026/04/" in res.items[0].cover_url


def test_search_keeps_arabic_titles_intact():
    card = (
        '<div class="c-tabs-item"><div class="c-tabs-item__content"><div class="post-title"><h3>'
        '<a href="https://3asq.online/manga/%d8%a8%d8%b7%d9%84/">البطل الأخير</a></h3></div></div></div>'
    )
    a, _ = make({("GET", search_url("x")): html(card)})
    (item,) = a.search("x", 1, languages=[]).items
    assert item.title == "البطل الأخير"
    assert item.source_key == "بطل"


@pytest.mark.parametrize(
    ("page", "expected"),
    [(1, 2), (49, 50), (50, None)],
)
def test_search_next_page_from_link_and_capped_at_50(page: int, expected: int | None):
    body = (
        '<div class="c-tabs-item__content"><div class="post-title"><a href="https://3asq.online/manga/a/">A</a></div></div>'
        '<div class="wp-pagenavi"><a class="nextpostslink" href="https://3asq.online/page/2/?s=x">»</a></div>'
    )
    a, _ = make({("GET", search_url("x", page)): html(body)})
    assert a.search("x", page, languages=[]).next_page == expected


def test_search_empty_query_makes_no_request():
    a, http = make()
    assert a.search("   ", 1, languages=[]).items == ()
    assert http.calls == []


def test_search_without_cards_is_empty():
    a, _ = make({("GET", search_url("zzz")): html("<html><body>لا نتائج</body></html>")})
    res = a.search("zzz", 1, languages=[])
    assert res.items == () and res.next_page is None


# ---- resolve_url ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://3asq.online/manga/baki-dou/", "baki-dou"),
        ("https://3asq.online/manga/baki-dou", "baki-dou"),
        ("https://3asq.online/manga/baki-dou/12/", "baki-dou"),
        ("https://3asq.online/manga/baki-dou/12", "baki-dou"),
        ("https://3asq.online/manga/baki-dou/?utm=x#frag", "baki-dou"),
        ("https://3asq.online/manga/%d8%a8%d8%b7%d9%84/", "بطل"),
        ("http://3asq.online/manga/baki-dou/", None),
        ("https://www.3asq.online/manga/baki-dou/", None),
        ("https://3asq.online.evil.test/manga/baki-dou/", None),
        ("https://3asq.online/manga/", None),
        ("https://3asq.online/manga/page/2/", None),
        ("https://3asq.online/?s=x", None),
        ("https://other.test/manga/baki-dou/", None),
        ("not a url", None),
    ],
)
def test_resolve_url(url: str, expected: str | None):
    a, http = make()
    assert a.resolve_url(url) == expected
    assert http.calls == []


# ---- work -----------------------------------------------------------------------------------
def test_get_work_from_og_tags():
    a, http = make({("GET", f"{BASE}/manga/baki-dou/"): fx("series.html")})
    w = a.get_work("baki-dou")
    assert w.source_key == "baki-dou"
    assert w.title == "Baki-Dou"
    assert w.cover_url == "https://3asq.online/wp-content/uploads/2025/09/Baki-Dou.jpg"
    assert w.description and "Baki-Dou" in w.description
    assert w.content_type == "manga"
    assert w.reading_direction == "auto"
    assert w.languages == ("ar",)
    assert http.calls[0].host_classes == ("site",)


_WORK = """<html><head><meta property="og:title" content="عنوان"></head><body>
<div class="post-content_item mg_alternative"><div class="summary-heading"><h5>أسماء أخرى</h5></div>
<div class="summary-content"> Alt One, Alt Two ، الاسم الثالث </div></div>
<div class="post-content_item"><div class="summary-heading"><h5>النوع</h5></div>
<div class="summary-content">{type}</div></div>
<div class="description-summary"><div class="summary__content"><p>وصف الأحداث</p></div></div>
</body></html>"""


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("مانهوا", "manhwa"),
        ("Manhwa", "manhwa"),
        ("مانها", "manhua"),
        ("manhua", "manhua"),
        ("مانجا", "manga"),
        ("", "manga"),
    ],
)
def test_get_work_type_maps_to_content_type(label: str, expected: str):
    a, _ = make({("GET", f"{BASE}/manga/w/"): html(_WORK.format(type=label))})
    w = a.get_work("w")
    assert w.content_type == expected
    assert w.alt_titles == ("Alt One", "Alt Two", "الاسم الثالث")
    assert w.description == "وصف الأحداث"


def test_get_work_not_found_propagates():
    a, _ = make({("GET", f"{BASE}/manga/gone/"): FakeResponse(status=404)})
    with pytest.raises(SourceError) as e:
        a.get_work("gone")
    assert e.value.code == "not_found"


@pytest.mark.parametrize("bad", ["", "a/b", "../x", "a?b", "a b"])
def test_work_keys_that_could_alter_the_url_are_refused(bad: str):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.get_work(bad)
    assert e.value.code == "not_found"
    assert http.calls == []


# ---- catalogue ------------------------------------------------------------------------------
WORK_URL = f"{BASE}/manga/one-piece/"


def paged_routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("POST", ajax("one-piece", 1)): fx("chapters-paged-1.html"),
        ("POST", ajax("one-piece", 2)): fx("chapters-paged-2.html"),
        ("POST", ajax("one-piece", 3)): fx("chapters-end.html"),
    }


def test_list_units_reading_order_complete_and_progressive():
    a, http = make(paged_routes())
    batches: list[list[str]] = []

    def progress(batch):
        batches.append([u.source_key for u in batch])
        return True

    res = a.list_units("one-piece", "ar", progress=progress)
    # newest first inside each batch, newest page first
    assert batches == [
        ["one-piece/1197", "one-piece/1196", "one-piece/1195"],
        ["one-piece/1154", "one-piece/1153"],
    ]
    assert [u.source_key for u in res.units] == [
        "one-piece/1153",
        "one-piece/1154",
        "one-piece/1195",
        "one-piece/1196",
        "one-piece/1197",
    ]
    assert res.complete is True and res.stopped_early is False
    assert all(u.availability == "available" for u in res.units)
    assert res.units[-1].number == "1197"
    assert res.units[-1].title and "1197" in res.units[-1].title
    assert [c.url for c in http.calls] == [ajax("one-piece", n) for n in (1, 2, 3)]


def test_every_ajax_call_is_a_post_with_xhr_and_work_referer_on_site_class():
    a, http = make(paged_routes())
    a.list_units("one-piece", "ar")
    for call in http.calls:
        assert call.method == "POST"
        assert call.headers["X-Requested-With"] == "XMLHttpRequest"
        assert call.headers["Referer"] == WORK_URL
        assert call.headers["Accept"] == "text/html"
        assert call.host_classes == ("site",)
        assert {k.lower() for k in call.headers} <= {"accept", "referer", "x-requested-with"}


def test_first_two_pages_interactive_then_background():
    a, http = make(paged_routes())
    a.list_units("one-piece", "ar", ticket=Ticket(Priority.INTERACTIVE))
    assert [c.priority for c in http.calls] == [
        Priority.INTERACTIVE,
        Priority.INTERACTIVE,
        Priority.BACKGROUND,
    ]


def test_lettered_chapters_have_no_number_and_list_is_reversed():
    routes = {
        ("POST", ajax("berserk", 1)): fx("chapters-lettered.html"),
        ("POST", ajax("berserk", 2)): fx("chapters-end.html"),
    }
    a, _ = make(routes)
    res = a.list_units("berserk", "ar")
    assert len(res.units) >= 400
    assert res.units[0].source_key == "berserk/0a"
    assert res.units[0].number is None
    assert res.units[1].number is None  # 0b
    assert res.units[-1].source_key == "berserk/386"
    assert res.units[-1].number == "386"
    assert res.complete is True


def test_published_at_parsed_from_arabic_date():
    routes = {
        ("POST", ajax("baki-dou", 1)): fx("chapters.html"),
        ("POST", ajax("baki-dou", 2)): fx("chapters-end.html"),
    }
    a, _ = make(routes)
    res = a.list_units("baki-dou", "ar")
    by_key = {u.source_key: u for u in res.units}
    assert by_key["baki-dou/3"].published_at == "2026-01-24T00:00:00.000Z"
    assert by_key["baki-dou/1"].published_at == "2025-10-01T00:00:00.000Z"
    assert by_key["baki-dou/1"].title == "1 - تثاؤب"


def test_relative_release_date_is_left_unset():
    a, _ = make(paged_routes())
    res = a.list_units("one-piece", "ar")
    newest = res.units[-1]
    assert newest.source_key == "one-piece/1197"
    assert newest.published_at is None  # "منذ يوم واحد"


def test_progress_false_stops_after_that_page():
    a, http = make(paged_routes())
    res = a.list_units("one-piece", "ar", progress=lambda batch: False)
    assert res.stopped_early is True and res.complete is False
    assert [u.source_key for u in res.units] == ["one-piece/1195", "one-piece/1196", "one-piece/1197"]
    assert len(http.calls) == 1


def test_failing_second_page_returns_first_page_incomplete():
    routes = paged_routes()
    del routes[("POST", ajax("one-piece", 2))]
    a, http = make(routes)
    http.fail(ajax("one-piece", 2), SourceError("unavailable", "boom"))
    res = a.list_units("one-piece", "ar")
    assert res.complete is False and res.stopped_early is False
    assert [u.source_key for u in res.units] == ["one-piece/1195", "one-piece/1196", "one-piece/1197"]


def test_failing_first_page_raises():
    a, http = make()
    http.fail(ajax("one-piece", 1), SourceError("unavailable", "boom"))
    with pytest.raises(SourceError) as e:
        a.list_units("one-piece", "ar")
    assert e.value.code == "unavailable"


def test_site_that_ignores_t_and_repeats_the_list_terminates_complete():
    same = fx("chapters.html")
    routes = {("POST", ajax("baki-dou", n)): same for n in range(1, 5)}
    a, http = make(routes)
    res = a.list_units("baki-dou", "ar")
    assert len(res.units) == 3 and res.complete is True
    assert len(http.calls) == 2


def test_listing_stops_at_max_pages_incomplete(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(defaults, "THREEASQ_MAX_LIST_PAGES", 2)

    def page(n: int) -> FakeResponse:
        return html(
            f'<ul><li class="wp-manga-chapter"><a href="https://3asq.online/manga/s/{n}/">{n}</a></li></ul>'
        )

    a, http = make({("POST", ajax("s", n)): page(n) for n in (1, 2, 3)})
    res = a.list_units("s", "ar")
    assert res.complete is False
    assert len(res.units) == 2 and len(http.calls) == 2


def test_chapter_link_off_host_is_skipped():
    body = (
        '<li class="wp-manga-chapter"><a href="https://evil.test/manga/s/1/">1</a></li>'
        '<li class="wp-manga-chapter"><a href="https://3asq.online/manga/s/2/">2</a></li>'
    )
    a, _ = make({("POST", ajax("s", 1)): html(body), ("POST", ajax("s", 2)): fx("chapters-end.html")})
    res = a.list_units("s", "ar")
    assert [u.source_key for u in res.units] == ["s/2"]


def test_robots_disallowed_ajax_falls_back_to_chapter_list_in_work_page():
    work_page = (
        '<html><body><ul class="main"><li class="wp-manga-chapter"><a href="https://3asq.online/manga/s/2/">2</a></li>'
        '<li class="wp-manga-chapter"><a href="https://3asq.online/manga/s/1/">1</a></li></ul></body></html>'
    )
    a, http = make({("GET", f"{BASE}/manga/s/"): html(work_page)})
    http.fail(ajax("s", 1), SourceError("robots_disallowed", "ajax"))
    res = a.list_units("s", "ar")
    assert [u.source_key for u in res.units] == ["s/1", "s/2"]
    assert res.complete is True


def test_robots_disallowed_ajax_and_no_list_in_work_page_raises_capability():
    a, http = make({("GET", f"{BASE}/manga/s/"): fx("series.html")})
    http.fail(ajax("s", 1), SourceError("robots_disallowed", "ajax"))
    with pytest.raises(SourceError) as e:
        a.list_units("s", "ar")
    assert e.value.code == "robots_disallowed"


# ---- pages ----------------------------------------------------------------------------------
CH_URL = f"{BASE}/manga/one-piece/0chapter/"
UP = "/wp-content/uploads/WP-manga/data/manga_5ca2daf920c76/76f638ca0ebffcd70733daf68dc212c6/"


def test_page_descriptor_from_chapter_html_trims_and_orders():
    a, http = make({("GET", CH_URL): fx("chapter.html")})
    t = Ticket(Priority.VIEW)
    d = a.page_descriptor("one-piece/0chapter", ticket=t)
    assert d.unit_key == "one-piece/0chapter"
    assert d.quality == "orig"
    assert d.items == tuple(UP + n for n in ("00.jpeg", "00a.jpg", "00b.jpg", "01.jpg", "02.jpg"))
    assert d.count == 5
    assert len(d.version) == 12
    assert d.version == hashlib.sha256("\n".join(d.items).encode()).hexdigest()[:12]
    assert http.calls[0].priority == Priority.VIEW
    assert http.calls[0].host_classes == ("site",)


def test_page_descriptor_prefers_data_src():
    a, _ = make({("GET", f"{BASE}/manga/one-piece/1197/"): fx("chapter-lazy.html")})
    d = a.page_descriptor("one-piece/1197", ticket=Ticket(Priority.PREFETCH))
    assert d.count == 4
    assert all(i.endswith(".jpg") and i.startswith("/wp-content/uploads/") for i in d.items)
    assert d.items[1].endswith("1197_02.jpg")  # this one has no src at all, only data-src


def test_descriptor_version_stable_and_changes_with_list():
    a, _ = make({("GET", CH_URL): fx("chapter.html")})
    d1 = a.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW))
    d2 = a.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW))
    assert d1.version == d2.version
    changed = (FIX / "chapter.html").read_text(encoding="utf-8").replace("02.jpg", "03.jpg")
    a2, _ = make({("GET", CH_URL): html(changed)})
    assert a2.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW)).version != d1.version


def test_descriptor_json_roundtrip():
    a, _ = make({("GET", CH_URL): fx("chapter.html")})
    d = a.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW))
    assert PageDescriptor.from_json(d.to_json()) == d


def test_chapter_without_images_is_unavailable():
    a, _ = make({("GET", CH_URL): html("<html><body><div class='reading-content'></div></body></html>")})
    with pytest.raises(SourceError) as e:
        a.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW))
    assert e.value.code == "unavailable"


@pytest.mark.parametrize("bad", ["one-piece", "a/b/c", "/x", "a/ ", ""])
def test_unit_keys_are_validated(bad: str):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.page_descriptor(bad, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"
    assert http.calls == []


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def test_fetch_page_uses_uploads_class_referer_and_given_priority():
    a, http = make({("GET", CH_URL): fx("chapter.html")})
    d = a.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW))
    http.add("GET", BASE + d.items[3], FakeResponse(body=PNG, media_type="image/jpeg"))
    img = a.fetch_page("one-piece/0chapter", d, 3, ticket=Ticket(Priority.NEAR))
    assert img.data == PNG and img.media_type == "image/jpeg"
    call = http.calls[-1]
    assert call.url == BASE + d.items[3]
    assert call.host_classes == ("uploads",)
    assert call.priority == Priority.NEAR
    assert call.headers == {"Referer": CH_URL}


def test_off_host_image_fails_only_that_index():
    body = (
        '<div class="reading-content">'
        '<img class="wp-manga-chapter-img" src=" https://3asq.online/wp-content/uploads/a.jpg">'
        '<img class="wp-manga-chapter-img" src="https://evil.test/b.jpg">'
        '<img class="wp-manga-chapter-img" src="http://3asq.online/wp-content/uploads/c.jpg">'
        '<img class="wp-manga-chapter-img" src="/wp-content/uploads/d.jpg">'
        "</div>"
    )
    a, http = make({("GET", f"{BASE}/manga/s/1/"): html(body)})
    d = a.page_descriptor("s/1", ticket=Ticket(Priority.VIEW))
    assert d.count == 4  # numbering stays right
    http.add("GET", f"{BASE}/wp-content/uploads/a.jpg", FakeResponse(body=PNG, media_type="image/jpeg"))
    http.add("GET", f"{BASE}/wp-content/uploads/d.jpg", FakeResponse(body=PNG, media_type="image/jpeg"))
    assert a.fetch_page("s/1", d, 0, ticket=Ticket(Priority.VIEW)).data == PNG
    for bad in (1, 2):
        with pytest.raises(SourceError) as e:
            a.fetch_page("s/1", d, bad, ticket=Ticket(Priority.VIEW))
        assert e.value.code == "forbidden_host"
    assert a.fetch_page("s/1", d, 3, ticket=Ticket(Priority.VIEW)).data == PNG
    assert all("evil.test" not in c.url for c in http.calls)


def test_fetch_page_index_out_of_range_is_not_found():
    a, _ = make({("GET", CH_URL): fx("chapter.html")})
    d = a.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW))
    with pytest.raises(SourceError) as e:
        a.fetch_page("one-piece/0chapter", d, 99, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"


def test_fetch_page_gone_upstream_is_not_found():
    a, http = make({("GET", CH_URL): fx("chapter.html")})
    d = a.page_descriptor("one-piece/0chapter", ticket=Ticket(Priority.VIEW))
    http.add("GET", BASE + d.items[0], FakeResponse(status=404))
    with pytest.raises(SourceError) as e:
        a.fetch_page("one-piece/0chapter", d, 0, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"


def test_fetch_cover_allowlisted_only():
    a, http = make()
    url = f"{BASE}/wp-content/uploads/2025/09/Baki-Dou.jpg"
    http.add("GET", url, FakeResponse(body=PNG, media_type="image/jpeg"))
    img = a.fetch_cover(url, ticket=Ticket(Priority.INTERACTIVE))
    assert img.data == PNG
    assert http.calls[0].host_classes == ("uploads",)
    with pytest.raises(SourceError) as e:
        a.fetch_cover("https://evil.test/x.jpg", ticket=Ticket(Priority.INTERACTIVE))
    assert e.value.code == "forbidden_host"


def test_unsupported_capabilities_raise_capability():
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.book_file("x")
    assert e.value.code == "capability"
    with pytest.raises(SourceError) as e2:
        a.fetch_book(None, Path("x.pdf"), max_bytes=1, ticket=Ticket(Priority.VIEW))  # type: ignore[arg-type]
    assert e2.value.code == "capability"


# ---- status ---------------------------------------------------------------------------------
def test_status_follows_last_transport_error():
    a, http = make({("GET", f"{BASE}/manga/w/"): html(_WORK.format(type=""))})
    assert a.status() == ("ok", None)
    http.fail(search_url("x"), "tls")
    with pytest.raises(SourceError):
        a.search("x", 1, languages=[])
    assert a.status() == ("unavailable", "tls")
    a.get_work("w")
    assert a.status() == ("ok", None)


def test_configure_accepts_only_empty_settings():
    a = ThreeAsqAdapter()
    a.configure({})
    with pytest.raises(ValueError):
        a.configure({"x": 1})
