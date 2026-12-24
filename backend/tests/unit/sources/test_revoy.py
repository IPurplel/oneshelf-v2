"""David Revoy's comics other than Pepper&Carrot: CC BY / CC BY-SA posts only, one unit per post."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.revoy import RevoyAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "revoy"
BASE = "https://www.davidrevoy.com"
TAG = f"{BASE}/tag/webcomic"
IMG = f"{BASE}/data/images/blog/20262026-12-23_en_084_minifantasytheater.jpg"
MFT = "mini-fantasy-theater"
SHORT = "short-comics"
JPG = b"\xff\xd8-strip"

ROUTES = {
    ("GET", TAG): FakeResponse.from_file(FIX / "tag-webcomic-1.html"),
    ("GET", f"{TAG}/page2"): FakeResponse.from_file(FIX / "tag-webcomic-2.html"),
    ("GET", f"{BASE}/article1192/profit-strategy"): FakeResponse.from_file(FIX / "article-1192.html"),
    ("GET", f"{BASE}/article1106/change-ahead-moving-from-per-content-to-monthly-support"): (
        FakeResponse.from_file(FIX / "article-1106.html")
    ),
    ("GET", f"{BASE}/article117/l-heritage-en-couleur"): FakeResponse.from_file(FIX / "article-117.html"),
    ("GET", IMG): FakeResponse(body=JPG, media_type="image/jpeg"),
}


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def make(routes=None, clock=None) -> tuple[RevoyAdapter, FakeSourceHttp]:
    a = RevoyAdapter(clock=clock or Clock())
    http = FakeSourceHttp(ROUTES if routes is None else routes, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info_and_host_classes():
    a = RevoyAdapter()
    assert a.info.id == "revoy" and a.info.kinds == ("comic",) and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert "CC BY" in a.info.attribution and "David Revoy" in a.info.attribution
    assert {c.name: c.hosts for c in a.host_classes} == {"site": ("www.davidrevoy.com",)}


def test_unbound_is_unavailable_and_configure_rejects_settings():
    a = RevoyAdapter()
    assert a.status()[0] == "unavailable"
    with pytest.raises(SourceError) as e:
        a.list_units(MFT, "en")
    assert e.value.code == "unavailable"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_works_and_latest_need_no_request():
    a, http = make({})
    w = a.get_work(MFT)
    assert (w.title, w.creator, w.content_type, w.reading_direction) == (
        "MiniFantasyTheater",
        "David Revoy",
        "comic",
        "ltr",
    )
    assert w.cover_url == defaults.REVOY_MFT_COVER_URL
    assert a.get_work(SHORT).cover_url == defaults.REVOY_SHORT_COVER_URL
    assert [x.source_key for x in a.latest(1).items] == [MFT, SHORT]
    assert a.latest(2).items == () and not http.calls
    with pytest.raises(SourceError) as e:
        a.get_work("peppercarrot")
    assert e.value.code == "not_found"


def test_mft_units_are_the_tagged_strips_oldest_first():
    a, _ = make()
    res = a.list_units(MFT, "en")
    assert res.complete
    assert [u.title for u in res.units] == ["Morning routine", "Rogue Avian Intelligence", "Profit Strategy"]
    assert [u.number for u in res.units] == ["1", "2", "3"]
    assert res.units[-1].source_key == "article1192/profit-strategy"
    assert res.units[-1].published_at == "2026-12-23T00:00:00.000Z"
    assert a.list_units(MFT, "fr").units == ()


def test_short_comics_leave_out_pepper_and_carrot_and_sketches():
    a, _ = make()
    assert [u.title for u in a.list_units(SHORT, "en").units] == [
        "Trophy hunting",
        "L'héritage en couleur",
        "How my Firefox became a LibreWolf",
        "Change Ahead! Moving from per-content to monthly support.",
    ]  # no episodes, no Pepper&Carrot mini comics, no Halloween drawing


def test_posts_without_a_cc_by_or_by_sa_tag_are_left_out():
    page = (FIX / "tag-webcomic-2.html").read_text(encoding="utf-8")
    page = page.replace('/tag/cc-by" title="cc-by"', '/tag/cc-by-nd-nc" title="cc-by-nd-nc"')
    routes = ROUTES | {("GET", f"{TAG}/page2"): FakeResponse(body=page.encode(), media_type="text/html")}
    a, _ = make(routes)
    assert [u.title for u in a.list_units(SHORT, "en").units] == [
        "How my Firefox became a LibreWolf",
        "Change Ahead! Moving from per-content to monthly support.",
    ]


def test_index_is_read_once_then_again_after_its_ttl():
    clock = Clock()
    a, http = make(clock=clock)
    a.list_units(MFT, "en")
    a.list_units(SHORT, "en")
    assert len(http.calls) == 2
    clock.now = defaults.REVOY_INDEX_TTL_S + 1
    a.list_units(MFT, "en")
    assert len(http.calls) == 4


def test_a_listing_with_no_comics_is_a_parse_error():
    a, _ = make({("GET", TAG): FakeResponse(body=b"<html></html>", media_type="text/html")})
    with pytest.raises(SourceError) as e:
        a.list_units(MFT, "en")
    assert e.value.code == "parse_error"


def test_search_matches_work_or_post_titles_in_english_only():
    a, _ = make()
    assert [x.source_key for x in a.search("revoy", 1, languages=["en"]).items] == [MFT, SHORT]
    assert [x.source_key for x in a.search("trophy", 1, languages=["en"]).items] == [SHORT]
    assert [x.source_key for x in a.search("minifantasy", 1, languages=["en"]).items] == [MFT]
    assert a.search("trophy", 1, languages=["ar"]).items == ()
    assert a.search("episode", 1, languages=["en"]).items == ()


def test_resolve_url():
    a, _ = make({})
    assert a.resolve_url(f"{BASE}/tag/minifantasytheater") == MFT
    assert a.resolve_url(f"{BASE}/categorie2/webcomics") == SHORT
    assert a.resolve_url(f"{BASE}/article9/unknown") is None
    assert a.resolve_url("https://example.org/tag/minifantasytheater") is None


def test_pages_are_the_full_images_of_the_post():
    a, http = make()
    desc = a.page_descriptor("article1192/profit-strategy", ticket=view())
    assert desc.items == ("/data/images/blog/20262026-12-23_en_084_minifantasytheater.jpg",)
    got = a.fetch_page("article1192/profit-strategy", desc, 0, ticket=view())
    assert got.data == JPG
    assert not any("plxthumbnailer" in str(c) for c in http.calls)  # robots.txt disallows it
    assert len(a.page_descriptor("article117/l-heritage-en-couleur", ticket=view()).items) == 10
    change = a.page_descriptor(
        "article1106/change-ahead-moving-from-per-content-to-monthly-support", ticket=view()
    )
    assert len(change.items) == 3


@pytest.mark.parametrize("licence", ["by-nc/4.0/", "by-nc-nd/4.0/", "by-nd/4.0/"])
def test_a_post_that_is_not_cc_by_or_by_sa_is_refused(licence):
    page = (FIX / "article-1192.html").read_text(encoding="utf-8").replace("by-sa/4.0/", licence)
    url = f"{BASE}/article1192/profit-strategy"
    a, _ = make({("GET", url): FakeResponse(body=page.encode(), media_type="text/html")})
    with pytest.raises(SourceError) as e:
        a.page_descriptor("article1192/profit-strategy", ticket=view())
    assert e.value.code == "unavailable"


@pytest.mark.parametrize("key", ["article1192", "../x", "article1/a/b", "article1/show", "article1/a?b"])
def test_bad_unit_keys_and_foreign_items_are_refused(key):
    a, http = make({})
    with pytest.raises(SourceError) as e:
        a.page_descriptor(key, ticket=view())
    assert e.value.code == "not_found" and not http.calls
    bad = PageDescriptor("article1/a", "v", "orig", ("/etc/x.jpg",), "2026-12-24T00:00:00.000Z")
    with pytest.raises(SourceError) as e:
        a.fetch_page("article1/a", bad, 0, ticket=view())
    assert e.value.code == "forbidden_host"


def test_cover_is_padded_and_only_from_the_image_folder():
    out = io.BytesIO()
    Image.new("RGB", (600, 200), "white").save(out, format="JPEG")
    a, _ = make({("GET", IMG): FakeResponse(body=out.getvalue(), media_type="image/jpeg")})
    got = a.fetch_cover(IMG, ticket=view())
    with Image.open(io.BytesIO(got.data)) as img:
        assert img.height > 200
    for url in (f"{BASE}/plugins/vignette/plxthumbnailer.php?src=x.jpg", "https://example.org/a.jpg"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(url, ticket=view())
        assert e.value.code == "forbidden_host"


@pytest.mark.parametrize("failure", ["tls", "connect", "refused"])
def test_status_names_the_transport_failure(failure):
    a, http = make({})
    http.fail(TAG, failure)
    with pytest.raises(SourceError):
        a.list_units(MFT, "en")
    assert a.status() == ("unavailable", failure)


def test_a_tall_strip_cover_is_its_top_in_the_shelf_shape():
    strip = Image.new("RGB", (640, 3084), "white")
    strip.paste((200, 0, 0), (0, 0, 640, 960))
    strip.paste((0, 0, 200), (0, 960, 640, 3084))
    out = io.BytesIO()
    strip.save(out, format="PNG")
    a, _ = make({("GET", IMG): FakeResponse(body=out.getvalue(), media_type="image/png")})
    got = a.fetch_cover(IMG, ticket=view())
    with Image.open(io.BytesIO(got.data)) as img:
        assert img.size == (640, 960) and got.media_type == "image/png"
        rgb = img.convert("RGB")
        assert rgb.getpixel((320, 0)) == (200, 0, 0) and rgb.getpixel((320, 959)) == (200, 0, 0)


def test_no_book_files():
    a, _ = make({})
    with pytest.raises(SourceError) as e:
        a.book_file("article1/a")
    assert e.value.code == "capability"
