from __future__ import annotations

from pathlib import Path

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.siyavula import CATALOG_URL, SiyavulaAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "siyavula"
PAGE = (FIX / "read.html").read_text(encoding="utf-8")
ORIGIN = "https://www.siyavula.com"
PDF = f"{ORIGIN}/downloads/books/maths/Gr10_Mathematics_Learner_Eng_v11.pdf"
COVER = f"{ORIGIN}/static/common/files/books/maths-10.jpg"
KEY = "mathematics-grade-10-learner-en"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(page: str = PAGE, *, clock: Clock | None = None) -> tuple[SiyavulaAdapter, FakeSourceHttp]:
    a = SiyavulaAdapter(clock=clock or Clock())
    routes = {
        ("GET", CATALOG_URL): FakeResponse(body=page.encode(), media_type="text/html"),
        ("GET", PDF): FakeResponse.from_file(FIX / "tiny.pdf", media_type="application/pdf"),
        ("GET", COVER): FakeResponse(body=b"not really a jpeg", media_type="image/jpeg"),
    }
    http = FakeSourceHttp(routes, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def keys(a: SiyavulaAdapter, query: str, languages: list[str]) -> list[str]:
    return [i.source_key for i in a.search(query, 1, languages=languages).items]


def test_info_and_host_classes() -> None:
    a = SiyavulaAdapter()
    assert a.info.id == "siyavula" and a.info.book_format == "pdf" and a.info.languages == ("en", "af")
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert {c.name for c in a.host_classes} == {"site", "files"}
    check_caps("siyavula", a.host_classes)


def test_robots_allows_what_is_requested_and_not_the_closed_areas() -> None:
    rules = Protego.parse((FIX / "robots.txt").read_text(encoding="utf-8"))
    for url in (CATALOG_URL, PDF, COVER):
        assert rules.can_fetch(url, "OneShelf")
    assert not rules.can_fetch(f"{ORIGIN}/api/x", "OneShelf")


def test_every_open_pdf_is_listed_and_closed_books_are_not() -> None:
    a, _ = make()
    en = keys(a, "grade", ["en"])
    af = keys(a, "grade", ["af"])
    assert len(en) == len(af) == 8
    assert {"mathematics-grade-7a-learner-en", "natural-sciences-grade-7b-teacher-en", KEY} <= set(en)
    assert not [k for k in en + af if "computer" in k]


def test_search_matches_grade_and_subject() -> None:
    a, http = make()
    assert keys(a, "Mathematics grade 10", ["en"]) == [KEY, "mathematics-grade-10-teacher-en"]
    assert keys(a, "maths 1", ["en"]) == []
    assert keys(a, "maths grade 10", ["en"]) == [
        KEY,
        "mathematics-grade-10-teacher-en",
    ]  # as people say it there
    assert "natural-sciences-grade-7a-learner-en" in keys(a, "grade 7", ["en"])
    assert keys(a, "teacher mathematics afrikaans", ["af"]) == ["mathematics-grade-10-teacher-af"]
    assert len(http.calls) == 1
    assert http.calls[0].priority == Priority.INTERACTIVE


@pytest.mark.parametrize("languages", [["ar"], ["fr", "ja"]])
def test_a_reader_of_other_languages_sends_nothing(languages: list[str]) -> None:
    a, http = make()
    assert keys(a, "mathematics", languages) == []
    assert http.calls == []


def test_listing_work_and_unit() -> None:
    a, _ = make()
    (hit, _) = a.search("mathematics grade 10", 1, languages=["en-GB"]).items
    assert hit.title == "Mathematics Grade 10" and hit.content_type == "book"
    assert hit.creator == "Siyavula" and hit.languages == ("en",) and hit.cover_url == COVER
    assert hit.source_url == CATALOG_URL and "CC BY-ND" in (hit.description or "")
    assert a.get_work(KEY).reading_direction == "ltr"
    res = a.list_units(KEY, "en")
    (u,) = res.units
    assert res.complete and u.source_key == KEY and u.unit_type == "one_shot"
    assert a.get_work("mathematics-grade-10-teacher-af").title == (
        "Mathematics Grade 10 (Teacher's guide, Afrikaans)"
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('Eng_v11.pdf">PDF (CC-BY-ND)', 'Eng_v11.pdf">PDF (Closed copyright)'),
        ("/downloads/books/maths/", "https://evil.example/downloads/books/maths/"),
        ("/downloads/books/maths/", "/downloads/books/cat/"),
        ("/downloads/books/maths/", "/downloads/books/maths/../it/"),
    ],
)
def test_unlicensed_or_foreign_links_are_left_out(old: str, new: str) -> None:
    a, _ = make(PAGE.replace(old, new))
    with pytest.raises(SourceError) as e:
        a.get_work(KEY)
    assert e.value.code == "not_found"


