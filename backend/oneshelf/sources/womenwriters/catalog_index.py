"""The book index: the site's three lists of its own editions -> one SQLite row per book.

``wr-copy.html`` gives the books whose US copyright has expired; ``wr-type.html`` (one category per book) and
``wr-LCSUB.html`` (subject headings) say which of them are children's or religious books, which are left out.
Three requests, 5 s apart, at BACKGROUND priority; written to a scratch database and swapped in atomically. An
index older than ``WOMENWRITERS_INDEX_MAX_AGE_S`` is built again while the old one keeps answering.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources import html as h
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket

log = logging.getLogger("oneshelf.womenwriters")

_BUILDING_RETRY_AFTER_S = 30
_FAILURE_RETRY_AFTER_S = 600
SITE = "https://digital.library.upenn.edu/women"
KEY = re.compile(r"(?!\.)[A-Za-z0-9_.-]{1,80}(?:/(?!\.)[A-Za-z0-9_.-]{1,80}){1,3}")
_BOOK_URL = re.compile(rf"https?://digital\.library\.upenn\.edu/women/({KEY.pattern})\.html(?:#.*)?")
_WORDS = re.compile(r"[^a-z0-9]+")
_ANCHOR = re.compile(r"<a\s+name=\"([^\"]*)\"\s*>", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")
_BY = re.compile(r"^\s*(?:by|edited by)\s+(.+?)(?:;|\.\s{2,}|\.\s*$)", re.DOTALL)
_SCHEMA = """
CREATE TABLE meta (built_at REAL NOT NULL);
CREATE TABLE books (key TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT, published TEXT NOT NULL,
                    search TEXT NOT NULL);
