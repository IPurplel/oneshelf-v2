"""The book index: the site's two author lists -> one SQLite row per listed book.

A book is one list item with at least one HTML edition; its key is the first one's path without ``.html``. Items
with no link (titles the site says are still in copyright) or only a text or PDF file are not listed. Two
requests at BACKGROUND priority; written to a scratch database and swapped in atomically. An index older than
``PGAU_INDEX_MAX_AGE_S`` is built again while the old one keeps answering.
"""

from __future__ import annotations

import json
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

log = logging.getLogger("oneshelf.pgau")

_BUILDING_RETRY_AFTER_S = 30
_FAILURE_RETRY_AFTER_S = 600
SITE = "https://gutenberg.net.au"
LISTS = ("plusfifty-a-m.html", "plusfifty-n-z.html")
KEY = re.compile(r"ebooks\d{0,2}/[A-Za-z0-9_-]{1,40}")
_BOOK_PATH = re.compile(rf"/?({KEY.pattern})\.html?(?:#.*)?")
_BOOK_URL = re.compile(rf"https?://(?:www\.)?gutenberg\.net\.au/({KEY.pattern})\.html?(?:#.*)?")
_EPUB_PATH = re.compile(r"/epub-ebooks/[^/?#\\]{1,200}\.epub")
_FORMATS = frozenset({"TEXT", "TXT", "HTML", "HTM", "EPUB", "MOBI", "PDF", "ZIP"})
_VOLUME = re.compile(r"(?:VOL(?:UME|\.)?|PART|BOOK)\s*(?:\d+|[IVX]+)", re.IGNORECASE)
_SURNAME = re.compile(r"(?:Mc|Mac|de|O')?[A-Z]{2,}")
_DIED = re.compile(r"-\s*(?:c\.\s*)?(\d{4})\s*\??\)")
_DATES = re.compile(r"\s*(?:\([^()]*\d[^()]*\)|\[.*)", re.DOTALL)  # years, and [notes]
# bold headings inside an author's list that are not a name
_SECTION = re.compile(r"FICTION|TITLES|STORIES|NOVELS|VERSE|WORKS|this author")
_YEAR = re.compile(r"\s*\((1[5-9]\d\d|20\d\d)\??\)\s*$")
_WORDS = re.compile(r"[^a-z0-9]+")
_SCHEMA = """
CREATE TABLE meta (built_at REAL NOT NULL);
CREATE TABLE books (key TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT, year TEXT, epub TEXT,
                    volumes TEXT NOT NULL, search TEXT NOT NULL);
CREATE TABLE units (key TEXT PRIMARY KEY, book TEXT NOT NULL);
"""


def fold(text: str) -> str:
    return " ".join(_WORDS.sub(" ", text.casefold().replace("'", "").replace("’", "")).split())


def book_key(url: str) -> str | None:
    found = _BOOK_URL.fullmatch(url.strip())
    return None if found is None else found.group(1)


def epub_path(path: str) -> str | None:
    return path if _EPUB_PATH.fullmatch(path) and ".." not in path else None


@dataclass(frozen=True)
class Book:
    key: str
    title: str
    author: str | None
    year: str | None
    epub: str | None  # path of the site's own EPUB, for a book of one volume
    volumes: tuple[tuple[str, str], ...]  # (key, label) of each HTML file


def _item(node: h.Node) -> tuple[str, list[tuple[str, str]], str | None]:
    """A list item's title, its (key, label) HTML files and its EPUB path."""
    words: list[str] = []
    files: dict[str, str] = {}
    epubs: list[str] = []
    done = False

    def walk(parent: h.Node) -> None:
        nonlocal done
        for child in parent.iter(include_text=True):
            tag = child.tag
            if tag == "-text":
                if not done:
                    words.append(child.text_content or "")
            elif tag == "a":
                href = (child.attributes.get("href") or "").strip()
                label = h.text(child)
                if not href:
                    walk(child)
                    continue
                volume = _VOLUME.fullmatch(label.strip("- "))
                found = _BOOK_PATH.fullmatch(href)
                if found:
                    files.setdefault(found.group(1), label.strip("- ") if volume else "")
                elif epub_path(href):
                    epubs.append(href)
                if volume or label.strip("- ").upper() in _FORMATS:
                    done = True
                elif not done:
                    words.append(child.text(strip=False))
            elif tag == "br":
                done = done or bool("".join(words).strip())
            elif tag is not None and tag not in ("ul", "ol") and not tag.startswith(("-", "_", "!")):
                walk(child)

    walk(node)
    title = " ".join("".join(words).replace("\xa0", " ").split()).strip(" -–—([:.,")
    return title, list(files.items()), epubs[0] if len(epubs) == 1 else None


