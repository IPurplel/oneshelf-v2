"""The OPDS catalogue -> local SQLite index, walked slowly in the background (robots ``Crawl-delay: 10``).

One builder thread reads one catalogue page at a time at BACKGROUND priority and commits it, together with the
pages still to read, so a walk that fails or is cut by a restart resumes where it stopped and searches answer
from what is already there. A transport error does not end the walk: the same page is asked again after a backoff.
An unfinished walk also resumes at startup. Shutdown ends a walk quietly. A stale index keeps answering while it is walked again; books a complete walk no
longer lists are dropped. The books downloaded in the last day (the site's own limit) are kept in memory and
saved to a small JSON file beside the index, in the background and on close.
``path=None`` keeps everything in a temporary directory.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket
from oneshelf.sources.ebookslibres import opds
from oneshelf.sources.fadedpage.catalog_index import fold

log = logging.getLogger("oneshelf.ebookslibres")

ROOT_URL = f"{opds.ORIGIN}/opds/index.php"
BUILDING_RETRY_AFTER_S = 60
ACCEPT = "application/atom+xml"
_DAY_S = 86400.0
_SKIPPABLE = ("not_found", "parse_error", "too_large")  # one bad page does not end a walk (the root does)
_TRANSIENT = ("unavailable", "rate_limited")  # asked again after a backoff
_SCHEMA = """
CREATE TABLE IF NOT EXISTS books (id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL,
    description TEXT NOT NULL, language TEXT NOT NULL, title_key TEXT NOT NULL, author_key TEXT NOT NULL,
    hidden INTEGER NOT NULL, walk INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS pages (url TEXT PRIMARY KEY, hidden INTEGER NOT NULL, state INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value REAL NOT NULL);
"""
_PENDING, _READ, _FAILED = 0, 1, 2
_UPSERT = """
INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?)
ON CONFLICT(id) DO UPDATE SET title=excluded.title, author=excluded.author, description=excluded.description,
    language=excluded.language, title_key=excluded.title_key, author_key=excluded.author_key,
    hidden=CASE WHEN books.walk=excluded.walk THEN max(books.hidden, excluded.hidden) ELSE excluded.hidden END,
    walk=excluded.walk
