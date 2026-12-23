from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.peppercarrot import PepperCarrotAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "peppercarrot"
BASE = "https://www.peppercarrot.com"
HTML = "text/html; charset=UTF-8"
IMG = f"{BASE}/0_sources/ep07_The-Wish/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E07P03.jpg"


def fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=HTML)


def make(
    routes: dict[tuple[str, str], FakeResponse] | None = None,
) -> tuple[PepperCarrotAdapter, FakeSourceHttp]:
    a = PepperCarrotAdapter()
    http = FakeSourceHttp(routes or {}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


LIST_AR = (("GET", f"{BASE}/ar/webcomics/peppercarrot.html"), fx("list-ar.html"))
LIST_EN = (("GET", f"{BASE}/en/webcomics/peppercarrot.html"), fx("list-en.html"))
EP07 = (("GET", f"{BASE}/ar/webcomic/ep07_The-Wish.html"), fx("episode-ar-ep07.html"))
EP39_EN = (("GET", f"{BASE}/en/webcomic/ep39_The-Tavern.html"), fx("episode-en-ep39.html"))
EP39_AR = (("GET", f"{BASE}/ar/webcomic/ep39_The-Tavern.html"), fx("episode-ar-ep39-untranslated.html"))


def test_info_and_host_classes():
    a = PepperCarrotAdapter()
    assert a.info.id == "peppercarrot" and a.info.kinds == ("comic",)
    assert a.info.languages == ("ar", "en") == defaults.PEPPERCARROT_LANGS
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert "CC BY 4.0" in a.info.attribution and "David Revoy" in a.info.attribution
    names = {c.name: c for c in a.host_classes}
    assert set(names) == {"site", "images"}
    assert names["images"].path_prefix == "/0_sources/"
    assert names["site"].exclude_prefixes == ("/0_sources/",)
    assert all(c.hosts == defaults.PEPPERCARROT_HOSTS for c in a.host_classes)


def test_unbound_is_unavailable_and_configure_rejects_settings():
    a = PepperCarrotAdapter()
    with pytest.raises(SourceError) as e:
        a.get_work("ar")
    assert e.value.code == "unavailable"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_get_work_maps_listing_and_cover_from_first_translated_episode():
    a, http = make(dict([LIST_AR]))
    w = a.get_work("ar")
    assert w.source_key == "ar" and w.title == "Pepper&Carrot (العربية)" and w.languages == ("ar",)
    assert w.content_type == "comic" and w.reading_direction == "ltr" and w.creator == "David Revoy"
    assert w.cover_url == (
        f"{BASE}/0_sources/ep01_Potion-of-Flight/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E01P00.jpg"
    )
    assert w.source_url == f"{BASE}/ar/webcomics/peppercarrot.html"
    assert [c.host_classes for c in http.calls] == [("site",)]


def test_get_work_rejects_unknown_language():
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.get_work("xx")
    assert e.value.code == "not_found"


def test_arabic_units_are_translated_episodes_only_in_reading_order():
    a, _ = make(dict([LIST_AR]))
    res = a.list_units("ar", "ar")
    assert res.complete
    keys = [u.source_key for u in res.units]
    assert keys == [
        "ar/ep01_Potion-of-Flight",
        "ar/ep02_Rainbow-potions",
        "ar/ep05_Special-holiday-episode",
        "ar/ep07_The-Wish",
        "ar/ep08_Pepper-s-Birthday-Party",
    ]  # ep39 is not translated into Arabic: absent
    first = res.units[0]
    assert first.title == "حلقة ١ : جُرعةُ الطَيران" and first.number == "1"
    assert first.published_at == "2014-05-10T00:00:00.000Z"
    assert first.availability == "available" and first.unit_type == "chapter"


def test_english_units_include_latest_episode():
    a, _ = make(dict([LIST_EN]))
    res = a.list_units("en", "en")
    assert [u.number for u in res.units] == ["1", "7", "39"]
    assert res.units[-1].title == "Episode 39: The Tavern"


def test_page_descriptor_lists_low_res_pages_in_order():
    a, http = make(dict([EP07]))
    d = a.page_descriptor("ar/ep07_The-Wish", ticket=Ticket(Priority.VIEW))
    assert d.count == 7 and d.quality == "orig"
    assert d.items[0] == "/0_sources/ep07_The-Wish/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E07P00.jpg"
    assert d.items[6].endswith("E07P06.jpg")
    assert PageDescriptor.from_json(d.to_json()) == d
    assert http.calls[0].priority == Priority.VIEW and http.calls[0].host_classes == ("site",)


def test_page_descriptor_newer_layout_has_all_thirteen_pages():
    a, _ = make(dict([EP39_EN]))
    d = a.page_descriptor("en/ep39_The-Tavern", ticket=Ticket(Priority.VIEW))
    assert d.count == 13 and d.items[12].endswith("E39P12.jpg")


def test_untranslated_episode_falls_back_to_english_and_is_refused():
    a, _ = make(dict([EP39_AR]))
    with pytest.raises(SourceError) as e:
        a.page_descriptor("ar/ep39_The-Tavern", ticket=Ticket(Priority.VIEW))
    assert e.value.code == "unavailable"


@pytest.mark.parametrize(
    "key", ["ar", "ar/../x", "ar/ep07", "xx/ep07_The-Wish", "ar/ep07_The-Wish/x", "ar/ep07_a?b"]
)
def test_bad_unit_keys(key: str):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.page_descriptor(key, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found" and not http.calls


def test_fetch_page_uses_images_class_and_referer():
    a, http = make({**dict([EP07]), ("GET", IMG): FakeResponse(body=b"\xff\xd8x", media_type="image/jpeg")})
    t = Ticket(Priority.VIEW)
    d = a.page_descriptor("ar/ep07_The-Wish", ticket=t)
    img = a.fetch_page("ar/ep07_The-Wish", d, 3, ticket=t)
    assert img.data == b"\xff\xd8x" and img.media_type == "image/jpeg"
    last = http.calls[-1]
    assert last.url == IMG and last.host_classes == ("images",)
    assert last.headers["Referer"] == f"{BASE}/ar/webcomic/ep07_The-Wish.html"


@pytest.mark.parametrize(
    "item",
    [
        "/cache/gfx_Pepper-and-Carrot_by-David-Revoy_E07_480x399px_89q_1.jpg",
        "https://evil.example/0_sources/ep07_The-Wish/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E07P01.jpg",
        "/0_sources/ep07_The-Wish/hi-res/ar_Pepper-and-Carrot_by-David-Revoy_E07P01.png",
        "/0_sources/ep08_x/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E07P01.jpg",
        "",
    ],
)
def test_fetch_page_refuses_other_hosts_and_paths(item: str):
    a, http = make()
    d = PageDescriptor("ar/ep07_The-Wish", "v", "orig", (item,), "now")
    with pytest.raises(SourceError):
        a.fetch_page("ar/ep07_The-Wish", d, 0, ticket=Ticket(Priority.VIEW))
    assert not http.calls
    with pytest.raises(SourceError) as e:
        a.fetch_page("ar/ep07_The-Wish", d, 5, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"


def test_fetch_cover_only_0_sources_on_the_host():
    cover = f"{BASE}/0_sources/ep01_Potion-of-Flight/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E01P00.jpg"
    a, http = make({("GET", cover): FakeResponse(body=b"\xff\xd8", media_type="image/jpeg")})
    assert a.fetch_cover(cover, ticket=Ticket(Priority.BACKGROUND)).data == b"\xff\xd8"
    assert http.calls[0].host_classes == ("images",)
    for bad in (f"{BASE}/cache/x_480x399px.jpg", "https://evil.example/0_sources/x.jpg", f"{BASE}/ar/"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(bad, ticket=Ticket(Priority.BACKGROUND))
        assert e.value.code == "forbidden_host"


def test_search_filters_listing_titles_locally():
    a, _ = make({**dict([LIST_AR]), **dict([LIST_EN])})
    r = a.search("pepper carrot", 1, languages=["ar", "en"])
    assert [i.source_key for i in r.items] == ["ar", "en"] and r.next_page is None
    r = a.search("tavern", 1, languages=["ar", "en"])
    assert [i.source_key for i in r.items] == ["en"]  # only English has the episode
    r = a.search("الأمنية", 1, languages=["ar"])
    assert [i.source_key for i in r.items] == ["ar"]
    assert a.search("zzz", 1, languages=["ar", "en"]).items == ()


def test_search_language_filter_and_page_two():
    a, http = make()
    assert a.search("pepper", 1, languages=["ja"]).items == ()
    assert a.search("pepper", 2, languages=["ar"]).items == ()
    assert not http.calls


def test_resolve_url():
    a, _ = make()
    ok = [
        f"{BASE}/ar/webcomic/ep07_The-Wish.html",
        f"{BASE}/ar/webcomic/ep07_The-Wish__hd.html",
        f"{BASE}/ar/webcomics/peppercarrot.html",
    ]
    assert [a.resolve_url(u) for u in ok] == ["ar", "ar", "ar"]
    assert a.resolve_url(f"{BASE}/en/webcomic/ep39_The-Tavern.html") == "en"
    for bad in (
        "http://www.peppercarrot.com/ar/webcomic/ep07_The-Wish.html",
        "https://evil.example/ar/webcomic/ep07_The-Wish.html",
        f"{BASE}/ja/webcomic/ep07_The-Wish.html",
        f"{BASE}/ar/artworks/artworks.html",
        f"{BASE}:8443/ar/webcomic/ep07_The-Wish.html",
        "not a url",
    ):
        assert a.resolve_url(bad) is None


def test_latest_is_one_work_per_track_arabic_first():
    a, http = make(dict([LIST_AR, LIST_EN]))
    res = a.latest(1)
    assert [i.source_key for i in res.items] == ["ar", "en"] and res.next_page is None
    assert res.items == a.search("pepper", 1, languages=["ar", "en"]).items  # the same fields as search
    assert res.items[0].cover_url == (
        f"{BASE}/0_sources/ep01_Potion-of-Flight/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E01P00.jpg"
    )
    assert [c.url for c in http.calls][:2] == [f"{BASE}/ar/webcomics/peppercarrot.html", LIST_EN[0][1]]
    assert {c.priority for c in http.calls} == {Priority.INTERACTIVE}


def test_latest_forwards_the_ticket_and_has_one_page():
    a, http = make(dict([LIST_AR, LIST_EN]))
    t = Ticket(Priority.BACKGROUND)
    a.latest(1, ticket=t)
    assert [c.ticket for c in http.calls] == [t, t]
    for page in (0, 2, defaults.LATEST_MAX_PAGE + 1):
        assert a.latest(page).items == ()
    assert len(http.calls) == 2


def test_book_file_is_a_capability_error():
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.book_file("ar/ep07_The-Wish")
    assert e.value.code == "capability"


def test_wide_cover_is_padded_to_the_shelf_shape():
    # live 2026-12-23: the 1200x287 header was cropped at both sides in the 2:3 shelf frame
    import io

    from PIL import Image

    cover = f"{BASE}/0_sources/ep01_Potion-of-Flight/low-res/ar_Pepper-and-Carrot_by-David-Revoy_E01P00.jpg"
    buf = io.BytesIO()
    Image.new("RGB", (1200, 287), (10, 120, 200)).save(buf, format="JPEG")
    a, _ = make({("GET", cover): FakeResponse(body=buf.getvalue(), media_type="image/jpeg")})
    img = a.fetch_cover(cover, ticket=Ticket(Priority.BACKGROUND))
    w, h = Image.open(io.BytesIO(img.data)).size
    assert (w, h) == (1200, 1800) and img.media_type == "image/jpeg"
