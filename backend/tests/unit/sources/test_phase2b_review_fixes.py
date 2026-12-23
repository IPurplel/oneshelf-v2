"""Regression tests for the phase-2b review findings (PDF cap, preempted resume, malformed links, long lines,
key anchoring, pinned OpenITI release)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources import openiti
from oneshelf.sources.aco import AcoAdapter
from oneshelf.sources.archive import ArchiveAdapter
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.openiti.epub import markdown_to_epub
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

ACO_KEY = "princeton_aco000379"
ACO_LO = f"https://mc.dlib.nyu.edu/files/books/{ACO_KEY}/{ACO_KEY}_lo.pdf"
IA_FILE = "https://archive.org/download/some-item/book.pdf"
HEADER = "######OpenITI#\n\n#META#Header#End#\n\n"


def _aco() -> tuple[AcoAdapter, FakeSourceHttp]:
    a = AcoAdapter()
    http = FakeSourceHttp({}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def _ia() -> tuple[ArchiveAdapter, FakeSourceHttp]:
    a = ArchiveAdapter()
    http = FakeSourceHttp({}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


@pytest.mark.parametrize("make,url", [(_aco, ACO_LO), (_ia, IA_FILE)])
def test_pdf_sources_allow_the_pdf_cap_not_the_epub_cap(make, url, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    seen: list[int] = []
    real = http.download

    def spy(u, dest, *, priority, max_bytes, on_progress=None):  # type: ignore[no-untyped-def]
        seen.append(max_bytes)
        return real(u, dest, priority=priority, max_bytes=max_bytes, on_progress=on_progress)

    http.download = spy  # type: ignore[method-assign]
    http.add("GET", url, FakeResponse(body=b"%PDF-1.4 x", media_type="application/pdf"))
    a.fetch_book(FileRef(url, "pdf"), tmp_path / "b.pdf", max_bytes=10**12, ticket=Ticket(Priority.VIEW))
    assert seen == [defaults.PDF_MAX_BYTES]
    assert defaults.PDF_MAX_BYTES > defaults.BOOK_MAX_BYTES


@pytest.mark.parametrize("make,url", [(_aco, ACO_LO), (_ia, IA_FILE)])
def test_preempted_pdf_download_keeps_its_partial_file(make, url, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    a, http = make()
    dest = tmp_path / "b.pdf"
    dest.write_bytes(b"%PDF-partial")
    http.fail(url, SourceError("preempted"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(url, "pdf"), dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "preempted" and dest.exists()


def test_aco_malformed_link_in_results_is_skipped() -> None:
    a, http = _aco()
    page = (
        '<html><body><div class="item-list"><div class="item flexrow">'
        '<div class="flexcol" dir="ltr"><div class="md_title"><a href="http://[x">Bad</a></div></div>'
        "</div></div></body></html>"
    )
    http.add(
        "GET",
        "https://aco.dlib.nyu.edu/search?q=x&page=1",
        FakeResponse(body=page.encode(), media_type="text/html"),
    )
    http.add(
        "GET", "https://aco.dlib.nyu.edu/search?q=x", FakeResponse(body=page.encode(), media_type="text/html")
    )
    assert a.search("x", 1, languages=["ar"]).items == ()


def test_archive_key_with_trailing_newline_is_not_a_key() -> None:
    a, _ = _ia()
    with pytest.raises(SourceError) as e:
        a.get_work("abc\n")
    assert e.value.code == "not_found"


def test_openiti_urls_are_pinned_to_the_release_tag() -> None:
    from oneshelf.sources.openiti import adapter

    assert defaults.OPENITI_RELEASE_REF.startswith("v")
    assert "/master" not in adapter.RAW and defaults.OPENITI_RELEASE_REF in adapter.METADATA_URL
    assert f"/OpenITI/RELEASE/{defaults.OPENITI_RELEASE_REF}/data/" == adapter.DATA_PREFIX
    assert openiti.OpenItiAdapter is adapter.OpenItiAdapter


def test_one_huge_line_becomes_bounded_paragraphs(tmp_path: Path) -> None:
    word = "كلمة "
    body = "# " + word * (defaults.OPENITI_EPUB_MAX_PARA_CHARS // len(word) * 5) + "\n"
    src = tmp_path / "t.md"
    src.write_text(HEADER + body, encoding="utf-8")
    dest = tmp_path / "o.epub"
    markdown_to_epub(src, dest, title="عنوان\x01", author="مؤلف\x02", identifier="x.y-ara1")
    with zipfile.ZipFile(dest) as z:
        names = [n for n in z.namelist() if n.endswith(".xhtml") and "nav" not in n]
        texts = [z.read(n).decode() for n in names]
        opf = z.read("OEBPS/content.opf").decode()
    paras = [p for t in texts for p in t.split("<p>")[1:]]
    assert len(paras) >= 5
    assert all(len(p) <= defaults.OPENITI_EPUB_MAX_PARA_CHARS + 20 for p in paras)
    assert "\x01" not in opf and "\x02" not in opf


def test_preempted_openiti_download_keeps_part_and_validator(tmp_path: Path) -> None:
    from oneshelf.sources.openiti import OpenItiAdapter
    from oneshelf.sources.openiti.adapter import RAW

    a = OpenItiAdapter()
    http = FakeSourceHttp({}, classes=a.host_classes)
    a.bind_http(http)
    url = f"{RAW}/data/0001A/0001A.B/0001A.B.X-ara1"
    dest = tmp_path / "b.epub"
    part = dest.with_name(dest.name + ".part")
    part.write_text("partial")
    part.with_name(part.name + ".validator").write_text("etag")
    http.fail(url, SourceError("preempted"))
    with pytest.raises(SourceError):
        a.fetch_book(FileRef(url, "epub"), dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert part.exists() and part.with_name(part.name + ".validator").exists()
    http.fail(
        url, SourceError("unavailable")
    )  # a dropped connection too: http.download decides what may stay
    with pytest.raises(SourceError):
        a.fetch_book(FileRef(url, "epub"), dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert part.exists() and part.with_name(part.name + ".validator").exists()
