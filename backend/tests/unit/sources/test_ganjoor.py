from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.ganjoor import GanjoorAdapter
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "ganjoor"
BASE = "https://api.ganjoor.net"
API = f"{BASE}/api/ganjoor"
POETS = f"{API}/poets"
BOOKS = f"{API}/book-catalog"
_QUIET = (
    "catInfo=false&catPoems=false&rhymes=false&recitations=false&images=false&songs=false"
    "&comments=false&verseDetails=false&navigation=false&relatedpoems=false"
)


def meta_url(cat: int) -> str:
    return f"{API}/cat/{cat}?poems=false"


def full_url(cat: int) -> str:
    return f"{API}/cat/{cat}?poems=true&mainSections=true"


def poem_url(poem: int) -> str:
    return f"{API}/poem/{poem}?{_QUIET}"


def load(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def tree_url(poet: int) -> str:
    return f"{API}/search-category-tree/{poet}"


def search_url(poet: int, cat: int, page: int = 1) -> str:
    size = defaults.GANJOOR_BULK_PAGE_SIZE
    return f"{API}/poems/search?term=%D8%A7&poetId={poet}&catId={cat}&PageNumber={page}&PageSize={size}"


def routes() -> dict[tuple[str, str], FakeResponse]:
    r = {
        ("GET", POETS): FakeResponse.from_file(FIX / "poets.json"),
        ("GET", BOOKS): FakeResponse.from_file(FIX / "book-catalog.json"),
        ("GET", meta_url(9)): FakeResponse.from_file(FIX / "cat-9.json"),
    }
    for cat in (9, 24, 25, 1665, 1666):
        r[("GET", full_url(cat))] = FakeResponse.from_file(FIX / f"cat-{cat}.json")
    for poem in (41293, 41294, 41295):
        r[("GET", poem_url(poem))] = FakeResponse.from_file(FIX / f"poem-{poem}.json")
    for poet in (2, 7):
        r[("GET", tree_url(poet))] = FakeResponse.from_file(FIX / f"tree-{poet}.json")
    return r


def make(clock: Any = None) -> tuple[GanjoorAdapter, FakeSourceHttp]:
    a = GanjoorAdapter() if clock is None else GanjoorAdapter(clock=clock)
    http = FakeSourceHttp(routes(), classes=a.host_classes)
    a.bind_http(http)
    return a, http


def fetch(a: GanjoorAdapter, key: str, tmp_path: Path, ticket: Ticket | None = None) -> Path:
    dest = tmp_path / "b.epub"
    size = a.fetch_book(
        a.book_file(key), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=ticket or Ticket(Priority.VIEW)
    )
    assert size == dest.stat().st_size
    return dest


def text_of(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        return "".join(z.read(n).decode() for n in sorted(z.namelist()) if n.startswith("OEBPS/s"))


def test_info_and_host_classes():
    a = GanjoorAdapter()
    check_caps(a.info.id, a.host_classes)
    assert a.info.book_format == "epub"
    assert a.info.languages == ("fa",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert a.status()[0] == "unavailable"


def test_search_poets_collections_and_books():
    a, http = make()
    hits = a.search("حافظ", 1, languages=["fa"]).items
    assert [(i.source_key, i.title) for i in hits] == [("c9", "آثار حافظ")]
    assert hits[0].source_url == "https://ganjoor.net/hafez"
    assert hits[0].cover_url == f"{API}/poet/image/hafez.gif"
    books = a.search("گلستان", 1, languages=[]).items
    assert [(i.source_key, i.creator) for i in books] == [("c1665", "سعدی")]
    assert [c.url for c in http.calls] == [POETS, BOOKS]  # two list calls, then local
    assert http.calls[0].priority == Priority.INTERACTIVE


def test_search_accepts_arabic_letter_forms_and_latin_slugs():
    a, _ = make()
    assert a.search("كليات", 1, languages=[]).items == ()  # no such title: not an error
    assert [i.source_key for i in a.search("سعدي بوستان", 1, languages=[]).items] == ["c123"]
    assert [i.source_key for i in a.search("boostan", 1, languages=["fa"]).items] == ["c123"]


def test_search_pages(monkeypatch):
    monkeypatch.setattr(defaults, "GANJOOR_SEARCH_PAGE_SIZE", 1)
    a, _ = make()
    first = a.search("سعدی", 1, languages=[])
    second = a.search("سعدی", 2, languages=[])
    assert first.next_page == 2 and first.items[0].source_key != second.items[0].source_key


def test_search_other_language_or_blank_requests_nothing():
    a, http = make()
    assert a.search("حافظ", 1, languages=["ar", "en"]).items == ()
    assert a.search("  ", 1, languages=["fa"]).items == ()
    assert http.calls == []


def test_list_is_refreshed_after_ttl_and_stale_list_survives_a_failure():
    now = [0.0]
    a, http = make(clock=lambda: now[0])
    a.search("حافظ", 1, languages=[])
    now[0] = defaults.GANJOOR_LIST_TTL_S + 1
    http.fail(POETS, SourceError("unavailable", "HTTP 500"))
    assert a.search("حافظ", 1, languages=[]).items
    assert a.search("حافظ", 1, languages=[]).items
    assert len(http.calls) == 3


def test_get_work_and_book_file():
    a, _ = make()
    w = a.get_work("c9")
    assert w.title == "دیوان حافظ"
    assert w.creator == "حافظ"
    assert w.reading_direction == "rtl"
    assert w.languages == ("fa",)
    assert w.source_url == "https://ganjoor.net/hafez"
    assert w.cover_url == f"{API}/poet/image/hafez.gif"
    assert w.description and w.description.startswith("خواجه")
    assert a.book_file("c9") == FileRef(url=full_url(9), format="epub")


def test_work_with_sections_lists_one_unit_per_category_in_two_requests():
    a, http = make()
    res = a.list_units("c9", "fa")
    assert [c.url for c in http.calls] == [meta_url(9), tree_url(2)]
    assert res.complete
    assert [(u.source_key, u.title) for u in res.units] == [
        ("c9", "حافظ"),
        ("c24", "غزلیات"),
        ("c25", "قطعات"),
    ]
    assert {u.unit_type for u in res.units} == {"other"}


def test_flat_category_is_one_unit_in_one_request():
    a, http = make()
    http.add("GET", meta_url(24), FakeResponse.from_file(FIX / "cat-24.json"))
    res = a.list_units("c24", "fa")
    assert [c.url for c in http.calls] == [meta_url(24)]
    assert [(u.source_key, u.title, u.unit_type) for u in res.units] == [("c24", "غزلیات", "one_shot")]


def test_poets_collection_lists_the_tree_in_reading_order_without_unpublished_sections():
    a, http = make()
    meta = load("cat-9.json")
    meta["poet"].update(id=7, nickname="سعدی", rootCatId=118)
    meta["cat"].update(id=118, title="سعدی", children=[{"id": 3267, "published": False}, {"id": 119}])
    http.add("GET", meta_url(118), FakeResponse.json(meta))
    units = a.list_units("c118", "fa").units
    keys = [u.source_key for u in units]
    # depth first: دیوان اشعار and all under it (144 and 145 included) before بوستان, which has no poems of its own
    assert keys[:8] == ["c118", "c119", "c120", "c122", "c144", "c145", "c124", "c125"]
    assert "c123" not in keys and not {"c3267", "c3268", "c3270"} & set(keys)
    titles = {u.source_key: u.title for u in units}
    assert titles["c118"] == "سعدی" and titles["c120"] == "دیوان اشعار » غزلیات"
    assert titles["c125"] == "بوستان » باب اول در عدل و تدبیر و رای"
    assert len(keys) == len(set(keys))


def test_resolve_url():
    a, _ = make()
    assert a.resolve_url("https://ganjoor.net/saadi/golestan/") == "c1665"
    assert a.resolve_url("https://ganjoor.net/hafez") == "c9"
    assert a.resolve_url("https://ganjoor.net/hafez/nothing") is None
    assert a.resolve_url("http://ganjoor.net/hafez") is None
    assert a.resolve_url("https://example.org/hafez") is None
    assert [i.source_key for i in a.search("https://ganjoor.net/hafez", 1, languages=[]).items] == ["c9"]


def test_bad_keys_request_nothing():
    a, http = make()
    for bad in ("9", "c", "c-1", "c1/2", "../x", ""):
        with pytest.raises(SourceError) as e:
            a.get_work(bad)
        assert e.value.code == "not_found"
    assert http.calls == []


def test_verse_unit_is_one_request_with_hemistichs_side_by_side(tmp_path):
    a, http = make()
    dest = fetch(a, "c24", tmp_path)
    assert [c.url for c in http.calls] == [full_url(24)]  # its own poems only, nothing under it
    with zipfile.ZipFile(dest) as z:
        assert z.namelist()[0] == "mimetype"
        opf = z.read("OEBPS/content.opf").decode()
        nav = z.read("OEBPS/nav.xhtml").decode()
    assert "<dc:language>fa</dc:language>" in opf and 'page-progression-direction="rtl"' in opf
    assert "CC BY-NC-SA 4.0" in opf
    assert "غزلیات" in nav and "غزل شمارهٔ ۱" in nav and "قطعات" not in nav
    body = text_of(dest)
    assert 'dir="rtl"' in body and '<div class="verse">' in body
    first = load("cat-24.json")["cat"]["poems"][0]["mainSections"][0]["htmlText"]
    m1, m2 = re.findall(r"<p>(.*?)</p>", first)[:2]
    assert f"<p>{m1}\u2003\u2003{m2}</p>" in body  # one couplet, hemistichs side by side
    assert "https://ganjoor.net/hafez" in body and "گنجور" in body
    assert "https://github.com/ganjoor/ganjoor-data" in body


def test_prose_category_is_read_poem_by_poem_so_no_text_is_lost(tmp_path):
    a, http = make()
    body = text_of(fetch(a, "c1665", tmp_path))
    assert [c.url for c in http.calls] == [full_url(1665), poem_url(41293)]
    assert "<p>بِسْمِ اللَّهِ الرَّحْمنِ الرَّحیم</p>" in body  # prose, not in mainSections


def test_many_prose_poems_are_read_in_bulk(tmp_path, monkeypatch):
    monkeypatch.setattr(defaults, "GANJOOR_BULK_MIN_POEMS", 2)
    a, http = make()
    http.add("GET", search_url(7, 1666), FakeResponse.from_file(FIX / "search-1666.json"))
    body = text_of(fetch(a, "c1666", tmp_path))
    assert [c.url for c in http.calls] == [full_url(1666), search_url(7, 1666)]
    assert "پادشاهی را شنیدم" in body
    assert body.index("وقتِ ضرورت") > body.index("پادشاهی را شنیدم")  # listing order


def test_poems_the_bulk_read_misses_are_read_one_by_one(tmp_path, monkeypatch):
    monkeypatch.setattr(defaults, "GANJOOR_BULK_MIN_POEMS", 2)
    monkeypatch.setattr(defaults, "GANJOOR_BULK_PAGE_SIZE", 1)
    a, http = make()
    found = load("search-1666.json")
    stranger = {"id": 5, "htmlText": "<p>x</p>"}  # not in the listing
    http.add("GET", search_url(7, 1666, 1), FakeResponse.json([found[1]]))
    http.add("GET", search_url(7, 1666, 2), FakeResponse.json([stranger]))
    http.add("GET", search_url(7, 1666, 3), FakeResponse.json([]))
    body = text_of(fetch(a, "c1666", tmp_path))
    assert [c.url for c in http.calls] == [
        full_url(1666),
        *(search_url(7, 1666, n) for n in (1, 2, 3)),
        poem_url(41294),
    ]
    assert body.index("پادشاهی را شنیدم") < body.index("یکی از ملوکِ خراسان")


def test_source_markup_is_data_only(tmp_path):
    a, http = make()
    cat = load("cat-25.json")
    cat["cat"]["poems"][0]["mainSections"][0]["htmlText"] = (
        '<div class="b"><div class="m1"><p>x &lt;script&gt; <script>alert(1)</script>y</p></div></div>'
    )
    cat["cat"]["poems"][0]["excerpt"] = "x"
    http.add("GET", full_url(25), FakeResponse.json(cat))
    body = text_of(fetch(a, "c25", tmp_path))
    assert "<script" not in body and "alert(1)" not in body


def test_limits(tmp_path, monkeypatch):
    a, _ = make()
    monkeypatch.setattr(defaults, "GANJOOR_BOOK_MAX_POEM_FETCHES", 1)
    with pytest.raises(SourceError) as e:
        fetch(a, "c1666", tmp_path)
    assert e.value.code == "too_large" and not (tmp_path / "b.epub").exists()
    monkeypatch.setattr(defaults, "GANJOOR_BOOK_MAX_TEXT_CHARS", 10)
    with pytest.raises(SourceError) as e:
        fetch(a, "c24", tmp_path)
    assert e.value.code == "too_large"
    monkeypatch.undo()
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file("c25"), tmp_path / "s", max_bytes=100, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large" and not (tmp_path / "s").exists()


def test_cancel_between_requests(tmp_path):
    a, http = make()
    ticket = Ticket(Priority.BACKGROUND, should_abort=lambda: len(http.calls) >= 1)
    with pytest.raises(SourceError) as e:
        fetch(a, "c1666", tmp_path, ticket)
    assert e.value.code == "preempted" and len(http.calls) == 1


def test_fetch_book_refuses_foreign_refs(tmp_path):
    a, http = make()
    t = Ticket(Priority.VIEW)
    for ref in (
        FileRef("https://evil.example/api/ganjoor/cat/9?poems=true&mainSections=true", "epub"),
        FileRef(f"{BASE}/Admin/9", "epub"),
        FileRef(full_url(9), "pdf"),
    ):
        with pytest.raises(SourceError):
            a.fetch_book(ref, tmp_path / "b", max_bytes=10_000, ticket=t)
    assert http.calls == []


def test_fetch_cover_only_poet_images():
    a, http = make()
    url = f"{API}/poet/image/hafez.gif"
    http.add("GET", url, FakeResponse.from_file(FIX / "hafez.gif", media_type="image/gif"))
    assert a.fetch_cover(url, ticket=Ticket(Priority.VIEW)).media_type == "image/gif"
    for bad in (f"{BASE}/User/x.gif", "https://evil.example/api/ganjoor/poet/image/a.gif"):
        with pytest.raises(SourceError):
            a.fetch_cover(bad, ticket=Ticket(Priority.VIEW))


def test_no_robots_disallowed_path_is_requested(tmp_path):
    a, http = make()
    a.search("حافظ", 1, languages=[])
    a.get_work("c9")
    fetch(a, "c1665", tmp_path)
    assert all(c.url.startswith(f"{API}/") for c in http.calls)


def test_transport_failure_and_unsupported():
    a, http = make()
    http.fail(POETS, "connect")
    with pytest.raises(SourceError) as e:
        a.search("حافظ", 1, languages=[])
    assert e.value.code == "unavailable" and a.status()[0] == "unavailable"
    t = Ticket(Priority.VIEW)
    for call in (lambda: a.latest(1), lambda: a.page_descriptor("c9", ticket=t)):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"
    with pytest.raises(ValueError):
        a.configure({"x": 1})
