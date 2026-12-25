"""SCP Foundation wiki: CC BY-SA 3.0 fiction, text only, EPUB built from the page (docs/source-ledger/scp.md)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.scp import ScpAdapter, epub
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "scp"
SITE = "https://scp-wiki.wikidot.com"
TALES = f"{SITE}/system:page-tags/tag/tale"
ADULT = f"{SITE}/system:page-tags/tag/_adult"


def _fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type="text/html")


def _http() -> FakeSourceHttp:
    routes = {("GET", f"{SITE}/{name}"): _fx("scp-series-10.html") for name in defaults.SCP_ENTRY_PAGES}
    for name in ("scp-series", "scp-ex", "joke-scps", "scp-001", "scp-173", "intrinsic-motivation"):
        routes[("GET", f"{SITE}/{name}")] = _fx(f"{name}.html")
    routes[("GET", TALES)] = _fx("tag-tale-1.html")
    routes[("GET", f"{TALES}/p/2")] = _fx("tag-tale-2.html")
    routes[("GET", ADULT)] = _fx("tag-adult-1.html")
    return FakeSourceHttp(routes, classes=ScpAdapter().host_classes)


def _adapter(tmp_path: Path, http: FakeSourceHttp) -> ScpAdapter:
    return ScpAdapter(data_dir=tmp_path / "data", work_dir=tmp_path / "build", http=http)


def _built(tmp_path: Path, http: FakeSourceHttp) -> ScpAdapter:
    a = _adapter(tmp_path, http)
    assert a.start_build()
    assert a.wait_built(10)
    return a


def test_one_slow_request_at_a_time_and_a_filtered_horror_source() -> None:
    a = ScpAdapter()
    (cls,) = a.host_classes
    assert cls.hosts == ("scp-wiki.wikidot.com",)
    assert (cls.rate_per_s, cls.burst, cls.concurrency) == (0.5, 1, 1)
    assert a.info.rating_scheme == "mangadex" and a.info.languages == ("en",)
    assert "CC BY-SA 3.0" in a.info.attribution


def test_first_search_builds_the_index_from_the_lists(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    with pytest.raises(SourceError) as e:
        a.search("sculpture", 1, languages=["en"])
    assert e.value.code == "catalog_building"
    assert a.wait_built(10)
    (hit,) = a.search("sculpture", 1, languages=["en"]).items
    assert (hit.source_key, hit.title) == ("scp-173", "SCP-173 - The Sculpture - The Original")
    assert (hit.content_rating, hit.content_type, hit.source_url) == ("suggestive", "book", f"{SITE}/scp-173")
    assert all(c.priority is Priority.BACKGROUND for c in http.calls)
    urls = [c.url for c in http.calls]
    assert urls == [f"{SITE}/{n}" for n in (*defaults.SCP_ENTRY_PAGES, "scp-001")] + [
        TALES,
        f"{TALES}/p/2",
        ADULT,
    ]
    # entries of every list and both pages of tales; the links to the tales edition and the hub are not entries
    assert a.index_count() == 3 + 1 + 1 + 1 + 4 + 2  # the last two: SCP-001's proposals


def test_tales_and_adult_pages_are_rated_so_the_filter_can_act(tmp_path: Path) -> None:
    http = _http()
    http.add(
        "GET",
        ADULT,
        FakeResponse(body=_fx("tag-adult-1.html").content().replace(b"/out-with-a-bang", b"/unbroken")),
    )
    a = _built(tmp_path, http)
    (fox,) = a.search("fox in the forest", 1, languages=["en"]).items
    assert (fox.source_key, fox.content_rating) == ("the-fox-in-the-forest", "suggestive")
    assert a.get_work("unbroken").content_rating == "erotica"
    assert a.search("unbroken", 1, languages=["en"], content_ratings=["safe", "suggestive"]).items == ()
    assert a.search("sculpture", 1, languages=["en"], content_ratings=["safe"]).items == ()


def test_a_list_that_changed_keeps_no_index(tmp_path: Path) -> None:
    http = _http()
    http.add("GET", ADULT, FakeResponse(body=b"<html><body>moved</body></html>"))
    a = _adapter(tmp_path, http)
    assert a.start_build()
    assert not a.wait_built(10)
    with pytest.raises(SourceError) as e:
        a.search("sculpture", 1, languages=["en"])
    assert e.value.code == "unavailable"


def test_another_profile_language_starts_no_build(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    assert a.search("sculpture", 1, languages=["ar"]).items == ()
    assert not a.catalog_building and not http.calls


def test_work_units_and_pasted_address(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    assert a.resolve_url("https://scpwiki.com/scp-173") == "scp-173"
    assert a.resolve_url(f"{SITE}/scp-173#x") == "scp-173"
    for other in (f"{SITE}/system:page-tags/tag/tale", "https://example.com/scp-173", f"{SITE}/art:x"):
        assert a.resolve_url(other) is None
    work = a.get_work("scp-173")
    assert work.reading_direction == "ltr"
    (unit,) = a.list_units("scp-173", "en").units
    assert a.book_file(unit.source_key) == FileRef(url=f"{SITE}/scp-173", format="epub")
    with pytest.raises(SourceError) as e:
        a.get_work("scp-000")
    assert e.value.code == "not_found"
    with pytest.raises(SourceError):
        a.book_file("system:page-tags/tag/tale")


def _text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        assert z.namelist()[0] == "mimetype"
        return "".join(z.read(n).decode() for n in z.namelist() if n.endswith((".xhtml", ".opf")))


def test_the_epub_is_the_text_with_its_author_and_licence(tmp_path: Path) -> None:
    http = _http()
    a = _built(tmp_path, http)
    http.calls.clear()
    dest = tmp_path / "173.epub"
    ticket = Ticket(Priority.VIEW)
    size = a.fetch_book(a.book_file("scp-173"), dest, max_bytes=10**7, ticket=ticket)
    assert size == dest.stat().st_size
    text = _text(dest)
    assert "Special Containment Procedures:" in text and "by Moto42, from the SCP Wiki" in text
    assert "<dc:creator>Moto42</dc:creator>" in text
    assert "https://creativecommons.org/licenses/by-sa/3.0/" in text and "https://scpwiki.com/scp-173" in text
    for gone in (
        "rating:",
        "SCP-172",
        "Licensing &amp;",
        "Hide",
        "nitroAds",
        "<script",
        "<img",
        "style=",
        "iframe",
    ):
        assert gone not in text, gone
    assert [c.ticket for c in http.calls] == [ticket]


def test_a_page_without_a_licence_box_credits_the_wiki_authors(tmp_path: Path) -> None:
    a = _adapter(tmp_path, _http())
    dest = tmp_path / "tale.epub"
    a.fetch_book(a.book_file("intrinsic-motivation"), dest, max_bytes=10**7, ticket=Ticket(Priority.VIEW))
    text = _text(dest)
    assert "Something Intrinsic" in text and "page history" in text and "<dc:creator>" not in text


def test_the_size_cap_and_a_foreign_address_are_refused(tmp_path: Path) -> None:
    a = _adapter(tmp_path, _http())
    dest = tmp_path / "x.epub"
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file("scp-173"), dest, max_bytes=100, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large" and not dest.exists()
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(url="https://example.com/scp-173", format="epub"),
            dest,
            max_bytes=10,
            ticket=Ticket(Priority.VIEW),
        )
    assert e.value.code == "forbidden_host"


def _body(inner: str) -> str:
    return epub.parse_page(
        f"<html><body><div id='page-title'>T</div><div id='page-content'>{inner}</div></body></html>"
    ).body


def test_what_the_page_never_shows_is_left_out_but_folded_text_and_tabs_stay() -> None:
    body = _body(
        "<div style='display: none'><div class='code'><pre>/* THEME CSS */</pre></div></div>"
        "<div class='collapsible-block-unfolded' style='display:none'><p>unfolded log</p></div>"
        "<div id='wiki-tab-0-1' style='display:none'><p>second tab</p></div>"
        "<div class='code'><pre>terminal output</pre></div><p>Story {$doesthisfixthebug}goes on.</p>"
    )
    assert "THEME CSS" not in body and "{$" not in body
    for kept in ("unfolded log", "second tab", "terminal output", "Story goes on."):
        assert kept in body


def test_an_adult_page_lists_only_the_warnings_it_sets() -> None:
    body = _body(
        "<div id='u-adult-warning'><p>ADULT CONTENT</p><div class='content-descriptor'>"
        "<span style='display: block'>Gore: blood.</span><br/>"
        "<span style='display: none'>Suicide: described.</span><br/>"
        "<span style='display: syntax error near `{$torture}`'>Torture: described.</span><br/>"
        "<span style='display: syntax error near `{$custom}`'>{$custom-content}</span></div>"
        "<p>If you are 18, you may click Continue to view said content.</p>"
        "<div class='choice'><a>Continue</a></div><div class='choice'><a>Back to Front Page</a></div></div>"
        "<p>the story</p>"
    )
    assert "ADULT CONTENT" in body and "Gore: blood." in body and "the story" in body
    for gone in ("Suicide", "Torture", "{$", "Continue", "Front Page"):
        assert gone not in body


def test_the_proposals_of_scp_001_can_be_found_and_opened(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    found = {x.source_key: x.title for x in a.search("scp-001", 1, languages=["en"]).items}
    assert found["dr-gears-s-proposal"] == "SCP-001 - Dr. Gears: The Prototype"
    assert "qntm-s-proposal" in found and "scp-series" not in found
    (unit,) = a.list_units("qntm-s-proposal", "en").units
    assert a.book_file(unit.source_key).url == f"{SITE}/qntm-s-proposal"


def test_a_whole_match_comes_before_one_inside_a_longer_number(tmp_path: Path) -> None:
    http = _http()
    rows = "".join(f'<li><a href="/scp-{n}">SCP-{n}</a> - Number {n}</li>' for n in (1001, 2001))
    http.routes[("GET", f"{SITE}/scp-series")] = FakeResponse(
        body=f'<div id="page-content"><ul>{rows}</ul></div>'.encode(), media_type="text/html"
    )
    a = _built(tmp_path, http)
    keys = [x.source_key for x in a.search("scp-001", 1, languages=["en"]).items]
    assert keys[-2:] == ["scp-1001", "scp-2001"]
    assert "dr-gears-s-proposal" in keys[:-2]
