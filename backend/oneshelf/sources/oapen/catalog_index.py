"""OAPEN catalogue index: OAI-PMH pages -> SQLite FTS5, harvested by one BACKGROUND thread.

The harvest is long (hundreds of pages at the site's Crawl-delay), so the index answers searches while it grows.
Each page and its resumption token are committed together: a restart continues where it stopped. After a complete
harvest, a stale index is refreshed with ``from=`` (changed and deleted records only). OAPEN limits requests per day,
so the harvest stops when the shared ``RequestBudget`` says so and goes on the next day. Only the harvest thread writes.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from oneshelf.core.text import normalize_key
from oneshelf.settings import defaults
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket
from oneshelf.sources.oapen.budget import RequestBudget
from oneshelf.sources.oapen.oai import HOST, Book, Page, parse_page

log = logging.getLogger("oneshelf.oapen")

_LIST = f"https://{HOST}/oai/request?verb=ListRecords"
_TRANSIENT = ("unavailable", "rate_limited", "preempted")
BUILDING_RETRY_AFTER_S = 30
_SCHEMA_VERSION = "2"  # 2: thumb_url

_SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, alt_title TEXT, authors TEXT, languages TEXT NOT NULL,
    description TEXT, publisher TEXT, year TEXT, licence TEXT NOT NULL, pdf_url TEXT NOT NULL, size INTEGER, thumb_url TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS books_fts USING fts5(title, author, tokenize='unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _book(r: sqlite3.Row) -> Book:
    return Book(
        key=str(r["id"]),
        title=r["title"],
        alt_title=r["alt_title"],
        authors=r["authors"],
        languages=tuple(x for x in r["languages"].split(";") if x),
        description=r["description"],
        publisher=r["publisher"],
        year=r["year"],
        licence=r["licence"],
        pdf_url=r["pdf_url"],
        size=r["size"],
        thumb_url=r["thumb_url"] if "thumb_url" in r.keys() else None,  # noqa: SIM118  (sqlite3.Row)
    )


def old_harvest_count(path: Path, day: str) -> int:
    """The harvest requests an earlier version counted for ``day`` in the index meta; 0 when there are none."""
    if not path.exists():
        return 0
    try:
        with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True)) as db:
            meta = dict(db.execute("SELECT key, value FROM meta WHERE key IN ('day', 'day_count')"))
        return int(meta["day_count"]) if meta.get("day") == day else 0
    except (sqlite3.DatabaseError, KeyError, ValueError):
        return 0


class CatalogIndex:
    def __init__(
        self,
        path: Path,
        http: HttpClientLike,
        *,
        budget: RequestBudget,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.path = path
        self._budget = budget
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._paused_day: str | None = None
        self._has_rows = False

    def close(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(5.0)

    # ---- state -----------------------------------------------------------------------------
    @property
    def building(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    @property
    def empty_and_building(self) -> bool:
        return self.building and not self._has_rows

    def _today(self) -> str:
        return datetime.fromtimestamp(self._clock(), UTC).date().isoformat()

    def _recent_failure(self) -> bool:
        return (
            self._failed_at is not None and self._clock() - self._failed_at < defaults.OAPEN_FAILURE_RETRY_S
        )

    def _meta(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        with self._reader() as db:
            return {r["key"]: r["value"] for r in db.execute("SELECT key, value FROM meta")}

    def ensure(self) -> bool:
        """Start (or resume) the harvest when it is incomplete or stale. Returns True once a harvest has been
        completed; raises ``catalog_building`` / ``unavailable`` when there is nothing to answer from yet."""
        meta = self._meta()
        done = "completed_at" in meta
        stale = done and self._clock() - float(meta["completed_at"]) > defaults.OAPEN_CATALOG_MAX_AGE_S
        outdated = bool(meta) and meta.get("schema") != _SCHEMA_VERSION
        if (not done or stale or outdated or "token" in meta) and self._paused_day != self._today():
            self.start()
        if not done and not self._has_rows:
            self._has_rows = self.count() > 0
            if not self._has_rows:
                if not self.building and (self._recent_failure() or self._paused_day == self._today()):
                    raise SourceError(
                        "unavailable",
                        "the OAPEN catalogue could not be downloaded",
                        retry_after=defaults.OAPEN_FAILURE_RETRY_S,
                    )
                raise SourceError(
                    "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
                )
        return done

    def resume_interrupted(self) -> bool:
        """Continue a harvest that a restart cut off (a resumption token is stored). A never-started or finished
        index is left alone, so an unused source makes no requests at boot. True when a harvest was started."""
        if "token" not in self._meta() or self._paused_day == self._today():
            return False
        return self.start()

    def start(self, *, force: bool = False) -> bool:
        with self._lock:
            if self._stop.is_set() or self.building or (not force and self._recent_failure()):
                return False
            self._thread = threading.Thread(target=self._run_safely, name="oapen-harvest", daemon=True)
            self._thread.start()
            return True

    def wait(self, timeout: float) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout)
        return not self.building

    # ---- harvesting ------------------------------------------------------------------------
    def _run_safely(self) -> None:
        try:
            self._harvest()
        except Exception as e:  # noqa: BLE001  (a failed harvest must not kill the server; reported via search)
            self._failed_at = self._clock()
            log.warning("oapen harvest failed: %s", e)

    def _writer(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(_SCHEMA)
        with db:
            if "thumb_url" not in {r[1] for r in db.execute("PRAGMA table_info(books)")}:
                # an index from before thumbnails: harvest it all again (old rows keep answering meanwhile)
                db.execute("ALTER TABLE books ADD COLUMN thumb_url TEXT")
                db.execute("DELETE FROM meta WHERE key IN ('token', 'since', 'completed_at')")
            db.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (_SCHEMA_VERSION,))
        return db

    def _harvest(self) -> None:
        with closing(self._writer()) as db:
            restarted = False
            failures = 0
            while not self._stop.is_set():
                meta = dict(db.execute("SELECT key, value FROM meta").fetchall())
                token = meta.get("token")
                if token:
                    url = f"{_LIST}&resumptionToken={quote(token, safe='')}"
                else:
                    url = f"{_LIST}&metadataPrefix=xoai&set={defaults.OAPEN_OAI_SET}"
                    if "since" in meta:
                        url += f"&from={meta['since']}"
                    self._set(db, run_started=self._today())
                if not self._budget.take_harvest():
                    self._paused_day = self._today()
                    return
                try:
                    page = self._fetch(url)
                except SourceError as e:
                    failures += 1
                    if e.code not in _TRANSIENT or failures >= defaults.OAPEN_MAX_FAILURES:
                        raise
                    self._stop.wait(max(e.retry_after or 0.0, defaults.OAPEN_RETRY_S))
                    continue
                failures = 0
                if page.error == "badResumptionToken" and token and not restarted:
                    restarted = True
                    with db:
                        db.execute("DELETE FROM meta WHERE key = 'token'")
                    continue
                if page.error not in (None, "noRecordsMatch"):
                    raise SourceError("parse_error", f"OAI-PMH error {page.error}")
                if self._apply(db, page):
                    self._failed_at = None
                    return

    def _fetch(self, url: str) -> Page:
        res = self._http.get_bytes(
            url, priority=Ticket(Priority.BACKGROUND), max_bytes=defaults.OAPEN_OAI_MAX_BYTES
        )
        return parse_page(res.data)

    @staticmethod
    def _set(db: sqlite3.Connection, **values: str) -> None:
        with db:
            db.executemany("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", list(values.items()))

    def _apply(self, db: sqlite3.Connection, page: Page) -> bool:
        """One page and its token in one transaction. True when the harvest is complete."""
        with db:
            for key in (*page.removed, *(b.key for b in page.books)):
                db.execute("DELETE FROM books WHERE id = ?", (int(key),))
                db.execute("DELETE FROM books_fts WHERE rowid = ?", (int(key),))
            for b in page.books:
                db.execute(
                    "INSERT INTO books(id, title, alt_title, authors, languages, description, publisher, year,"
                    " licence, pdf_url, size, thumb_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        int(b.key), b.title, b.alt_title, b.authors, ";" + ";".join(b.languages) + ";",
                        b.description, b.publisher, b.year, b.licence, b.pdf_url, b.size,
                        b.thumb_url,
                    ),
                )  # fmt: skip
                db.execute(
                    "INSERT INTO books_fts(rowid, title, author) VALUES (?,?,?)",
                    (
                        int(b.key),
                        normalize_key(f"{b.title} {b.alt_title or ''}"),
                        normalize_key(b.authors or ""),
                    ),
                )
            if page.token:
                db.execute("INSERT OR REPLACE INTO meta VALUES ('token', ?)", (page.token,))
            else:
                db.execute(
                    "INSERT OR REPLACE INTO meta SELECT 'since', value FROM meta WHERE key = 'run_started'"
                )
                db.execute("INSERT OR REPLACE INTO meta VALUES ('completed_at', ?)", (str(self._clock()),))
                db.execute("DELETE FROM meta WHERE key = 'token'")
        if page.books:
            self._has_rows = True
        return page.token is None

    # ---- reading ---------------------------------------------------------------------------
    @contextmanager
    def _reader(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(f"{self.path.absolute().as_uri()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            yield db
        except sqlite3.DatabaseError as e:
            if "no such table" in str(e):  # the harvest thread has created the file but not the tables yet
                raise SourceError(
                    "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
                ) from e
            raise SourceError(
                "unavailable",
                "the OAPEN catalogue index could not be read",
                retry_after=defaults.OAPEN_FAILURE_RETRY_S,
            ) from e
        finally:
            db.close()

    def count(self) -> int:
        if not self.path.exists():
            return 0
        try:
            with self._reader() as db:
                return int(db.execute("SELECT count(*) FROM books").fetchone()[0])
        except SourceError:
            return 0

    def get(self, key: str) -> Book | None:
        if not self.path.exists():
            return None
        with self._reader() as db:
            r = db.execute("SELECT * FROM books WHERE id = ?", (int(key),)).fetchone()
            return None if r is None else _book(r)

    def latest(self, page: int, size: int) -> tuple[list[Book], bool]:
        """Newest added first. The handle number is given when a book enters the library; the OAI datestamp is
        only the last change (bulk edits would push old books to the top)."""
        if not self.path.exists():
            return [], False
        with self._reader() as db:
            rows = db.execute(
                "SELECT * FROM books ORDER BY id DESC LIMIT ? OFFSET ?", (size + 1, (page - 1) * size)
            ).fetchall()
        return [_book(r) for r in rows[:size]], len(rows) > size

    def search(self, query: str, languages: Sequence[str], page: int) -> tuple[list[Book], bool]:
        """Matches in the profile's languages, in the profile's language order (Arabic first when it is first)."""
        terms = normalize_key(query).replace('"', " ").split()
        if not terms or not self.path.exists():
            return [], False
        langs = list(dict.fromkeys(x.lower().split("-")[0] for x in languages if x))
        likes = [f"%;{x};%" for x in langs]
        where = "books_fts MATCH ?"
        order = ""
        if langs:
            where += " AND (" + " OR ".join("books.languages LIKE ?" for _ in langs) + ")"
            cases = " ".join(f"WHEN books.languages LIKE ? THEN {i}" for i in range(len(langs)))
            order = f"CASE {cases} END, "
        sql = (
            "SELECT books.* FROM books_fts JOIN books ON books.id = books_fts.rowid"  # noqa: S608
            f" WHERE {where} ORDER BY {order}bm25(books_fts, 5.0, 1.0), books.id DESC LIMIT ? OFFSET ?"
        )
        size = defaults.OAPEN_PAGE_SIZE
        match = " ".join(f'"{t}"*' for t in terms)
        with self._reader() as db:
            rows = db.execute(sql, (match, *likes, *likes, size + 1, (page - 1) * size)).fetchall()
        return [_book(r) for r in rows[:size]], len(rows) > size