"""


@dataclass(frozen=True)
class BookRow:
    id: str
    title: str
    author: str
    description: str
    language: str


_COLUMNS = "id, title, author, description, language"


class CatalogIndex:
    def __init__(
        self, path: Path | None, http: HttpClientLike, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self.path = path  # None: a temporary file, made by the first write
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._path_lock = threading.Lock()
        self._claims_path = None if path is None else path.with_name("ebookslibres_downloads.json")
        self._claims = self._load_claims()  # book id -> when it was downloaded
        self._claiming: set[str] = set()  # downloads in flight, counted against the limit
        self._save_lock = threading.Lock()

    def request_stop(self) -> None:
        """Shutdown begins: no further request or backoff; what the walk meets from now on is not a failure."""
        self._stop.set()

    def close(self) -> None:
        """Stop a running walk after the request in flight."""
        self.request_stop()
        t = self._thread
        if t is not None:
            t.join(5.0)
        self._save_claims()
        if self._tmp is not None:
            self._tmp.cleanup()

    # ---- connections -----------------------------------------------------------------------
    @contextmanager
    def _writer(self) -> Iterator[sqlite3.Connection]:
        """One transaction, committed on success."""
        with self._path_lock:
            if self.path is None:
                self._tmp = tempfile.TemporaryDirectory(prefix="ebookslibres-")
                self.path = Path(self._tmp.name) / "ebookslibres_catalog.sqlite"
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # switching a new file to WAL does not wait for another connection, it fails as "locked": one at a time
            with closing(sqlite3.connect(self.path)) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.executescript(_SCHEMA)
        with closing(sqlite3.connect(self.path)) as db, db:
            yield db

    def _query(self, sql: str, args: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
        """Read only; an index that does not exist yet answers nothing."""
        if self.path is None or not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA query_only=1")
            try:
                return db.execute(sql, args).fetchall()
            except sqlite3.OperationalError as e:
                if "no such table" in str(e):
                    return []
                raise

    # ---- state -----------------------------------------------------------------------------
    @property
    def walking(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    def count(self) -> int:
        rows = self._query("SELECT count(*) FROM books WHERE hidden=0")
        return int(rows[0][0]) if rows else 0  # type: ignore[call-overload]

    def _completed_at(self) -> float | None:
        rows = self._query("SELECT value FROM meta WHERE key='completed_at'")
        return float(rows[0][0]) if rows else None  # type: ignore[arg-type]

    @property
    def empty_and_building(self) -> bool:
        return self.walking and self._completed_at() is None and self.count() == 0

    def _recent_failure(self) -> bool:
        return (
            self._failed_at is not None
            and self._clock() - self._failed_at < defaults.EBOOKSLIBRES_CATALOG_RETRY_S
        )

    def require_complete(self) -> None:
        """Nothing was found: until a walk has completed, that is ``catalog_building``, not "no such book"."""
        if self._completed_at() is None:
            self._not_ready()

    def _not_ready(self) -> None:
        if not self.walking and self._recent_failure():
            raise SourceError(
                "unavailable",
                "the Ebooks libres et gratuits catalogue could not be read",
                retry_after=defaults.EBOOKSLIBRES_CATALOG_RETRY_S,
            )
        raise SourceError(
            "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
        )

    def resume_interrupted(self) -> bool:
        """Continue a walk that a restart cut off. A never-started or finished one is left alone, so an unused
        source makes no requests at boot. True when a walk was started."""
        unfinished = self._query("SELECT 1 FROM pages WHERE state=? LIMIT 1", (_PENDING,)) or (
            self._completed_at() is None and self._query("SELECT 1 FROM meta WHERE key='walk'")
        )
        return bool(unfinished) and self.start()

    def ensure(self) -> None:
        """(Re)start the walk when the index is unfinished or stale, then raise ``catalog_building`` /
        ``unavailable`` when there is nothing to answer from yet."""
        done = self._completed_at()
        if done is None or self._clock() - done > defaults.EBOOKSLIBRES_CATALOG_MAX_AGE_S:
            self.start()
        if done is None and not self.count():
            self._not_ready()

    def start(self) -> bool:
        with self._lock:
            if self.walking or self._recent_failure() or self._stop.is_set():
                return False
            self._thread = threading.Thread(target=self._walk_safely, name="ebookslibres-index", daemon=True)
            self._thread.start()
            return True

    def wait(self, timeout: float) -> bool:
        """True when a complete walk is in the index and none is running."""
        t = self._thread
        if t is not None:
            t.join(timeout)
        return not self.walking and self._completed_at() is not None

    # ---- walking ---------------------------------------------------------------------------
    def _walk_safely(self) -> None:
        try:
            self._walk()
            self._failed_at = None
        except Exception as e:  # noqa: BLE001  (a failed walk must not kill the server; reported via search)
            if self._stop.is_set():  # for example the HTTP client closed under the request
                log.debug("ebooks libres et gratuits catalogue walk stopped: %s", e)
                return
            self._failed_at = self._clock()
            log.warning("ebooks libres et gratuits catalogue walk failed: %s", e)

    def _begin(self) -> int:
        """The number of the walk to work on: the unfinished one, else a new one starting at the root."""
        with self._writer() as db:
            row = db.execute("SELECT value FROM meta WHERE key='walk'").fetchone()
            walk = int(row[0]) if row else 0
            if db.execute("SELECT 1 FROM pages WHERE state=?", (_PENDING,)).fetchone() is None:
                walk += 1
                db.execute("DELETE FROM pages")
                db.execute("INSERT INTO pages VALUES (?, 0, ?)", (ROOT_URL, _PENDING))
                db.execute("INSERT OR REPLACE INTO meta VALUES ('walk', ?)", (walk,))
        return walk

    def _walk(self) -> None:
        walk = self._begin()
        failures = 0  # in a row, of the page at the head of the queue
        while not self._stop.is_set():
            pending = self._query(
                "SELECT url, hidden FROM pages WHERE state=? ORDER BY rowid LIMIT 1", (_PENDING,)
            )
            if not pending:
                self._finish(walk)
                return
            url, hidden = str(pending[0][0]), bool(pending[0][1])
            try:
                text = self._http.get_text(url, priority=Ticket(Priority.BACKGROUND), accept=ACCEPT)
                page = opds.parse(text, url)
                if url == ROOT_URL and not page.links:
                    raise SourceError("parse_error", "the OPDS root lists no catalogue page")
            except SourceError as e:
                if self._stop.is_set():
                    return  # the page stays pending: the next start asks for it
                backoff = defaults.EBOOKSLIBRES_WALK_BACKOFF_S
                refused = e.code == "unavailable" and e.detail.startswith("HTTP ")
                # never give up on the root, nor on a contemporary authors' page: its books must be hidden
                gave_up = refused and failures >= len(backoff) and url != ROOT_URL and not hidden
                if e.code in _TRANSIENT and not gave_up:
                    delay = max(backoff[min(failures, len(backoff) - 1)], e.retry_after or 0.0)
                    failures += 1
                    log.warning("ebooks libres et gratuits: %s; asking again in %.0f s", e, delay)
                    self._stop.wait(delay)
                    continue
                if not gave_up and (url == ROOT_URL or e.code not in _SKIPPABLE):
                    raise
                failures = 0
                log.warning("ebooks libres et gratuits: page %s skipped (%s)", url, e)
                with self._writer() as db:
                    db.execute("UPDATE pages SET state=? WHERE url=?", (_FAILED, url))
                continue
            failures = 0
            self._store(walk, url, hidden, page)

    def _store(self, walk: int, url: str, hidden: bool, page: opds.Page) -> None:
        with self._writer() as db:
            db.executemany(
                _UPSERT,
                [
                    (
                        b.id,
                        b.title,
                        b.author,
                        b.description,
                        b.language,
                        fold(b.title),
                        fold(b.author),
                        int(b.hidden or hidden),
                        walk,
                    )
                    for b in page.books
                ],
            )
            db.executemany(
                "INSERT OR IGNORE INTO pages VALUES (?,?,?)",
                [(link, int(mark or hidden), _PENDING) for link, mark in page.links],
            )
            if (
                db.execute("SELECT count(*) FROM pages").fetchone()[0]
                > defaults.EBOOKSLIBRES_CATALOG_MAX_PAGES
            ):
                raise SourceError("parse_error", "implausibly many catalogue pages")
            db.execute("UPDATE pages SET state=? WHERE url=?", (_READ, url))

    def _finish(self, walk: int) -> None:
        with self._writer() as db:
            found = db.execute("SELECT count(*) FROM books WHERE walk=?", (walk,)).fetchone()[0]
            if not found:
                raise SourceError("parse_error", "the catalogue walk found no book")
            if db.execute("SELECT 1 FROM pages WHERE state=?", (_FAILED,)).fetchone() is None:
                db.execute("DELETE FROM books WHERE walk<?", (walk,))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('completed_at', ?)", (self._clock(),))
        log.info("ebooks libres et gratuits: catalogue walked, %d books", found)

    # ---- reading ---------------------------------------------------------------------------
    def get(self, book_id: str) -> BookRow | None:
        rows = self._query(f"SELECT {_COLUMNS} FROM books WHERE id=? AND hidden=0", (book_id,))  # noqa: S608
        return BookRow(*rows[0]) if rows else None  # type: ignore[arg-type]

    def search(self, query: str, page: int, size: int) -> tuple[list[BookRow], bool]:
        """Every word must occur in the title or the author; books whose title holds all words come first."""
        words = fold(query).split()
        if not words:
            return [], False
        likes = [f"%{w}%" for w in words]  # fold() leaves no % or _ in a word
        where = " AND ".join("(title_key || ' ' || author_key) LIKE ?" for _ in words)
        in_title = " AND ".join("title_key LIKE ?" for _ in words)
        sql = (
            f"SELECT {_COLUMNS} FROM books WHERE hidden=0 AND {where}"  # noqa: S608  (only placeholders)
            f" ORDER BY ({in_title}) DESC, title_key, id LIMIT ? OFFSET ?"
        )
        rows = [BookRow(*r) for r in self._query(sql, (*likes, *likes, size + 1, (page - 1) * size))]  # type: ignore[arg-type]
        return rows[:size], len(rows) > size

    # ---- downloads -------------------------------------------------------------------------
    def claim_download(self, book_id: str) -> None:
        """Hold a place under the daily limit (a book counts once a day); ``rate_limited`` when the day is full.
        Every claim is followed by ``finish_download``."""
        now = self._clock()
        with self._lock:
            self._claims = {k: at for k, at in self._claims.items() if at > now - _DAY_S}
            if book_id in self._claims:
                return
            if len(self._claims.keys() | self._claiming) >= defaults.EBOOKSLIBRES_DOWNLOADS_PER_DAY:
                oldest = min(self._claims.values(), default=now)
                raise SourceError(
                    "rate_limited", "the site's daily download limit", retry_after=oldest + _DAY_S - now
                )
            self._claiming.add(book_id)

    def finish_download(self, book_id: str, *, ok: bool) -> None:
        """Count the claim only when the book arrived; the file is written off the reading thread."""
        with self._lock:
            self._claiming.discard(book_id)
            if not ok or book_id in self._claims:
                return
            self._claims[book_id] = self._clock()
        threading.Thread(target=self._save_claims, name="ebookslibres-claims", daemon=True).start()

    def _load_claims(self) -> dict[str, float]:
        if self._claims_path is None:
            return {}
        try:
            raw = json.loads(self._claims_path.read_text(encoding="utf-8"))
            return {str(k): float(v) for k, v in raw.items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, AttributeError):
            log.warning("ebooks libres et gratuits: the download count is unreadable; starting again")
            return {}

    def _save_claims(self) -> None:
        if self._claims_path is None:
            return
        with self._save_lock:
            with self._lock:
                claims = dict(self._claims)
            if not claims:
                return
            tmp = self._claims_path.with_name(f"{self._claims_path.name}.tmp.{os.getpid()}")
            try:
                self._claims_path.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps(claims), encoding="utf-8")
                os.replace(tmp, self._claims_path)
            except OSError as e:  # bookkeeping only: never a reason to refuse a book
                log.warning("ebooks libres et gratuits: could not save the download count: %s", e)
