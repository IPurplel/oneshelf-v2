from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.grisebouille import GriseBouilleAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "grisebouille"
BASE = "https://grisebouille.net"
HTML = "text/html; charset=UTF-8"


def page(path: str, fixture: str) -> tuple[tuple[str, str], FakeResponse]:
    return ("GET", BASE + path), FakeResponse.from_file(FIX / fixture, media_type=HTML)


SERIES_FR = page("/series/", "series.html")
SERIES_EN = page("/en/series/", "en-series.html")
TRIP = page("/serie/comic-trip/", "serie-comic-trip.html")
PANELS_EN = page("/en/serie/frying-panels/", "en-serie-frying-panels.html")
POST = page("/pinocchiogpt/", "post-pinocchiogpt.html")
POST_EN = page("/en/pinocchiogpt/", "post-en-pinocchiogpt.html")
PILOT = page("/s01e01/", "post-s01e01.html")
LOVE = page("/jaime-le-logiciel-libre/", "post-jaime-le-logiciel-libre.html")


def make(*routes) -> tuple[GriseBouilleAdapter, FakeSourceHttp]:
    a = GriseBouilleAdapter()
    http = FakeSourceHttp(dict(routes), classes=a.host_classes)
    a.bind_http(http)
    return a, http


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info_and_host_classes():
    a = GriseBouilleAdapter()
    assert a.info.id == "grisebouille" and a.info.kinds == ("comic",)
    assert a.info.languages == ("fr", "en")
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert "CC BY-SA 4.0" in a.info.attribution and "Gee" in a.info.attribution
    assert [c.name for c in a.host_classes] == ["site"]
    assert a.host_classes[0].hosts == ("grisebouille.net",)


def test_unbound_is_unavailable_and_configure_rejects_settings():
    a = GriseBouilleAdapter()
    with pytest.raises(SourceError) as e:
        a.get_work("comic-trip")
    assert e.value.code == "unavailable"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_search_offers_only_comic_series():
    a, _ = make(SERIES_FR)
    r = a.search("", 1, languages=["fr"])
    assert [i.source_key for i in r.items] == ["cases-noisette", "la-fourche", "comic-trip", "superflu"]
    assert r.next_page is None  # quoi-de-neuf is a news series, not a comic
    trip = r.items[2]
    assert trip.title == "Comic trip" and trip.creator == "Gee" and trip.content_type == "comic"
    assert trip.description.startswith("Des bandes-dessinées de fiction absurde")
    assert trip.cover_url == f"{BASE}/content/img/logo-comic-trip.png"
    assert trip.source_url == f"{BASE}/serie/comic-trip/"
    assert trip.languages == ("fr", "en") and r.items[1].languages == ("fr",)


def test_search_in_english_uses_english_names_and_skips_french_only_series():
    a, _ = make(SERIES_EN)
    r = a.search("frying", 1, languages=["en"])
    assert [(i.source_key, i.title) for i in r.items] == [("cases-noisette", "Frying Panels")]
    assert r.items[0].source_url == f"{BASE}/en/serie/frying-panels/"
    assert [i.source_key for i in a.search("", 1, languages=["en"]).items] == [
        "cases-noisette",
        "comic-trip",
        "superflu",
    ]


def test_search_matches_french_text_and_other_language_name():
    a, _ = make(SERIES_FR, SERIES_EN)
    assert [i.source_key for i in a.search("satire", 1, languages=["fr", "en"]).items] == ["la-fourche"]
    r = a.search("superfluous", 1, languages=["fr", "en"])
    assert [(i.source_key, i.title) for i in r.items] == [("superflu", "Superflu")]
    assert "Superfluous" in r.items[0].alt_titles


def test_search_other_language_or_page_two_makes_no_call():
    a, http = make()
    assert a.search("", 1, languages=["ar"]).items == ()
    assert a.search("", 2, languages=["fr"]).items == ()
    assert not http.calls


def test_get_work():
    a, http = make(SERIES_FR)
    w = a.get_work("comic-trip")
    assert w.title == "Comic trip" and w.reading_direction == "ltr" and w.original_language == "fr"
    assert w.source_key == "comic-trip" and w.languages == ("fr", "en")
    assert [c.host_classes for c in http.calls] == [("site",)]


@pytest.mark.parametrize("key", ["quoi-de-neuf", "nope", "../x", "fr/comic-trip"])
def test_get_work_rejects_unknown_series(key: str):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.get_work(key)
    assert e.value.code == "not_found" and not http.calls


