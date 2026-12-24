"""MIT OpenCourseWare textbooks (English, CC BY-NC-SA): whole books as PDF from ``ocw.mit.edu``.

The list is small and fixed here: OCW's own "Open Textbooks" search runs on another host, so each entry was
read from its course's download page (``docs/source-ledger/mitocw.md``). Search, work and catalogue make no
request; only the book's PDF is fetched, through the injected ``HttpClientLike`` (egress policy, robots gate and
governor sit below it). No covers: the course pictures carry their own rights.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    HttpClientLike,
    Listing,
    PageDescriptor,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

_HOST = "ocw.mit.edu"
ORIGIN = f"https://{_HOST}"
_PAGE_SIZE = 20
_MAX_SEARCH_PAGE = 50
_COURSE_PATH = re.compile(r"^/courses/([a-z0-9-]{1,120})(?:/.*)?$")
_PDF_MAGIC = b"%PDF-"


@dataclass(frozen=True)
class _Book:
    course: str
    file: str
    title: str
    authors: str
    subject: str
    about: str
    licence: str = "CC BY-NC-SA 4.0"

    @property
    def pdf_url(self) -> str:
        return f"{ORIGIN}/courses/{self.course}/{self.file}"


_EE = "Electrical engineering"
_CS = "Computer science"
_BOOKS: dict[str, _Book] = {
    b.course: b
    for b in (
        _Book(
            "res-18-001-calculus-fall-2023",
            "mitres_18_001_f17_full_book.pdf",
            "Calculus",
            "Gilbert Strang",
            "Mathematics",
            "Single-variable and multivariable calculus with applications (third edition).",
        ),
        _Book(
            "18-013a-calculus-with-applications-spring-2005",
            "mit18_013a_s05_textbook.pdf",
            "Calculus with Applications",
            "Daniel J. Kleitman",
            "Mathematics",
            "One-variable and multivariable calculus taught together, with numerical methods.",
        ),
        _Book(
            "6-042j-mathematics-for-computer-science-spring-2015",
            "mit6_042js15_textbook.pdf",
            "Mathematics for Computer Science",
            "Eric Lehman, F. Thomson Leighton, Albert R. Meyer",
            f"Mathematics, {_CS}",
            "Discrete mathematics: proofs, number theory, graphs, counting and probability.",
            "CC BY-NC-SA 3.0",
        ),
        _Book(
            "res-6-004-principles-of-computer-system-design-an-introduction-spring-2009",
            "mitres6_033_s09_textbook.pdf",
            "Principles of Computer System Design: An Introduction, Part II",
            "Jerome H. Saltzer, M. Frans Kaashoek",
            _CS,
            "Chapters 7 to 11 only (Part I is a printed book): networks, fault tolerance, atomicity, "
            "consistency and security.",
            "CC BY-NC-SA 3.0",
        ),
        _Book(
            "6-050j-information-and-entropy-spring-2008",
            "80c7258fd6bc5780797975eabb6fd747_MIT6_050JS08_textbook.pdf",
            "Information and Entropy",
            "Paul Penfield",
            f"{_EE}, {_CS}, Physics",
            "Bits, codes, compression and noise, leading to entropy in physical systems.",
        ),
        _Book(
            "6-241j-dynamic-systems-and-control-spring-2011",
            "mit6_24js11_coursetextbook.pdf",
            "Lectures on Dynamic Systems and Control",
            "Mohammed Dahleh, Munther A. Dahleh, George Verghese",
            f"{_EE}, Control",
            "Linear algebra, state-space models, stability, reachability and feedback.",
        ),
        _Book(
            "6-262-discrete-stochastic-processes-spring-2011",
            "6_262_s_11_coursetextbookpdf.pdf",
            "Stochastic Processes: Theory for Applications (draft)",
            "Robert G. Gallager",
            "Mathematics, Probability",
            "Poisson processes, Markov chains, renewal theory and random walks. Draft of December 2013.",
        ),
        _Book(
            "8-01sc-classical-mechanics-fall-2016",
            "mit801sc_f16_coursetextbook.pdf",
            "Classical Mechanics",
            "Peter Dourmashkin",
            "Physics",
            "Newton's laws, energy, momentum and rotation, with worked examples.",
        ),
        _Book(
            "res-6-001-electromagnetic-fields-and-energy-spring-2008",
            "res_6_001_s_08coursetextbook.pdf",
            "Electromagnetic Fields and Energy",
            "Hermann A. Haus, James R. Melcher",
            f"{_EE}, Physics",
            "Electromagnetic field theory from Maxwell's equations.",
        ),
        _Book(
            "res-6-001-continuum-electromechanics-spring-2009",
            "cem_100_full.pdf",
            "Continuum Electromechanics",
            "James R. Melcher",
            f"{_EE}, Physics",
            "Electromagnetic fields together with continuum mechanics and energy conversion.",
        ),
        _Book(
            "res-6-002-electromagnetic-field-theory-a-problem-solving-approach-spring-2008",
            "res6_002_s_08_coursetextbook.pdf",
            "Electromagnetic Field Theory: A Problem Solving Approach",
            "Markus Zahn",
            f"{_EE}, Physics",
            "Electromagnetic field theory through worked examples, from static charges to waves.",
        ),
        _Book(
            "res-6-003-electromechanical-dynamics-spring-2009",
            "res_6_003_s09_coursetextbook.pdf",
            "Electromechanical Dynamics",
            "Herbert H. Woodson, James R. Melcher",
            f"{_EE}, Physics",
            "Electromagnetic fields interacting with media in motion (three parts in one file).",
        ),
        _Book(
            "6-013-electromagnetics-and-applications-spring-2009",
            "mit6_013_s09_coursetextbook.pdf",
            "Electromagnetics and Applications",
            "David H. Staelin",
            f"{_EE}, Physics",
            "Fields, circuits, waves, antennas and their engineering uses.",
        ),
        _Book(
            "res-6-010-electronic-feedback-systems-spring-2013",
            "res6_010_s_13_coursetextbook.pdf",
            "Operational Amplifiers: Theory and Practice",
            "James K. Roberge",
            f"{_EE}, Electronics",
            "Feedback, stability, compensation and analog circuit design with operational amplifiers.",
        ),
        _Book(
            "res-6-011-the-art-of-insight-in-science-and-engineering-mastering-complexity-fall-2014",
            "mitres_6-011_f14_textbook.pdf",
            "The Art of Insight in Science and Engineering: Mastering Complexity",
            "Sanjoy Mahajan",
            "Science, Engineering, Physics",
            "Estimation and approximation: how to reason about complex problems.",
        ),
    )
}


def _norm(s: str) -> str:
    decomposed = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _listing(b: _Book) -> Listing:
    return Listing(
        source_key=b.course,
        title=b.title,
        description=f"{b.licence} · MIT OpenCourseWare · {b.subject} — {b.about}",
        creator=b.authors,
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=None,
        source_url=f"{ORIGIN}/courses/{b.course}/",
    )


def _book(key: str) -> _Book:
    book = _BOOKS.get(key)
    if book is None:
        raise SourceError("not_found", "no such MIT OpenCourseWare textbook")
    return book


class MitOcwAdapter:
    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.MITOCW_HOSTS, defaults.MITOCW_CLASSES
        )
        self.info = SourceInfo(
            id="mitocw",
            name="MIT OpenCourseWare",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{ORIGIN}/",
            attribution="MIT OpenCourseWare (ocw.mit.edu) and each book's authors — CC BY-NC-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["mitocw"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("MIT OpenCourseWare has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        return ("ok", None) if self._http is not None else ("unavailable", "no HTTP client bound")

    # ---- the local list --------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if not query.strip() or not 1 <= page <= _MAX_SEARCH_PAGE:
            return SearchResult((), None)
        if languages and "en" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        key = self.resolve_url(query)
        if key is not None:
            hits = [_BOOKS[key]]
        else:
            words = _norm(query).split()
            hits = [
                b
                for b in _BOOKS.values()
                if all(w in _norm(f"{b.title} {b.authors} {b.subject}") for w in words)
            ]
            hits.sort(key=lambda b: (not all(w in _norm(b.title) for w in words), _norm(b.title)))
        start = (page - 1) * _PAGE_SIZE
        more = len(hits) > start + _PAGE_SIZE
        return SearchResult(
            tuple(_listing(b) for b in hits[start : start + _PAGE_SIZE]), page + 1 if more else None
        )

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        m = _COURSE_PATH.fullmatch(parts.path)
        return m.group(1) if m and m.group(1) in _BOOKS else None

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(_book(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        b = _book(source_key)
        unit = UnitMeta(source_key=b.course, title=b.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- the PDF ---------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(url=_book(unit_key).pdf_url, format="pdf")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "MIT OpenCourseWare textbooks are read as PDF")
        if all(b.pdf_url != ref.url for b in _BOOKS.values()):
            raise SourceError("forbidden_host", "not a listed textbook")
        if self._http is None:
            raise SourceError("unavailable", "MIT OpenCourseWare has no HTTP client bound")
        # a partial file is left where it is: http.download resumes it on the next try
        size = self._http.download(
            ref.url,
            dest,
            priority=ticket,
            max_bytes=min(max_bytes, defaults.PDF_MAX_BYTES),
            on_progress=self.book_progress,
        )
        with dest.open("rb") as f:
            head = f.read(len(_PDF_MAGIC))
        if head != _PDF_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not a PDF")
        return size

    # ---- not supported ---------------------------------------------------------------------
    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "a fixed list has no latest books")

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "MIT OpenCourseWare textbooks have no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "MIT OpenCourseWare textbooks are read as PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "MIT OpenCourseWare textbooks are read as PDF, not as page images")
