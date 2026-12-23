"""Faded Page book list -> local SQLite index, built in the background (``/csearc2.php`` is robots-disallowed).

``allbooks.php`` lists every book (title, author, year), 250 rows a page. One builder thread walks the pages at
BACKGROUND priority and swaps the finished file in atomically, so searches never see a half-built index; any page
that fails or does not look like the list fails the whole build. An existing index keeps answering while a stale one
is rebuilt. ``path=None`` keeps the index in a temporary directory.
"""

from __future__ import annotations

import logging
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from oneshelf.core.text import normalize_key
from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources import html as h
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket

log = logging.getLogger("oneshelf.fadedpage")

LIST_URL = "https://www.fadedpage.com/allbooks.php"
BUILDING_RETRY_AFTER_S = 30
PID = re.compile(r"^[0-9]{8}[0-9A-Za-z]{0,3}$")
_TOTAL = re.compile(r"rows\s+(\d+)\s+through\s+(\d+)\s+of\s+(\d+)\s+total\s+books")
_PUNCT = re.compile(r"[^\w\s]|_")
_SCHEMA = """
CREATE TABLE books (pid TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL,
                    title_key TEXT NOT NULL, author_key TEXT NOT NULL);
"""


@dataclass(frozen=True)
class BookRow:
    pid: str
    title: str
    author: str  # as listed: "Last, First"


def fold(text: str) -> str:
    """Search key: accents and punctuation removed, then the shared Arabic/case folding."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(_PUNCT.sub(" ", normalize_key(plain)).split())


def parse_list(html: str) -> tuple[int, int, list[BookRow]]:
    """(total books the list claims, rows the page says it shows, rows parsed from it). Raises ``parse_error`` on any other page."""
    doc = h.parse(html)
    found = _TOTAL.search(h.text(doc.body))
    rows: list[BookRow] = []
    for tr in doc.css("table tr"):
        link = tr.css_first("a[href*='showbook.php?pid=']")
        if link is None:
            continue
        pid = parse_qs(urlsplit(link.attributes.get("href") or "").query).get("pid", [""])[0]
        title = h.text(link)
        if not PID.match(pid) or not title:
            continue
        rows.append(BookRow(pid, title, h.text(tr.css_first("a[href*='csearch.php?author=']"))))
    if found is None or not rows:
        raise SourceError("parse_error", "not a Faded Page book list")
    first, last, total = (int(g) for g in found.groups())
    if total > defaults.FADEDPAGE_CATALOG_MAX_BOOKS:
        raise SourceError("parse_error", "implausible Faded Page book count")
    return total, last - first + 1, rows


class CatalogIndex:
    def __init__(
        self,
        path: Path | None,
        http: HttpClientLike,
        *,
        clock: Callable[[], float] = time.time,
        work_dir: Path | None = None,
    ) -> None:
        self._work_dir = work_dir
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        if path is None:
            self._tmp = tempfile.TemporaryDirectory(prefix="fadedpage-")
            path = Path(self._tmp.name) / "fadedpage_catalog.sqlite"
        self.path = path
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None

    def close(self) -> None:
        """Stop a running walk after the request in flight."""
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(5.0)
        if self._tmp is not None:
            self._tmp.cleanup()

    # ---- state -----------------------------------------------------------------------------
    @property
    def building(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    @property
    def ready(self) -> bool:
        return self.path.exists()

    def _recent_failure(self) -> bool:
        return (
            self._failed_at is not None
            and self._clock() - self._failed_at < defaults.FADEDPAGE_CATALOG_RETRY_S
        )

    def ensure(self) -> None:
        """(Re)start a build when the index is missing or stale, then raise ``catalog_building`` /
        ``unavailable`` when there is nothing to answer from yet."""
        ready = self.ready
        if not ready or self._clock() - self.path.stat().st_mtime > defaults.FADEDPAGE_CATALOG_MAX_AGE_S:
            self.start()
        if ready:
            return
        if not self.building and self._recent_failure():
            raise SourceError(
                "unavailable",
                "the Faded Page book list could not be read",
                retry_after=defaults.FADEDPAGE_CATALOG_RETRY_S,
            )
        raise SourceError(
            "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
        )

    def start(self) -> bool:
        with self._lock:
            if self.building or self._recent_failure() or self._stop.is_set():
                return False
            self._thread = threading.Thread(target=self._build_safely, name="fadedpage-index", daemon=True)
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
            log.warning("faded page catalogue build failed: %s", e)

    def _page(self, url: str) -> tuple[int, int, list[BookRow]]:
        if self._stop.is_set():
            raise SourceError("unavailable", "closing")
        return parse_list(self._http.get_text(url, priority=Ticket(Priority.BACKGROUND), accept="text/html"))

    def _build(self) -> None:
        total, step, rows = self._page(LIST_URL)
        if step < 1 or math.ceil(total / step) > defaults.FADEDPAGE_CATALOG_MAX_PAGES:
            raise SourceError("parse_error", "implausible Faded Page page size")
        for start in range(step, total, step):
            rows += self._page(f"{LIST_URL}?range={start}&n={total}")[2]
        if len({r.pid for r in rows}) < total * defaults.FADEDPAGE_CATALOG_MIN_COVERAGE:
            raise SourceError("parse_error", "the Faded Page walk missed too many books")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        work = self.path.parent if self._work_dir is None else self._work_dir
        work.mkdir(parents=True, exist_ok=True)
        tmp = work / f"{self.path.name}.tmp.{os.getpid()}"
        tmp.unlink(missing_ok=True)
        try:
            with closing(build_io.scratch_db(tmp)) as db:
                db.executescript(_SCHEMA)
                db.executemany(
                    "INSERT OR IGNORE INTO books(pid, title, author, title_key, author_key) VALUES (?,?,?,?,?)",
                    [(r.pid, r.title, r.author, fold(r.title), fold(r.author)) for r in rows],
                )
                db.commit()
            build_io.install(tmp, self.path)  # atomic swap
        finally:
            tmp.unlink(missing_ok=True)

    # ---- reading ---------------------------------------------------------------------------
    def _reader(self) -> sqlite3.Connection:
        return sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)

    def count(self) -> int:
        with closing(self._reader()) as db:
            return int(db.execute("SELECT count(*) FROM books").fetchone()[0])

    def search(self, query: str, page: int, size: int) -> tuple[list[BookRow], bool]:
        """Every word must occur in the title or the author; books whose title holds all words come first."""
        words = fold(query).split()
        if not words:
            return [], False
        likes = [f"%{w}%" for w in words]  # fold() left no % or _ in a word
        where = " AND ".join("(title_key || ' ' || author_key) LIKE ?" for _ in words)
        in_title = " AND ".join("title_key LIKE ?" for _ in words)
        sql = (
            f"SELECT pid, title, author FROM books WHERE {where}"  # noqa: S608  (only placeholders are joined)
            f" ORDER BY ({in_title}) DESC, title_key, pid LIMIT ? OFFSET ?"
        )
        with closing(self._reader()) as db:
            rows = [BookRow(*r) for r in db.execute(sql, (*likes, *likes, size + 1, (page - 1) * size))]
        return rows[:size], len(rows) > size
