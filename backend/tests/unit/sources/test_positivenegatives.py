"""PositiveNegatives: a checked list of comics, pages read from each story page (fixtures trimmed from the site)."""

from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.positivenegatives import PositiveNegativesAdapter
from oneshelf.sources.positivenegatives_works import WORKS
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "positivenegatives"
BASE = "https://positivenegatives.org"
UP = "/wp-content/uploads"


def page(path: str, fixture: str) -> tuple[tuple[str, str], FakeResponse]:
    return ("GET", f"{BASE}/story/{path}/"), FakeResponse.from_file(FIX / fixture, "text/html")


def make(*routes: tuple[tuple[str, str], FakeResponse]) -> tuple[PositiveNegativesAdapter, FakeSourceHttp]:
    a = PositiveNegativesAdapter()
    http = FakeSourceHttp(dict(routes), classes=a.host_classes)
    a.bind_http(http)
    return a, http


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info() -> None:
    a, _ = make()
    assert a.info.id == "positivenegatives" and a.info.kinds == ("comic",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert "CC BY-NC-ND 4.0" in a.info.attribution
    assert a.info.languages is not None and a.info.languages[0] == "ar"
    assert set(a.info.languages) == {w.language for w in WORKS}


def test_the_list_is_consistent() -> None:
    assert len({w.key for w in WORKS}) == len(WORKS)
    assert all(w.chapters and len({p for _, p in w.chapters}) == len(w.chapters) for w in WORKS)
    paths = [p for w in WORKS for _, p in w.chapters]
    assert len(set(paths)) == len(paths)
    assert not any(p.startswith(("hooked", "amnesty")) for p in paths)  # other rights holders


def test_search_offers_each_language_edition_as_its_own_work() -> None:
    a, http = make()
    r = a.search("almaz", 1, languages=["ar", "en", "fr"])
    assert [i.source_key for i in r.items] == ["almaz-ar", "almaz-en", "almaz-fr"] and r.next_page is None
    assert r.items[0].title == "Almaz (العربية)" and r.items[0].languages == ("ar",)
    assert [i.source_key for i in a.search("ALMAZ", 1, languages=["fr"]).items] == ["almaz-fr"]
    assert a.search("almaz", 1, languages=["ja"]).items == ()
    assert a.search("zzz", 1, languages=["en"]).items == ()
    assert not http.calls


def test_latest_is_newest_first_in_pages() -> None:
    a, _ = make()
    first = a.latest(1)
    assert len(first.items) == 20 and first.next_page == 2
    last = a.latest(3)
    assert last.items and last.next_page is None
    by_key = {w.key: w.published for w in WORKS}
    keys = [i.source_key for p in (1, 2, 3) for i in a.latest(p).items]
    assert len(keys) == len(WORKS)
    assert [by_key[k] for k in keys] == sorted(by_key.values(), reverse=True)


def test_work_and_units() -> None:
    a, _ = make()
    w = a.get_work("a-perilous-journey-en")
    assert w.title == "A Perilous Journey (English)" and w.creator == "PositiveNegatives"
    assert w.content_type == "comic" and w.reading_direction == "ltr"
    assert w.source_url == f"{BASE}/story/a-perilous-journey/"
    assert a.get_work("almaz-ar").reading_direction == "rtl"
    res = a.list_units("a-perilous-journey-en", "en")
    assert res.complete and [u.title for u in res.units] == ["Hasko", "Khalid", "Mohammad"]
    assert [u.number for u in res.units] == ["1", "2", "3"]
    assert res.units[1].source_key == "a-perilous-journey/a-perilous-journey-comics/khalid"
    assert a.list_units("almaz-ar", "en").units == ()
    with pytest.raises(SourceError) as e:
        a.get_work("nope")
    assert e.value.code == "not_found"


def test_pages_of_a_carousel_story() -> None:
    a, http = make(page("meet-the-somalis/zein", "carousel-zein.html"))
    d = a.page_descriptor("meet-the-somalis/zein", ticket=view())
    assert d.items == tuple(f"{UP}/2015/04/Somalis_Zein_Finals_{n}.jpg" for n in (1, 2, 3))
    assert PageDescriptor.from_json(d.to_json()) == d
    assert http.calls[0].priority == Priority.VIEW and http.calls[0].host_classes == ("site",)


def test_gallery_pages_are_the_uploaded_pictures_not_the_thumbnails() -> None:
    a, _ = make(
        page("into-our-own-hands/comic", "gallery-thumbs-nora.html"),
        page("almaz/translations/french", "gallery-sized-almaz-fr.html"),
    )
    nora = a.page_descriptor("into-our-own-hands/comic", ticket=view())
    assert nora.items == tuple(f"{UP}/2018/03/NoraP0{n}.jpg" for n in (1, 2, 3))
    fr = a.page_descriptor("almaz/translations/french", ticket=view())
    assert fr.items[0] == f"{UP}/2017/03/Almaz_00-b-JPEG.jpg" and fr.count == 3


def test_a_page_without_pictures_is_unavailable() -> None:
    url = ("GET", f"{BASE}/story/abike/comic/")
    a, _ = make((url, FakeResponse(body=b"<html><img src='/wp-content/uploads/x.png'></html>")))
    with pytest.raises(SourceError) as e:
        a.page_descriptor("abike/comic", ticket=view())
    assert e.value.code == "unavailable"


@pytest.mark.parametrize("key", ["", "abike", "hooked-2/hooked-comic", "../wp-admin", "abike/comic/"])
def test_only_listed_chapters_are_fetched(key: str) -> None:
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.page_descriptor(key, ticket=view())
    assert e.value.code == "not_found" and not http.calls


def test_fetch_page_returns_the_file_as_it_is() -> None:
    img = f"{BASE}{UP}/2015/04/Somalis_Zein_Finals_2.jpg"
    a, http = make(
        page("meet-the-somalis/zein", "carousel-zein.html"),
        (("GET", img), FakeResponse(body=b"\xff\xd8x", media_type="image/jpeg")),
    )
    t = view()
    d = a.page_descriptor("meet-the-somalis/zein", ticket=t)
    got = a.fetch_page("meet-the-somalis/zein", d, 1, ticket=t)
    assert got.data == b"\xff\xd8x" and got.media_type == "image/jpeg"
    assert http.calls[-1].host_classes == ("images",) and http.calls[-1].ticket is t
    assert http.calls[-1].headers["Referer"] == f"{BASE}/story/meet-the-somalis/zein/"
    with pytest.raises(SourceError) as e:
        a.fetch_page("meet-the-somalis/zein", d, 3, ticket=t)
    assert e.value.code == "not_found"


@pytest.mark.parametrize(
    "item",
    ["https://evil.example/wp-content/uploads/a.jpg", "/wp-admin/a.jpg", f"{UP}/../../a.jpg?x", ""],
)
def test_fetch_page_refuses_other_paths(item: str) -> None:
    a, http = make()
    d = PageDescriptor("abike/comic", "v", "orig", (item,), "now")
    with pytest.raises(SourceError):
        a.fetch_page("abike/comic", d, 0, ticket=view())
    assert not http.calls


def test_cover_is_a_page_picture_and_keeps_the_ticket() -> None:
    a, _ = make()
    url = a.get_work("almaz-en").cover_url
    assert url is not None and url.startswith(f"{BASE}{UP}/")
    a, http = make((("GET", url), FakeResponse(body=b"\xff\xd8", media_type="image/jpeg")))
    t = Ticket(Priority.BACKGROUND)
    assert a.fetch_cover(url, ticket=t).data == b"\xff\xd8"
    assert http.calls[0].ticket is t and http.calls[0].host_classes == ("images",)
    for bad in ("https://evil.example/wp-content/uploads/a.jpg", f"{BASE}/about/"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(bad, ticket=t)
        assert e.value.code == "forbidden_host"


def test_resolve_url() -> None:
    a, _ = make()
    assert a.resolve_url(f"{BASE}/story/almaz/") == "almaz-en"
    assert a.resolve_url(f"{BASE}/story/almaz/translations/arabic/") == "almaz-ar"
    assert a.resolve_url(f"{BASE}/story/meet-the-somalis/zein") == "meet-the-somalis-en"
    for bad in (
        "http://positivenegatives.org/story/almaz/",
        "https://evil.example/story/almaz/",
        f"{BASE}/about/",
        f"{BASE}/story/hooked-2/",
    ):
        assert a.resolve_url(bad) is None
