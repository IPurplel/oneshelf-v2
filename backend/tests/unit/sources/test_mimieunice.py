from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.mimieunice import MimiEuniceAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "mimieunice"
BASE = "https://mimiandeunice.com"
UP = f"{BASE}/wp-content/uploads"
SITEMAP = (
    ("GET", f"{BASE}/wp-sitemap-posts-post-1.xml"),
    FakeResponse.from_file(FIX / "wp-sitemap-posts-post-1.xml", media_type="application/xml"),
)


def posts_url(after: str, before: str, offset: int = 0) -> str:
    return (
        f"{BASE}/wp-json/wp/v2/posts?per_page=100&offset={offset}&orderby=date&order=asc"
        f"&after={after}&before={before}&_fields=content"
    )


JUL = posts_url("2010-06-30T23:59:59", "2010-08-01T00:00:00")
NOV = posts_url("2018-10-31T23:59:59", "2018-12-01T00:00:00")


def month(url: str, fixture: str) -> tuple[tuple[str, str], FakeResponse]:
    return ("GET", url), FakeResponse.from_file(FIX / fixture)


def make(*routes) -> tuple[MimiEuniceAdapter, FakeSourceHttp]:
    a = MimiEuniceAdapter()
    http = FakeSourceHttp(dict(routes), classes=a.host_classes)
    a.bind_http(http)
    return a, http


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info_and_host_classes():
    a = MimiEuniceAdapter()
    assert a.info.id == "mimieunice" and a.info.kinds == ("comic",) and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert "Nina Paley" in a.info.attribution and "CC BY-SA 3.0" in a.info.attribution
    assert [c.name for c in a.host_classes] == ["site"]
    assert a.host_classes[0].hosts == ("mimiandeunice.com",)


@pytest.mark.parametrize("query", ["", "mimi", "Eunice", "nina paley", "Mimi and Eunice"])
def test_search_finds_the_one_work_without_a_request(query):
    a, http = make()
    r = a.search(query, 1, languages=["en"])
    assert [(i.source_key, i.title, i.creator) for i in r.items] == [
        ("mimi-eunice", "Mimi & Eunice", "Nina Paley")
    ]
    assert r.next_page is None and not http.calls


def test_search_misses_other_words_pages_and_languages():
    a, _ = make()
    assert not a.search("batman", 1, languages=["en"]).items
    assert not a.search("mimi", 2, languages=["en"]).items
    assert not a.search("mimi", 1, languages=["ar"]).items


def test_latest_is_the_work_on_page_one():
    a, http = make()
    assert [i.source_key for i in a.latest(1).items] == ["mimi-eunice"]
    assert not a.latest(2).items and not http.calls


def test_work_and_unknown_key():
    a, _ = make()
    w = a.get_work("mimi-eunice")
    assert w.reading_direction == "ltr" and w.original_language == "en"
    with pytest.raises(SourceError) as e:
        a.get_work("other")
    assert e.value.code == "not_found"


def test_units_are_the_months_of_the_sitemap_oldest_first():
    a, http = make(SITEMAP)
    r = a.list_units("mimi-eunice", "en")
    assert r.complete and len(http.calls) == 1
    assert [(u.source_key, u.title, u.number) for u in r.units] == [
        ("2010-07", "July 2010", "1"),
        ("2010-08", "August 2010", "2"),
        ("2018-11", "November 2018", "3"),
        ("2019-09", "September 2019", "4"),
    ]
    assert r.units[0].published_at == "2010-07-26T00:00:00.000Z"
    assert not a.list_units("mimi-eunice", "fr").units


@pytest.mark.parametrize("body", [b"not xml", b"<urlset/>"])
def test_unreadable_sitemap_is_a_parse_error(body):
    a, _ = make((SITEMAP[0], FakeResponse(body=body, media_type="application/xml")))
    with pytest.raises(SourceError) as e:
        a.list_units("mimi-eunice", "en")
    assert e.value.code == "parse_error"


def test_pages_are_the_full_size_files_without_the_navigation_help():
    a, _ = make(month(JUL, "posts-2010-07.json"))
    d = a.page_descriptor("2010-07", ticket=view())
    assert [i.rsplit("/", 1)[1] for i in d.items] == [
        "MimiJumping.gif",
        "EuniceWalking.gif",
        "MimiEunice_01.png",
        "MimiEunice_02.png",
    ]


