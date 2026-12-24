from __future__ import annotations

from pathlib import Path

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.greentea import GreenTeaAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "greentea"
PDF = "https://greenteapress.com/thinkpython2/thinkpython2.pdf"
KEY = "think-python-2e"


def make(response: FakeResponse | None = None) -> tuple[GreenTeaAdapter, FakeSourceHttp]:
    a = GreenTeaAdapter()
    pdf = response or FakeResponse.from_file(FIX / "tiny.pdf", media_type="application/pdf")
    http = FakeSourceHttp({("GET", PDF): pdf}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def test_info_and_crawl_delay_budget() -> None:
    a = GreenTeaAdapter()
    assert a.info.id == "greentea" and a.info.book_format == "pdf" and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    (site,) = a.host_classes
    assert site.hosts == ("greenteapress.com",)
    assert (site.rate_per_s, site.burst, site.concurrency) == (0.1, 1, 1)  # robots Crawl-delay: 10
    check_caps("greentea", a.host_classes)


def test_every_listed_pdf_is_allowed_by_robots_and_carries_a_licence() -> None:
    rules = Protego.parse((FIX / "robots-greenteapress.txt").read_text(encoding="utf-8"))
    a = GreenTeaAdapter()
    assert rules.crawl_delay("OneShelf") == 10
    assert len(defaults.GREENTEA_BOOKS) == 11
    for key, book in defaults.GREENTEA_BOOKS.items():
        ref = a.book_file(key)
        assert ref.format == "pdf" and ref.url.startswith("https://greenteapress.com/")
        assert rules.can_fetch(ref.url, "OneShelf")
        assert book["licence"].startswith(("CC BY-NC", "GNU FDL"))


def test_search_needs_no_network_and_shows_the_licence() -> None:
    a, http = make()
    hit = a.search("think python", 1, languages=["en"]).items[0]  # title match first
    assert hit.source_key == KEY and hit.languages == ("en",) and hit.content_type == "book"
    assert hit.creator == "Allen B. Downey" and hit.cover_url is None
    assert hit.description is not None and hit.description.startswith("CC BY-NC 3.0 · ")
    assert hit.source_url == "https://greenteapress.com/wp/think-python-2e/"
    assert http.calls == []


def test_search_empty_later_page_and_no_match() -> None:
    a, _ = make()
    assert a.search("  ", 1, languages=["en"]).items == ()
    assert a.search("think", 2, languages=["en"]).items == ()
    assert a.search("zzzz", 1, languages=["en"]).items == ()
    everything = a.search("think", 1, languages=["en"])
    assert len(everything.items) > 5 and everything.next_page is None


@pytest.mark.parametrize(
    "url",
    ["https://greenteapress.com/wp/think-python-2e/", PDF, "http://greenteapress.com/wp/think-python-2e"],
)
def test_pasted_links_resolve(url: str) -> None:
    a, _ = make()
    assert a.resolve_url(url) == KEY
    assert [i.source_key for i in a.search(url, 1, languages=["en"]).items] == [KEY]


@pytest.mark.parametrize(
    "url", ["https://example.org/wp/think-python-2e/", "https://greenteapress.com/wp/", "think-python"]
)
def test_other_links_do_not_resolve(url: str) -> None:
    assert GreenTeaAdapter().resolve_url(url) is None


def test_work_and_single_unit() -> None:
    a, _ = make()
    assert a.get_work(KEY).reading_direction == "ltr"
    res = a.list_units(KEY, "en")
    assert res.complete and [u.source_key for u in res.units] == [KEY]
    assert res.units[0].unit_type == "one_shot" and res.units[0].availability == "available"
    for call in (a.get_work, a.book_file):
        with pytest.raises(SourceError) as e:
            call("../etc")
        assert e.value.code == "not_found"


def test_fetch_book_downloads_the_pdf(tmp_path: Path) -> None:
    a, http = make()
    ticket = Ticket(Priority.INTERACTIVE)
    dest = tmp_path / "b.pdf"
    size = a.fetch_book(a.book_file(KEY), dest, max_bytes=defaults.PDF_MAX_BYTES, ticket=ticket)
    assert size == dest.stat().st_size and dest.read_bytes().startswith(b"%PDF-")
    (call,) = http.calls
    assert call.host_classes == ("site",) and call.ticket is ticket


def test_fetch_book_rejects_a_page_that_is_not_a_pdf(tmp_path: Path) -> None:
    a, _ = make(FakeResponse(b"<html>moved</html>"))
    dest = tmp_path / "b.pdf"
    with pytest.raises(SourceError):
        a.fetch_book(a.book_file(KEY), dest, max_bytes=1000, ticket=Ticket(Priority.INTERACTIVE))
    assert not dest.exists()


@pytest.mark.parametrize(
    "ref",
    [
        FileRef("https://greenteapress.com/wp/x.pdf", "pdf"),
        FileRef("https://example.org/thinkpython2/thinkpython2.pdf", "pdf"),
        FileRef(PDF, "epub"),
    ],
)
def test_fetch_book_only_takes_listed_files(ref: FileRef, tmp_path: Path) -> None:
    a, http = make()
    with pytest.raises(SourceError):
        a.fetch_book(ref, tmp_path / "x", max_bytes=1000, ticket=Ticket(Priority.INTERACTIVE))
    assert http.calls == []


def test_no_pages_covers_or_latest() -> None:
    a, _ = make()
    ticket = Ticket(Priority.INTERACTIVE)
    for call in (
        lambda: a.page_descriptor(KEY, ticket=ticket),
        lambda: a.latest(1),
        lambda: a.fetch_cover(PDF, ticket=ticket),
    ):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"


def test_status() -> None:
    assert GreenTeaAdapter().status()[0] == "unavailable"
    a, _ = make()
    assert a.status() == ("ok", None)
