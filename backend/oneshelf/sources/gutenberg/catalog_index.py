"""Gutenberg catalogue index: ``pg_catalog.csv.gz`` -> SQLite FTS5, built in the background (DB-SEARCH-002).

The feed is downloaded at BACKGROUND priority through SourceHttp (robots-checked, governed), parsed into a
temporary file and swapped in atomically, so searches never see a half-built index. One builder thread at a
time (single-flight, PERF-CACHE-004). An existing index keeps answering while a stale one is rebuilt.
"""

from __future__ import annotations

import csv
import gzip
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket

log = logging.getLogger("oneshelf.gutenberg")

CATALOG_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"
PAGE_SIZE = 20
BUILDING_RETRY_AFTER_S = 30
FAILURE_RETRY_AFTER_S = 60
_TERM = re.compile(r"\w+", re.UNICODE)

_SCHEMA = """
CREATE TABLE books (num INTEGER PRIMARY KEY, title TEXT NOT NULL, authors TEXT NOT NULL,
                    languages TEXT NOT NULL, subjects TEXT NOT NULL);
CREATE VIRTUAL TABLE books_fts USING fts5(title, authors, subjects,
                                          tokenize='unicode61 remove_diacritics 2');
"""


@dataclass(frozen=True)
class BookRow:
    num: int
    title: str
    authors: str
    languages: tuple[str, ...]
    subjects: str


def _row(r: sqlite3.Row) -> BookRow:
    return BookRow(
        int(r["num"]),
        r["title"],
        r["authors"],
        tuple(x for x in r["languages"].split(";") if x),
        r["subjects"],
    )


class CatalogIndex:
    def __init__(
        self,
        path: Path,
        http: HttpClientLike,
        *,
        clock: Callable[[], float] = time.time,
        work_dir: Path | None = None,
    ) -> None:
        self.path = path
        self._work_dir = path.parent if work_dir is None else work_dir
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._built_at: float | None = None
        self._failed_at: float | None = None

    # ---- state -----------------------------------------------------------------------------
    @property
    def building(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    def _age(self) -> float | None:
        if not self.path.exists():
            return None
        built = self._built_at if self._built_at is not None else self.path.stat().st_mtime
        return self._clock() - built

    def ensure(self) -> None:
        """Start a (re)build when the index is missing or older than GUTENBERG_CATALOG_MAX_AGE_S, then raise
        ``catalog_building`` / ``unavailable`` when there is nothing to answer from yet."""
        age = self._age()
        if age is None or age > defaults.GUTENBERG_CATALOG_MAX_AGE_S:
            self.start()
        if age is None:
            if self._recent_failure():
                raise SourceError(
                    "unavailable",
                    "the Gutenberg catalogue could not be downloaded",
                    retry_after=FAILURE_RETRY_AFTER_S,
                )
            raise SourceError(
                "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
            )

    def _recent_failure(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < FAILURE_RETRY_AFTER_S

    def start(self, *, force: bool = False) -> bool:
        """Start the single builder thread; False when one is running (or a failure is still cooling off)."""
        with self._lock:
            if self.building or (not force and self._recent_failure()):
                return False
            self._thread = threading.Thread(target=self._build_safely, name="gutenberg-index", daemon=True)
            self._thread.start()
            return True

    def wait(self, timeout: float) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout)
        return self.path.exists() and not self.building

    # ---- building --------------------------------------------------------------------------
    def _build_safely(self) -> None:
        try:
            self._build()
            self._failed_at = None
        except Exception as e:  # noqa: BLE001  (a failed build must not kill the server; reported via search)
            self._failed_at = self._clock()
            log.warning("gutenberg catalogue build failed: %s", e)

    def _build(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._work_dir.mkdir(parents=True, exist_ok=True)
        tmp_gz = self._work_dir / (self.path.name + ".csv.gz.tmp")
        tmp_db = self._work_dir / (self.path.name + ".tmp")
        try:
            self._http.download(
                CATALOG_URL, tmp_gz, priority=Ticket(Priority.BACKGROUND), max_bytes=defaults.BOOK_MAX_BYTES
            )
            tmp_db.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp_db)
            try:
                db.executescript(_SCHEMA)
                with gzip.open(tmp_gz, "rt", encoding="utf-8", newline="") as fh:
                    for r in csv.DictReader(fh):
                        if (r.get("Type") or "").strip() != "Text":
                            continue
                        num = (r.get("Text#") or "").strip()
                        if not num.isdigit():
                            continue
                        langs = (
                            ";"
                            + ";".join(
                                x.strip().lower() for x in (r.get("Language") or "").split(";") if x.strip()
                            )
                            + ";"
                        )
                        row = (
                            int(num),
                            (r.get("Title") or "").strip(),
                            (r.get("Authors") or "").strip(),
                            langs,
                            (r.get("Subjects") or "").strip(),
                        )
                        db.execute("INSERT INTO books VALUES (?,?,?,?,?)", row)
                        db.execute(
                            "INSERT INTO books_fts(rowid, title, authors, subjects) VALUES (?,?,?,?)",
                            (row[0], row[1], row[2], row[4]),
                        )
                db.commit()
                if db.execute("SELECT 1 FROM books LIMIT 1").fetchone() is None:
                    raise SourceError("parse_error", "the catalogue lists no books")  # keep the old index
            finally:
                db.close()
            build_io.install(tmp_db, self.path)  # atomic swap
            self._built_at = self._clock()
        finally:
            tmp_gz.unlink(missing_ok=True)
            tmp_db.unlink(missing_ok=True)

    # ---- reading ---------------------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def count(self) -> int:
        db = self._connect()
        try:
            return int(db.execute("SELECT count(*) FROM books").fetchone()[0])
        finally:
            db.close()

    def get(self, num: int) -> BookRow | None:
        db = self._connect()
        try:
            r = db.execute("SELECT * FROM books WHERE num = ?", (num,)).fetchone()
            return None if r is None else _row(r)
        finally:
            db.close()

    def search(self, query: str, languages: list[str], page: int) -> tuple[list[BookRow], bool]:
        terms = _TERM.findall(query)
        if not terms:
            return [], False
        match = " ".join(f'"{t}"*' for t in terms)
        langs = sorted({x.lower().split("-")[0] for x in languages if x})
        sql = (
            "SELECT books.* FROM books_fts JOIN books ON books.num = books_fts.rowid WHERE books_fts MATCH ?"
        )
        args: list[object] = [match]
        if langs:
            sql += " AND (" + " OR ".join("books.languages LIKE ?" for _ in langs) + ")"
            args += [f"%;{x};%" for x in langs]
        sql += " ORDER BY bm25(books_fts, 5.0, 2.0, 1.0), books.num LIMIT ? OFFSET ?"
        args += [PAGE_SIZE + 1, (page - 1) * PAGE_SIZE]
        db = self._connect()
        try:
            rows = [_row(r) for r in db.execute(sql, args).fetchall()]
        finally:
            db.close()
        return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE

    def latest(self, page: int) -> tuple[list[BookRow], bool]:
        """Newest first = highest ebook number; same fetch-one-extra paging as ``search``."""
        db = self._connect()
        try:
            rows = [
                _row(r)
                for r in db.execute(
                    "SELECT * FROM books ORDER BY num DESC LIMIT ? OFFSET ?",
                    (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE),
                ).fetchall()
            ]
        finally:
            db.close()
        return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE
