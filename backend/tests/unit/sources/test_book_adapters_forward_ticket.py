"""Every adapter that downloads a book file hands the caller's own Ticket to the HTTP layer, so a preemptible
BACKGROUND ticket reaches ``SourceHttp.download`` (plan 4.4; P3-0 acceptance)."""

from __future__ import annotations

from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, Ticket
from tests.fakes.source_http import FakeResponse, FakeSourceHttp
from tests.unit.sources import test_arxiv as arxiv_tests
from tests.unit.sources import test_gutenberg as gutenberg_tests
from tests.unit.sources import test_noorbook as noorbook_tests
from tests.unit.sources import test_safahat as safahat_tests
from tests.unit.sources import test_standardebooks as standardebooks_tests


def _ticket() -> Ticket:
    return Ticket(Priority.BACKGROUND, preemptible=True)


def _only_download(http: FakeSourceHttp, ticket: Ticket) -> None:
    gets = [c for c in http.calls if c.ticket is ticket]
    assert gets, "the adapter did not pass the caller's Ticket to the HTTP layer"
    assert gets[-1].ticket is ticket and gets[-1].priority == Priority.BACKGROUND


def test_gutenberg(tmp_path: Path) -> None:
    from oneshelf.sources.base import FileRef

    url = "https://www.gutenberg.org/ebooks/84.epub3.images"
    ad, http = gutenberg_tests.make(
        tmp_path, {("GET", url): FakeResponse(b"PK\x03\x04" + b"0" * 50, media_type="application/epub+zip")}
    )
    t = _ticket()
    ad.fetch_book(FileRef(url, "epub"), tmp_path / "b.epub", max_bytes=10_000, ticket=t)
    _only_download(http, t)


def test_standardebooks(tmp_path: Path) -> None:
    from oneshelf.sources.base import FileRef

    data = standardebooks_tests.epub_bytes()
    a, http = standardebooks_tests.make(
        {("GET", standardebooks_tests.EPUB_URL): FakeResponse(body=data, media_type="application/epub+zip")}
    )
    t = _ticket()
    a.fetch_book(
        FileRef(standardebooks_tests.EPUB_URL, "epub"),
        tmp_path / "b.epub",
        max_bytes=defaults.BOOK_MAX_BYTES,
        ticket=t,
    )
    _only_download(http, t)


def test_safahat(tmp_path: Path) -> None:
    a, http, ref = safahat_tests._ready(tmp_path)
    epub = safahat_tests.make_epub(tmp_path / "src.epub")
    http.add("GET", ref.url, FakeResponse(body=epub, media_type="application/epub+zip"))
    t = _ticket()
    a.fetch_book(ref, tmp_path / "b.epub", max_bytes=10**6, ticket=t)
    _only_download(http, t)


def test_noorbook(tmp_path: Path) -> None:
    a, http, ref = noorbook_tests._ready()
    http.add("GET", ref.url, FakeResponse(body=noorbook_tests.PDF, media_type="application/pdf"))
    t = _ticket()
    a.fetch_book(ref, tmp_path / "b.pdf", max_bytes=10**6, ticket=t)
    _only_download(http, t)


def test_arxiv(tmp_path: Path) -> None:
    body = (arxiv_tests.FX / "paper.pdf").read_bytes()
    ad, http = arxiv_tests.make(
        {("GET", arxiv_tests.PDF_URL): FakeResponse(body, media_type="application/pdf")}
    )
    t = _ticket()
    ad.fetch_book(ad.book_file("1109.2262"), tmp_path / "p.pdf", max_bytes=defaults.PDF_MAX_BYTES, ticket=t)
    _only_download(http, t)


# ---- M5: book_file resolves the link with the caller's ticket (the engine passes BACKGROUND) ------------
def _bg() -> Ticket:
    return Ticket(Priority.BACKGROUND)


def test_book_file_safahat_uses_the_ticket() -> None:
    a, http = safahat_tests.make(safahat_tests.book_routes(), files=True)
    t = _bg()
    a.book_file(safahat_tests.BID, ticket=t)
    assert [c.priority for c in http.calls] == [Priority.BACKGROUND]


def test_book_file_safahat_default_stays_interactive() -> None:
    a, http = safahat_tests.make(safahat_tests.book_routes(), files=True)
    a.book_file(safahat_tests.BID)
    assert [c.priority for c in http.calls] == [Priority.INTERACTIVE]


def test_book_file_standardebooks_uses_the_ticket() -> None:
    a, http = standardebooks_tests.make(
        {
            (
                "GET",
                f"{standardebooks_tests.BASE}/ebooks/{standardebooks_tests.KEY}",
            ): standardebooks_tests.fx("ebook.html")
        }
    )
    a.book_file(standardebooks_tests.KEY, ticket=_bg())
    assert [c.priority for c in http.calls] == [Priority.BACKGROUND]


def test_book_file_noorbook_gutenberg_signatures_take_a_ticket() -> None:
    import inspect

    from oneshelf.sources import arxiv, noorbook
    from oneshelf.sources.gutenberg.adapter import GutenbergAdapter

    for cls in (noorbook.NoorBookAdapter, GutenbergAdapter, arxiv.ArxivAdapter):
        assert "ticket" in inspect.signature(cls.book_file).parameters, cls