def test_a_post_that_repeats_earlier_strips_adds_each_once():
    a, _ = make(month(NOV, "posts-2018-11.json"))
    d = a.page_descriptor("2018-11", ticket=view())
    assert [i.rsplit("/", 1)[1] for i in d.items] == [
        "001_Mimi-Comes-Out.png",
        "002_Jenndra-Identitty.png",
        "003_Ally-640x199.png",
    ]


def test_images_from_other_hosts_are_left_out():
    body = [{"content": {"rendered": f'<img src="http://i.imgur.com/a.png"><img src="{UP}/2011/08/b.png">'}}]
    url = posts_url("2011-07-31T23:59:59", "2011-09-01T00:00:00")
    a, _ = make((("GET", url), FakeResponse.json(body)))
    assert a.page_descriptor("2011-08", ticket=view()).items == ("/wp-content/uploads/2011/08/b.png",)


def test_a_month_with_more_than_a_hundred_posts_is_read_in_two_requests():
    first = [{"content": {"rendered": f'<img src="{UP}/2010/12/{i}.png">'}} for i in range(100)]
    second = [{"content": {"rendered": f'<img src="{UP}/2010/12/last.png">'}}]
    urls = [posts_url("2010-11-30T23:59:59", "2011-01-01T00:00:00", o) for o in (0, 100)]
    a, http = make(
        (("GET", urls[0]), FakeResponse.json(first)), (("GET", urls[1]), FakeResponse.json(second))
    )
    assert a.page_descriptor("2010-12", ticket=view()).count == 101
    assert [c.url for c in http.calls] == urls


def test_empty_month_bad_answer_and_bad_unit():
    a, _ = make((("GET", JUL), FakeResponse.json([])), (("GET", NOV), FakeResponse.json({"code": "x"})))
    for unit, code in (
        ("2010-07", "not_found"),
        ("2018-11", "parse_error"),
        ("2010-13", "not_found"),
        ("x", "not_found"),
    ):
        with pytest.raises(SourceError) as e:
            a.page_descriptor(unit, ticket=view())
        assert e.value.code == code, unit


def test_fetch_page_gets_only_upload_files():
    path = "/wp-content/uploads/2010/07/MimiEunice_01.png"
    a, http = make((("GET", BASE + path), FakeResponse(body=b"png", media_type="image/png")))
    d = PageDescriptor("2010-07", "v", "orig", (path, "/wp-admin/x.png"), "2026-01-01T00:00:00.000Z")
    assert a.fetch_page("2010-07", d, 0, ticket=view()).data == b"png"
    assert http.calls[0].priority == Priority.VIEW
    for index, code in ((1, "forbidden_host"), (2, "not_found")):
        with pytest.raises(SourceError) as e:
            a.fetch_page("2010-07", d, index, ticket=view())
        assert e.value.code == code


def test_cover_is_padded_and_passes_the_ticket_and_refuses_other_urls():
    from io import BytesIO

    from PIL import Image

    from oneshelf.settings import defaults

    buf = BytesIO()
    Image.new("RGB", (640, 199)).save(buf, "PNG")
    a, http = make(
        (("GET", defaults.MIMIEUNICE_COVER_URL), FakeResponse(body=buf.getvalue(), media_type="image/png"))
    )
    t = view()
    img = a.fetch_cover(defaults.MIMIEUNICE_COVER_URL, ticket=t)
    assert Image.open(BytesIO(img.data)).height > 199 and http.calls[0].ticket is t
    with pytest.raises(SourceError) as e:
        a.fetch_cover("https://evil.example/wp-content/uploads/2010/07/a.png", ticket=t)
    assert e.value.code == "forbidden_host"


@pytest.mark.parametrize(
    ("url", "key"),
    [
        (f"{BASE}/", "mimi-eunice"),
        (f"{BASE}/2010/07/26/feelings/", "mimi-eunice"),
        (f"{BASE}/about/", "mimi-eunice"),
        (f"{BASE}/wp-admin/", None),
        ("http://mimiandeunice.com/", None),
        ("https://evil.example/", None),
    ],
)
def test_resolve_url(url, key):
    assert MimiEuniceAdapter().resolve_url(url) == key