"""


def fold(text: str) -> str:
    return " ".join(_WORDS.sub(" ", text.casefold().replace("'", "").replace("’", "")).split())


def book_key(url: str) -> str | None:
    found = _BOOK_URL.fullmatch(url.strip())
    return None if found is None else found.group(1)


@dataclass(frozen=True)
class Book:
    key: str
    title: str
    author: str | None
    published: str  # the list's line about authors and editions


def _books(fragment: str) -> Iterator[Book]:
    """The ``<li><a href=…><cite>Title</cite></a> by …`` items of a piece of a list."""
    for item in h.parse(fragment).css("li"):
        link = item.css_first("a")
        cite = None if link is None else link.css_first("cite")
        key = None if link is None else book_key(link.attributes.get("href") or "")
        title = h.text(cite)
        if key is None or not title:
            continue
        line = item.text(strip=False).replace("\xa0", " ").strip()
        rest = line.split(title, 1)[-1] if title in line else line
        found = _BY.match(rest)
        author = " ".join(found.group(1).split()) if found else None
        yield Book(key, title, author, " ".join(rest.split()))


def _categories(page: str) -> dict[str, str]:
    """``{key: category}`` of wr-type.html."""
    parts = _ANCHOR.split(page)
    return {b.key: name for name, body in zip(parts[1::2], parts[2::2], strict=False) for b in _books(body)}


def _subjects(page: str) -> dict[str, list[str]]:
    """``{key: subject headings}`` of wr-LCSUB.html: ``<li>Heading<ul><li>book…``."""
    out: dict[str, list[str]] = {}
    for item in h.parse(page).css("li"):
        heading = " ".join(
            "".join(c.text_content or "" for c in item.iter(include_text=True) if c.tag == "-text").split()
        )
        books = [c for c in item.iter() if c.tag == "ul"]
        if heading and books:
            for book in _books(books[0].html or ""):
                out.setdefault(book.key, []).append(heading)
    return out


def _public_domain(book: Book) -> bool:
    line = book.published
    if "not renewed" in line or "permission" in line:
        return False
    years = [int(y) for y in _YEAR.findall(line)]
    return not years or min(years) <= defaults.WOMENWRITERS_PD_LAST_YEAR


def select_books(copyright_page: str, type_page: str, subject_page: str) -> list[Book]:
    """The books to list. Raises when a list is not what it was, so a changed page never lets a book through
    unchecked (children's books are left out by owner rule)."""
    parts = _ANCHOR.split(copyright_page)
    expired = "".join(
        body for name, body in zip(parts[1::2], parts[2::2], strict=False) if name == "Copyright expired"
    )
    categories, subjects = _categories(type_page), _subjects(subject_page)
    if defaults.WOMENWRITERS_CHECK_CATEGORIES - set(categories.values()) or not subjects:
        raise SourceError("parse_error", "the lists of categories and subjects have changed")
    title_rule = re.compile(defaults.WOMENWRITERS_SKIP_TITLES, re.IGNORECASE)
    subject_rule = re.compile(defaults.WOMENWRITERS_SKIP_SUBJECTS, re.IGNORECASE)
    out: dict[str, Book] = {}
    for book in _books(expired):
        headings = " ; ".join(subjects.get(book.key, []))
        if (
            book.key not in categories  # not classified: cannot tell what it is
            or categories[book.key] in defaults.WOMENWRITERS_SKIP_CATEGORIES
            or book.key in defaults.WOMENWRITERS_SKIP_BOOKS
            or title_rule.search(f"{book.title} {book.published}")
            or subject_rule.search(f"{headings} ; {book.title}")
            or not _public_domain(book)
        ):
            continue
        out[book.key] = book
    return list(out.values())


class CatalogIndex:
    def __init__(
        self,
        path: Path | None,
        http: HttpClientLike,
        *,
        clock: Callable[[], float] = time.time,
        work_dir: Path | None = None,
    ) -> None:
        self.path = path
        self._work_dir = work_dir
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._built_at: float | None = None  # of the index on hand (read once, then remembered)

    @property
    def building(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    @property
    def ready(self) -> bool:
        return self.path is not None and self.path.exists()

    def _fresh(self) -> bool:
        if not self.ready:
            return False
        if self._built_at is None:
            try:
                with self._reader() as db:
                    self._built_at = float(db.execute("SELECT built_at FROM meta").fetchone()[0])
            except sqlite3.DatabaseError as e:
                if e.sqlite_errorcode not in (sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_CORRUPT):
                    raise
                log.warning("Women Writers index is damaged, building it again: %s", e)
                if self.path is not None:
                    self.path.unlink(missing_ok=True)
                return False
        return self._clock() - self._built_at < defaults.WOMENWRITERS_INDEX_MAX_AGE_S

    def _recent_failure(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < _FAILURE_RETRY_AFTER_S

    def ensure(self) -> None:
        """Start a build when the index is missing or old; raise ``catalog_building`` / ``unavailable`` when
        there is nothing to answer from yet."""
        if self._fresh():
            return
        self.start()
        if self.ready:
            return
        if self._recent_failure():
            raise SourceError(
                "unavailable", "the Women Writers lists failed", retry_after=_FAILURE_RETRY_AFTER_S
            )
        raise SourceError(
            "catalog_building", "building the catalogue index", retry_after=_BUILDING_RETRY_AFTER_S
        )

    def start(self, *, force: bool = False) -> bool:
        with self._lock:
            if (
                self.path is None
                or self.building
                or (not force and (self._fresh() or self._recent_failure()))
            ):
                return False
            self._thread = threading.Thread(target=self._build_safely, name="womenwriters-index", daemon=True)
            self._thread.start()
            return True

    def wait(self, timeout: float) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout)
        return self.ready and not self.building

    # ---- building --------------------------------------------------------------------------
    def _build_safely(self) -> None:
        try:
            self._build()
            self._failed_at = None
        except Exception as e:  # noqa: BLE001  (a failed build must not kill the server; reported via search)
            self._failed_at = self._clock()
            log.warning("Women Writers index build failed: %s", e)

    def _build(self) -> None:
        assert self.path is not None  # noqa: S101  (start() refuses without one)
        folder = build_io.empty_dir(self._work_dir, self.path.parent)
        tmp = folder / f"{self.path.name}.tmp.{os.getpid()}"
        ticket = Ticket(Priority.BACKGROUND)
        pages = [
            self._http.get_text(f"{SITE}/{name}", priority=ticket, accept="text/html")
            for name in ("wr-copy.html", "wr-type.html", "wr-LCSUB.html")
        ]
        books = select_books(*pages)
        if not books:
            raise SourceError("parse_error", "no books on the lists")  # keep the old index
        try:
            tmp.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp)
            try:
                db.executescript(_SCHEMA)
                db.execute("INSERT INTO meta(built_at) VALUES (?)", (self._clock(),))
                db.executemany(
                    "INSERT INTO books(key, title, author, published, search) VALUES (?,?,?,?,?)",
                    [
                        (b.key, b.title, b.author, b.published, fold(f"{b.title} {b.author or ''}"))
                        for b in books
                    ],
                )
                db.commit()
                db.close()
                build_io.install(tmp, self.path)  # atomic swap
            finally:
                db.close()
            self._built_at = None
        finally:
            tmp.unlink(missing_ok=True)

    # ---- reading ---------------------------------------------------------------------------
    @contextmanager
    def _reader(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        try:
            yield db
        finally:
            db.close()

    def matching(self, words: list[str]) -> list[Book]:
        """The books whose title and author contain all of ``words``, in the site's (title) order."""
        where = " AND ".join(["instr(search, ?) > 0"] * len(words))
        with self._reader() as db:
            found = db.execute(
                f"SELECT key, title, author, published FROM books WHERE {where} ORDER BY rowid",  # noqa: S608
                words,
            )
            return [Book(*r) for r in found]

    def book(self, key: str) -> Book | None:
        with self._reader() as db:
            row = db.execute(
                "SELECT key, title, author, published FROM books WHERE key = ?", (key,)
            ).fetchone()
            return None if row is None else Book(*row)

    def count(self) -> int:
        with self._reader() as db:
            return int(db.execute("SELECT count(*) FROM books").fetchone()[0])