def test_a_page_without_books_is_a_parse_error() -> None:
    a, _ = make("<html><body>moved</body></html>")
    with pytest.raises(SourceError) as e:
        a.search("mathematics", 1, languages=["en"])
    assert e.value.code == "parse_error"


def test_the_list_is_reread_after_a_day_and_the_old_one_serves_on_failure() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    assert keys(a, "mathematics", ["en"])
    clock.now += defaults.SIYAVULA_CATALOG_TTL_S + 1
    http.fail(CATALOG_URL, SourceError("unavailable", "down"))
    assert keys(a, "mathematics", ["en"])
    assert len(http.calls) == 2


def test_bad_key_is_not_found_without_request() -> None:
    a, http = make()
    for fn in (a.get_work, a.book_file):
        with pytest.raises(SourceError) as e:
            fn("../x")
        assert e.value.code == "not_found"
    assert http.calls == []


def test_book_file_is_downloaded_with_the_ticket(tmp_path: Path) -> None:
    a, http = make()
    ref = a.book_file(KEY)
    assert ref == FileRef(PDF, "pdf")
    ticket = Ticket(Priority.VIEW)
    dest = tmp_path / "b.pdf"
    assert a.fetch_book(ref, dest, max_bytes=defaults.PDF_MAX_BYTES, ticket=ticket) == dest.stat().st_size
    assert http.calls[-1].ticket is ticket and http.calls[-1].host_classes == ("files",)


@pytest.mark.parametrize(
    "ref",
    [
        FileRef("https://evil.example/downloads/books/maths/a.pdf", "pdf"),
        FileRef(f"{ORIGIN}/downloads/books/it/a.pdf", "pdf"),
        FileRef(PDF, "epub"),
    ],
)
def test_foreign_file_links_are_refused(tmp_path: Path, ref: FileRef) -> None:
    a, http = make()
    with pytest.raises(SourceError):
        a.fetch_book(ref, tmp_path / "b", max_bytes=10_000, ticket=Ticket(Priority.VIEW))
    assert http.calls == []


def test_a_download_that_is_not_a_pdf_is_removed(tmp_path: Path) -> None:
    a, http = make()
    http.add("GET", PDF, FakeResponse(body=b"<html>no</html>", media_type="text/html"))
    dest = tmp_path / "b.pdf"
    with pytest.raises(SourceError):
        a.fetch_book(FileRef(PDF, "pdf"), dest, max_bytes=10_000, ticket=Ticket(Priority.VIEW))
    assert not dest.exists()


def test_cover_passes_the_ticket_and_refuses_other_links() -> None:
    a, http = make()
    ticket = Ticket(Priority.INTERACTIVE)
    assert a.fetch_cover(COVER, ticket=ticket).media_type == "image/jpeg"
    assert http.calls[-1].ticket is ticket
    for url in (f"{ORIGIN}/static/common/files/books/../x.jpg", "https://evil.example/a.jpg", PDF):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(url, ticket=ticket)
        assert e.value.code == "forbidden_host"


def test_nothing_else_is_supported() -> None:
    a = SiyavulaAdapter()
    assert a.resolve_url(PDF) is None
    with pytest.raises(SourceError) as e:
        a.latest(1)
    assert e.value.code == "capability"
    a.configure({})
    with pytest.raises(ValueError):
        a.configure({"x": 1})