def test_units_are_in_reading_order():
    a, _ = make(TRIP)
    res = a.list_units("comic-trip", "fr")
    assert res.complete and [u.number for u in res.units] == ["1", "2", "3", "57", "58", "59"]
    first = res.units[0]
    assert first.source_key == "fr/balai-magique" and first.title == "Balai magique"
    assert first.published_at == "2015-02-09T00:00:00.000Z" and first.availability == "available"


def test_english_units():
    a, _ = make(PANELS_EN)
    res = a.list_units("cases-noisette", "en")
    assert res.units[-1].source_key == "en/pinocchiogpt" and res.units[-1].number == "19"


def test_units_for_missing_translation_are_empty():
    a, http = make()
    assert a.list_units("la-fourche", "en").units == ()
    assert a.list_units("comic-trip", "ar").units == ()
    assert not http.calls


def test_listing_without_episodes_is_a_parse_error():
    a, _ = make((("GET", f"{BASE}/serie/comic-trip/"), FakeResponse(body=b"<main></main>", media_type=HTML)))
    with pytest.raises(SourceError) as e:
        a.list_units("comic-trip", "fr")
    assert e.value.code == "parse_error"


def test_page_descriptor_lists_comic_images_in_order():
    a, http = make(POST)
    d = a.page_descriptor("fr/pinocchiogpt", ticket=view())
    assert d.quality == "orig"
    assert d.items == tuple(f"/pinocchiogpt/cn_019_0{i}.png" for i in range(1, 7))
    assert PageDescriptor.from_json(d.to_json()) == d
    assert http.calls[0].priority == Priority.VIEW


def test_english_post_images():
    a, _ = make(POST_EN)
    d = a.page_descriptor("en/pinocchiogpt", ticket=view())
    assert d.items[0] == "/en/pinocchiogpt/fp_019_01.png" and d.count == 6


def test_external_banner_is_not_a_page():
    a, _ = make(LOVE)
    d = a.page_descriptor("fr/jaime-le-logiciel-libre", ticket=view())
    assert d.count == 8 and all(i.startswith("/jaime-le-logiciel-libre/") for i in d.items)


def test_file_name_with_spaces_is_quoted_when_fetched():
    url = f"{BASE}/s01e01/s01e01%20-%20Pilote.png"
    a, http = make(PILOT, (("GET", url), FakeResponse(body=b"\x89PNG", media_type="image/png")))
    t = view()
    d = a.page_descriptor("fr/s01e01", ticket=t)
    assert d.items == ("/s01e01/s01e01 - Pilote.png",)
    img = a.fetch_page("fr/s01e01", d, 0, ticket=t)
    assert img.media_type == "image/png"
    assert http.calls[-1].url == url and http.calls[-1].headers["Referer"] == f"{BASE}/s01e01/"


def test_post_without_images_is_unavailable():
    a, _ = make((("GET", f"{BASE}/vide/"), FakeResponse(body=b"<main><p>x</p></main>", media_type=HTML)))
    with pytest.raises(SourceError) as e:
        a.page_descriptor("fr/vide", ticket=view())
    assert e.value.code == "unavailable"


@pytest.mark.parametrize(
    "key", ["pinocchiogpt", "de/pinocchiogpt", "fr/..", "fr/a/b", "fr/a?b", "fr/en", "fr/"]
)
def test_bad_unit_keys(key: str):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.page_descriptor(key, ticket=view())
    assert e.value.code == "not_found" and not http.calls


@pytest.mark.parametrize(
    "item",
    [
        "/content/img/logo-superflu.png",
        "https://evil.example/pinocchiogpt/a.png",
        "//evil.example/pinocchiogpt/a.png",
        "/autre/a.png",
        "/en/pinocchiogpt/a.png",
        "/pinocchiogpt/../a.png",
        "/pinocchiogpt/a.html",
        "",
    ],
)
def test_fetch_page_refuses_other_hosts_and_paths(item: str):
    a, http = make()
    d = PageDescriptor("fr/pinocchiogpt", "v", "orig", (item,), "now")
    with pytest.raises(SourceError):
        a.fetch_page("fr/pinocchiogpt", d, 0, ticket=view())
    assert not http.calls
    with pytest.raises(SourceError) as e:
        a.fetch_page("fr/pinocchiogpt", d, 5, ticket=view())
    assert e.value.code == "not_found"


