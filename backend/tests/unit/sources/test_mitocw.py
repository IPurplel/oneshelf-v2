"""MIT OpenCourseWare textbooks: a small fixed list, whole-book PDFs from ocw.mit.edu. Offline."""

from __future__ import annotations

from pathlib import Path

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.mitocw import _BOOKS, MitOcwAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "mitocw"
ROWS = [line.split("\t") for line in (FIX / "textbooks.tsv").read_text(encoding="utf-8").splitlines()]
ORIGIN = "https://ocw.mit.edu"
KEY = "res-18-001-calculus-fall-2023"
PDF = f"{ORIGIN}/courses/{KEY}/mitres_18_001_f17_full_book.pdf"


def make(body: bytes = b"%PDF-1.7\nsmall\n%%EOF\n") -> tuple[MitOcwAdapter, FakeSourceHttp]:
    a = MitOcwAdapter()
    http = FakeSourceHttp(
        {("GET", PDF): FakeResponse(body=body, media_type="application/pdf")}, classes=a.host_classes
    )
    a.bind_http(http)
    return a, http


def test_info_and_host_classes() -> None:
    a = MitOcwAdapter()
    assert a.info.id == "mitocw" and a.info.book_format == "pdf" and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert "CC BY-NC-SA 4.0" in a.info.attribution and "MIT OpenCourseWare" in a.info.attribution
    check_caps("mitocw", a.host_classes)


def test_the_list_is_exactly_the_recorded_textbooks() -> None:
    a, http = make()
    listed = {}
    for key in _BOOKS:
        (item,) = a.search(f"{ORIGIN}/courses/{key}/", 1, languages=["en"]).items
        listed[item.source_key] = a.book_file(item.source_key).url
        assert item.creator and item.description and item.description.startswith("CC BY-NC-SA ")
        assert item.content_type == "book" and item.languages == ("en",) and item.cover_url is None
        assert item.source_url == f"{ORIGIN}/courses/{item.source_key}/"
    assert listed == {course: ORIGIN + path for course, path, _, _ in ROWS}
    assert {lic for _, _, lic, _ in ROWS} == {"https://creativecommons.org/licenses/by-nc-sa/4.0/"}
    assert max(int(size) for *_, size in ROWS) <= defaults.PDF_MAX_BYTES
    assert http.calls == []  # the list is local


def test_robots_allows_every_listed_file() -> None:
    rules = Protego.parse((FIX / "robots.txt").read_text(encoding="utf-8"))
    assert all(rules.can_fetch(ORIGIN + path, "OneShelf") for _, path, _, _ in ROWS)


def test_search_matches_title_author_and_subject() -> None:
    a, _ = make()
    assert [i.source_key for i in a.search("CALCULUS strang", 1, languages=["en"]).items] == [KEY]
    assert any("Melcher" in (i.creator or "") for i in a.search("melcher", 1, languages=["en"]).items)
    assert a.search("physics", 1, languages=["en"]).items
    assert a.search("no such book at all", 1, languages=["en"]).items == ()
    assert a.search("calculus", 0, languages=["en"]).items == ()
    assert a.search("  ", 1, languages=["en"]).items == ()


def test_search_answers_nothing_to_a_profile_without_english() -> None:
    a, _ = make()
    assert a.search("calculus", 1, languages=["ar"]).items == ()
    assert a.search("calculus", 1, languages=["en-US", "ar"]).items


def test_resolve_url_and_search_by_link() -> None:
    a, _ = make()
    assert a.resolve_url(f"{ORIGIN}/courses/{KEY}/") == KEY
    assert a.resolve_url(f"{ORIGIN}/courses/{KEY}/pages/about/") == KEY
    assert a.resolve_url(f"https://evil.example/courses/{KEY}/") is None
    assert a.resolve_url(f"{ORIGIN}/courses/not-a-listed-course/") is None
    assert [i.source_key for i in a.search(f"{ORIGIN}/courses/{KEY}/", 1, languages=["en"]).items] == [KEY]


def test_work_and_one_unit() -> None:
    a, http = make()
    work = a.get_work(KEY)
    assert work.title == "Calculus" and work.creator == "Gilbert Strang" and work.reading_direction == "ltr"
    seen: list[object] = []
    cat = a.list_units(KEY, "en", progress=lambda units: bool(seen.extend(units)) or True)
    assert cat.complete and [u.source_key for u in cat.units] == [KEY] == [u.source_key for u in seen]
    assert http.calls == []
    with pytest.raises(SourceError) as e:
        a.get_work("18-06-linear-algebra")
    assert e.value.code == "not_found"


def test_fetch_book_uses_the_given_ticket(tmp_path: Path) -> None:
    a, http = make()
    seen: list[tuple[int, int | None]] = []
    a.book_progress = lambda done, total: seen.append((done, total))
    ref = a.book_file(KEY)
    assert ref.format == "pdf"
    ticket = Ticket(Priority.VIEW)
    size = a.fetch_book(ref, tmp_path / "b.pdf", max_bytes=1_000, ticket=ticket)
    assert size == (tmp_path / "b.pdf").stat().st_size and seen[-1] == (size, size)
    assert [(c.url, c.ticket) for c in http.calls] == [(PDF, ticket)]


def test_fetch_book_refuses_what_is_not_a_listed_pdf(tmp_path: Path) -> None:
    a, http = make(b"<html>gone</html>")
    ticket = Ticket(Priority.VIEW)
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file(KEY), tmp_path / "b.pdf", max_bytes=1_000, ticket=ticket)
    assert e.value.code == "unavailable" and not (tmp_path / "b.pdf").exists()
    http.calls.clear()
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(f"{ORIGIN}/courses/x/other.pdf", "pdf"), tmp_path / "c", max_bytes=9, ticket=ticket
        )
    assert e.value.code == "forbidden_host" and http.calls == []
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(PDF, "epub"), tmp_path / "c", max_bytes=9, ticket=ticket)
    assert e.value.code == "capability"