def parse_list(page: str) -> Iterator[Book]:
    """The books of one author list. An author heading is a bold name outside any list item."""
    author: str | None = None
    died = 0
    for node in h.parse(page).css("b, li"):
        if node.tag == "b":
            parent = node.parent
            while parent is not None and parent.tag != "li":
                parent = parent.parent
            name = h.text(node)
            if parent is None and _SURNAME.search(name) and not _SECTION.search(name):
                found = _DIED.search(name)
                died = int(found.group(1)) if found else 0
                author = None if name.startswith("ANONYMOUS") else _DATES.sub("", name) or None
            continue
        title, files, epub = _item(node)
        if not title or not files or died > defaults.PGAU_LAST_DEATH_YEAR:
            continue
        year = _YEAR.search(title)
        yield Book(
            key=files[0][0],
            title=_YEAR.sub("", title) or title,
            author=author,
            year=year.group(1) if year else None,
            epub=epub if len(files) == 1 else None,
            volumes=tuple(files),
        )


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
                log.warning("Gutenberg Australia index is damaged, building it again: %s", e)
                if self.path is not None:
                    self.path.unlink(missing_ok=True)
                return False
        return self._clock() - self._built_at < defaults.PGAU_INDEX_MAX_AGE_S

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
                "unavailable", "the Gutenberg Australia lists failed", retry_after=_FAILURE_RETRY_AFTER_S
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
            self._thread = threading.Thread(target=self._build_safely, name="pgau-index", daemon=True)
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
            log.warning("Gutenberg Australia index build failed: %s", e)

    def _list(self, name: str) -> str:
        data = self._http.get_bytes(
            f"{SITE}/{name}", priority=Ticket(Priority.BACKGROUND), max_bytes=h.HTML_MAX_BYTES
        ).data
        return data.decode("cp1252", errors="replace")

    def _build(self) -> None:
        assert self.path is not None  # noqa: S101  (start() refuses without one)
        folder = build_io.empty_dir(self._work_dir, self.path.parent)
        tmp = folder / f"{self.path.name}.tmp.{os.getpid()}"
        books: dict[str, Book] = {}
        for name in LISTS:
            found = list(parse_list(self._list(name)))
            if not found:
                raise SourceError("parse_error", "no books on an author list")  # keep the old index
            for book in found:
                books.setdefault(book.key, book)
        try:
            tmp.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp)
            try:
                db.executescript(_SCHEMA)
                db.execute("INSERT INTO meta(built_at) VALUES (?)", (self._clock(),))
                for b in books.values():
                    db.execute(
                        "INSERT INTO books(key, title, author, year, epub, volumes, search) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (b.key, b.title, b.author, b.year, b.epub, json.dumps(b.volumes),
                         fold(f"{b.title} {b.author or ''}")),
                    )  # fmt: skip
                    db.executemany(
                        "INSERT OR IGNORE INTO units(key, book) VALUES (?,?)",
                        [(key, b.key) for key, _ in b.volumes],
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

    @staticmethod
    def _row(r: tuple[str, str, str | None, str | None, str | None, str]) -> Book:
        return Book(r[0], r[1], r[2], r[3], r[4], tuple((k, label) for k, label in json.loads(r[5])))

    def matching(self, words: list[str]) -> list[Book]:
        """The books whose title and author contain all of ``words``: those holding them as a whole
        ("she" before "sheep") first, then the site's (author) order."""
        where = " AND ".join(["instr(search, ?) > 0"] * len(words))
        with self._reader() as db:
            found = db.execute(
                f"SELECT key, title, author, year, epub, volumes FROM books WHERE {where} "  # noqa: S608
                "ORDER BY instr(' ' || search || ' ', ?) = 0, rowid",
                [*words, f" {' '.join(words)} "],
            )
            return [self._row(r) for r in found]

    def book(self, key: str) -> Book | None:
        with self._reader() as db:
            row = db.execute(
                "SELECT key, title, author, year, epub, volumes FROM books WHERE key = ?", (key,)
            ).fetchone()
            return None if row is None else self._row(row)

    def book_of_unit(self, key: str) -> Book | None:
        with self._reader() as db:
            row = db.execute("SELECT book FROM units WHERE key = ?", (key,)).fetchone()
        return None if row is None else self.book(row[0])

    def unit_of_epub(self, path: str) -> str | None:
        with self._reader() as db:
            row = db.execute("SELECT key FROM books WHERE epub = ?", (path,)).fetchone()
        return None if row is None else str(row[0])

    def count(self) -> int:
        with self._reader() as db:
            return int(db.execute("SELECT count(*) FROM books").fetchone()[0])