def _png(w: int, h: int) -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), (240, 240, 240)).save(buf, format="PNG")
    return buf.getvalue()


def test_fetch_cover_only_series_logos():
    cover = f"{BASE}/content/img/logo-comic-trip.png"
    tall = _png(200, 300)
    a, http = make((("GET", cover), FakeResponse(body=tall, media_type="image/png")))
    assert a.fetch_cover(cover, ticket=Ticket(Priority.BACKGROUND)).data == tall
    for bad in (f"{BASE}/content/css/style.css", "https://evil.example/content/img/logo-x.png", f"{BASE}/"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(bad, ticket=Ticket(Priority.BACKGROUND))
        assert e.value.code == "forbidden_host"
    assert len(http.calls) == 1


def test_resolve_url():
    a, _ = make()
    assert a.resolve_url(f"{BASE}/serie/comic-trip") == "comic-trip"
    assert a.resolve_url(f"{BASE}/serie/comic-trip/") == "comic-trip"
    assert a.resolve_url(f"{BASE}/en/serie/frying-panels/") == "cases-noisette"
    for bad in (
        "http://grisebouille.net/serie/comic-trip",
        "https://evil.example/serie/comic-trip",
        f"{BASE}:8443/serie/comic-trip",
        f"{BASE}/serie/quoi-de-neuf",
        f"{BASE}/pinocchiogpt/",
        "not a url",
    ):
        assert a.resolve_url(bad) is None


def test_series_table_matches_the_comic_series():
    assert defaults.GRISEBOUILLE_SERIES["cases-noisette"] == "frying-panels"
    assert "quoi-de-neuf" not in defaults.GRISEBOUILLE_SERIES


def test_book_file_is_a_capability_error():
    a, _ = make()
    for fn in (lambda: a.book_file("fr/pinocchiogpt"),):
        with pytest.raises(SourceError) as e:
            fn()
        assert e.value.code == "capability"


def test_wide_logo_cover_is_padded_to_the_shelf_shape():
    # live 2026-12-23: the 330x84 series banner was cropped in the 2:3 shelf frame
    import io

    from PIL import Image

    cover = f"{BASE}/content/img/logo-comic-trip.png"
    a, _ = make((("GET", cover), FakeResponse(body=_png(330, 84), media_type="image/png")))
    img = a.fetch_cover(cover, ticket=Ticket(Priority.BACKGROUND))
    assert Image.open(io.BytesIO(img.data)).size == (330, 495) and img.media_type == "image/png"


FEED = ("GET", BASE + "/feed.rss"), FakeResponse.from_file(FIX / "feed.rss", media_type="application/rss+xml")


def test_latest_maps_the_newest_posts_to_their_comic_series_in_one_request():
    a, http = make(FEED)
    r = a.latest(1)
    # newest first, one row per series; "Commandes" (another licence) is not a comic series here
    assert [i.source_key for i in r.items] == [
        "depeches-melba",
        "cases-noisette",
        "tu-sais-quoi",
        "chez-les-grecs",
    ]
    assert r.next_page is None
    assert [c.url for c in http.calls] == [BASE + "/feed.rss"]
    assert http.calls[0].priority == Priority.INTERACTIVE
    melba = r.items[0]
    assert melba.title == "Dépêches Melba" and r.items[2].title == "Tu sais quoi ?"
    assert melba.cover_url == f"{BASE}/content/img/logo-depeches-melba.png"
    assert melba.source_url == f"{BASE}/serie/depeches-melba/"
    assert melba.languages == ("fr", "en") and r.items[3].languages == ("fr",)
    assert melba.content_type == "comic" and melba.creator == "Gee"


def test_latest_has_one_page():
    a, http = make(FEED)
    assert a.latest(2).items == ()
    assert http.calls == []


@pytest.mark.parametrize(
    "body",
    [
        "<html><body>no</body></html>",
        "not xml",
        '<!DOCTYPE rss [<!ENTITY a "b">]><rss><channel><item><title>&a;</title></item></channel></rss>',
    ],
)
def test_latest_refuses_what_is_not_the_feed(body):
    a, _ = make(
        (("GET", BASE + "/feed.rss"), FakeResponse(body=body.encode(), media_type="application/rss+xml"))
    )
    with pytest.raises(SourceError) as e:
        a.latest(1)
    assert e.value.code == "parse_error"
