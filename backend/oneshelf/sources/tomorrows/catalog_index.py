"""365tomorrows title index: the post sitemaps -> one SQLite row per story (date and words of its address).

The sitemaps give no titles or authors, so search matches the words of a story's address. About ten requests,
ten seconds apart, at BACKGROUND priority; parsed into a scratch database and swapped in atomically. An index
older than ``TOMORROWS_INDEX_MAX_AGE_S`` is built again while the old one keeps answering.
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
from pathlib import Path
from urllib.parse import unquote

from defusedxml import ElementTree as SafeET  # type: ignore[import-untyped]  # no stubs; same as epub.py

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket
from oneshelf.sources.tomorrows.story import story_path

log = logging.getLogger("oneshelf.tomorrows")

_BUILDING_RETRY_AFTER_S = 90
_FAILURE_RETRY_AFTER_S = 600
_SITE = "https://365tomorrows.com"
_POST_SITEMAP = re.compile(r"https://365tomorrows\.com/post-sitemap\d{0,3}\.xml")
_LOC = "{http://www.sitemaps.org/schemas/sitemap/0.9}loc"
_WORDS = re.compile(r"[^a-z0-9]+")
_SCHEMA = """
CREATE TABLE meta (built_at REAL NOT NULL);
CREATE TABLE stories (path TEXT PRIMARY KEY, month TEXT NOT NULL, title TEXT NOT NULL, search TEXT NOT NULL);
"""


def fold(text: str) -> str:
    return " ".join(_WORDS.sub(" ", text.casefold().replace("'", "").replace("’", "")).split())


def title_of(slug: str) -> str:
    """ "blood-in-the-water-2" -> "Blood In The Water" (the last digit marks a repeated title)."""
    words = [w for w in unquote(slug).split("-") if w]
    if len(words) > 1 and len(words[-1]) == 1 and words[-1].isdigit():
        words.pop()
    return " ".join(w[:1].upper() + w[1:] for w in words)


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
                log.warning("365tomorrows index is damaged, building it again: %s", e)
                if self.path is not None:
                    self.path.unlink(missing_ok=True)
                return False
        return self._clock() - self._built_at < defaults.TOMORROWS_INDEX_MAX_AGE_S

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
                "unavailable", "the 365tomorrows sitemaps failed", retry_after=_FAILURE_RETRY_AFTER_S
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
            self._thread = threading.Thread(target=self._build_safely, name="tomorrows-index", daemon=True)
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
            log.warning("365tomorrows index build failed: %s", e)

    def _locs(self, url: str, ticket: Ticket) -> Iterator[str]:
        body = self._http.get_text(url, priority=ticket, accept="application/xml")
        try:
            root = SafeET.fromstring(body.encode())
        except (SafeET.ParseError, ValueError) as e:  # defusedxml's errors subclass ValueError
            raise SourceError("parse_error", "a 365tomorrows sitemap is not readable XML") from e
        for node in root.iter(_LOC):
            yield (node.text or "").strip()

    def _build(self) -> None:
        assert self.path is not None  # noqa: S101  (start() refuses without one)
        folder = build_io.empty_dir(self._work_dir, self.path.parent)
        tmp = folder / f"{self.path.name}.tmp.{os.getpid()}"
        ticket = Ticket(Priority.BACKGROUND)
        try:
            maps = [u for u in self._locs(f"{_SITE}/sitemap_index.xml", ticket) if _POST_SITEMAP.fullmatch(u)]
            if not maps or len(maps) > defaults.TOMORROWS_MAX_SITEMAPS:
                raise SourceError("parse_error", "unexpected 365tomorrows sitemap index")
            tmp.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp)
            try:
                db.executescript(_SCHEMA)
                db.execute("INSERT INTO meta(built_at) VALUES (?)", (self._clock(),))
                for url in maps:
                    for loc in self._locs(url, ticket):
                        path = story_path(loc)
                        if path is None:
                            continue
                        year, month, _, slug = path.split("/")
                        title = title_of(slug)
                        db.execute(
                            "INSERT OR IGNORE INTO stories(path, month, title, search) VALUES (?,?,?,?)",
                            (path, f"{year}-{month}", title, fold(title)),
                        )
                if not db.execute("SELECT count(*) FROM stories").fetchone()[0]:
                    raise SourceError("parse_error", "no stories in the sitemaps")  # keep the old index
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

    def months(self) -> list[str]:
        """The months that have stories, newest first."""
        with self._reader() as db:
            found = db.execute("SELECT DISTINCT month FROM stories ORDER BY month DESC")  # noqa: S608
            return [r[0] for r in found]

    def matching(self, words: list[str]) -> list[tuple[str, str]]:
        """(month, title) of the stories whose words contain all of ``words``, newest first."""
        where = " AND ".join(["instr(search, ?) > 0"] * len(words))
        with self._reader() as db:
            found = db.execute(f"SELECT month, title FROM stories WHERE {where} ORDER BY path DESC", words)  # noqa: S608
            return [(r[0], r[1]) for r in found]

    def count(self) -> int:
        with self._reader() as db:
            return int(db.execute("SELECT count(*) FROM stories").fetchone()[0])
