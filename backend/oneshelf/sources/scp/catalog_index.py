"""The article index: the wiki's own lists -> one SQLite row per SCP article or tale.

The series pages name the SCP articles, SCP-001's page its many versions, the ``tale`` tag pages the tales, and the
``_adult`` tag pages (the wiki's own adult-content mark) say which of them a stricter content filter hides. About
85 pages, one at a time at BACKGROUND priority; written to a scratch database and swapped in atomically. An index
older than ``SCP_INDEX_MAX_AGE_S`` is built again while the old one keeps answering.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources import html as h
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket

log = logging.getLogger("oneshelf.scp")

_BUILDING_RETRY_AFTER_S = 60
_FAILURE_RETRY_AFTER_S = 600
SITE = "https://scp-wiki.wikidot.com"
_HOSTS = frozenset({"scp-wiki.wikidot.com", "scpwiki.com", "www.scpwiki.com"})
# one page name; no ":" (art:, component:, system: ... are not reading matter)
KEY = re.compile(r"[a-z0-9_][a-z0-9_-]{0,100}")
# an article: a number, or a joke ("-j"); never a hub or a list
_ENTRY = re.compile(r"/(scp-(?!series)(?![a-z0-9-]*-hub$)(?:[a-z0-9-]*\d[a-z0-9-]*|[a-z0-9-]+-j))")
_CODE_NAME = "CODE NAME:"  # how SCP-001's page names each of its many versions
_PAGER = re.compile(r"page\s+\d+\s+of\s+(\d+)")
_WORDS = re.compile(r"[\W_]+")
_SCHEMA = """
CREATE TABLE meta (built_at REAL NOT NULL);
CREATE TABLE works (key TEXT PRIMARY KEY, title TEXT NOT NULL, tale INTEGER NOT NULL, rating TEXT NOT NULL,
                    search TEXT NOT NULL);
"""


def fold(text: str) -> str:
    return " ".join(_WORDS.sub(" ", text.casefold().replace("'", "").replace("’", "")).split())


def page_key(url: str) -> str | None:
    """The page name of an address of an article on the wiki, else None."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or port is not None or parts.hostname not in _HOSTS:
        return None
    key = parts.path.strip("/")
    return key if KEY.fullmatch(key) else None


@dataclass(frozen=True)
class Work:
    key: str
    title: str
    tale: bool
    rating: str


def entries(page: str) -> Iterator[tuple[str, str]]:
    """``(key, "SCP-173 - The Sculpture")`` of a series page's list."""
    for item in h.parse(page).css("#page-content li"):
        link = item.css_first("a")
        found = None if link is None else _ENTRY.fullmatch(link.attributes.get("href") or "")
        if found is None:
            continue
        line = "".join(
            child.text(strip=False) for child in item.iter(include_text=True) if child.tag not in ("ul", "ol")
        )
        title = " ".join(line.replace("\xa0", " ").split()).rstrip(" -")
        if title:
            yield found.group(1), title


def proposals(page: str) -> Iterator[tuple[str, str]]:
    """``(key, "SCP-001 - Dr. Gears: The Prototype")`` of the versions SCP-001's page links to."""
    for item in h.parse(page).css("#page-content p"):
        link = item.css_first("a")
        name = "" if link is None else h.text(link)
        if link is None or not name.startswith(_CODE_NAME):
            continue
        key = (link.attributes.get("href") or "").removeprefix("/")
        author = name.removeprefix(_CODE_NAME).strip()
        title = h.text(item).partition(name)[2].strip(" -\xa0")
        if KEY.fullmatch(key) and author:
            yield key, f"SCP-001 - {author}: {title}" if title else f"SCP-001 - {author}"


def tagged(page: str) -> Iterator[tuple[str, str]]:
    """``(key, title)`` of a tag page's list."""
    for link in h.parse(page).css("#page-content .list-pages-box li > a"):
        key = (link.attributes.get("href") or "").removeprefix("/")
        title = h.text(link)
        if KEY.fullmatch(key) and title:
            yield key, title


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
                log.warning("SCP index is damaged, building it again: %s", e)
                if self.path is not None:
                    self.path.unlink(missing_ok=True)
                return False
        return self._clock() - self._built_at < defaults.SCP_INDEX_MAX_AGE_S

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
            raise SourceError("unavailable", "the SCP lists failed", retry_after=_FAILURE_RETRY_AFTER_S)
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
            self._thread = threading.Thread(target=self._build_safely, name="scp-index", daemon=True)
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
            log.warning("SCP index build failed: %s", e)

    def _get(self, path: str, ticket: Ticket) -> str:
        return self._http.get_text(f"{SITE}/{path}", priority=ticket, accept="text/html")

    def _tag_list(self, tag: str, ticket: Ticket) -> list[tuple[str, str]]:
        path = f"system:page-tags/tag/{tag}"
        page = self._get(path, ticket)
        pager = h.text(h.parse(page).css_first("#page-content .pager-no"))
        found = _PAGER.search(pager)
        count = 1 if found is None else int(found.group(1))
        if count > defaults.SCP_MAX_TAG_PAGES:
            raise SourceError("too_large", "the tag list has too many pages")
        out: list[tuple[str, str]] = []
        for number in range(1, count + 1):
            if number > 1:
                page = self._get(f"{path}/p/{number}", ticket)
            rows = list(tagged(page))
            if not rows:
                raise SourceError("parse_error", f"no pages on the {tag} list")  # keep the old index
            out.extend(rows)
        return out

    def _collect(self) -> list[Work]:
        ticket = Ticket(Priority.BACKGROUND)
        titles: dict[str, tuple[str, bool]] = {}
        for name in defaults.SCP_ENTRY_PAGES:
            rows = list(entries(self._get(name, ticket)))
            if not rows:
                raise SourceError("parse_error", f"no articles on {name}")
            for key, title in rows:
                titles.setdefault(key, (title, False))
        for key, title in proposals(self._get(defaults.SCP_PROPOSALS_PAGE, ticket)):
            titles.setdefault(key, (title, False))
        for key, title in self._tag_list(defaults.SCP_TALE_TAG, ticket):
            titles.setdefault(key, (title, True))
        adult = {key for key, _ in self._tag_list(defaults.SCP_ADULT_TAG, ticket)}
        return [
            Work(key, title, tale, defaults.SCP_ADULT_RATING if key in adult else defaults.SCP_RATING)
            for key, (title, tale) in titles.items()
        ]

    def _build(self) -> None:
        assert self.path is not None  # noqa: S101  (start() refuses without one)
        folder = build_io.empty_dir(self._work_dir, self.path.parent)
        tmp = folder / f"{self.path.name}.tmp.{os.getpid()}"
        works = self._collect()
        try:
            tmp.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp)
            try:
                db.executescript(_SCHEMA)
                db.execute("INSERT INTO meta(built_at) VALUES (?)", (self._clock(),))
                db.executemany(
                    "INSERT INTO works(key, title, tale, rating, search) VALUES (?,?,?,?,?)",
                    [(w.key, w.title, w.tale, w.rating, fold(f"{w.key} {w.title}")) for w in works],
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

    def matching(
        self, words: list[str], ratings: Sequence[str] | None, *, limit: int, offset: int
    ) -> list[Work]:
        """Works whose name and title contain all of ``words``: the page named by the words first, then
        those holding the words as a whole ("scp 001" before "scp 1001"), then SCP articles before tales,
        each in the list's order."""
        where = " AND ".join(["instr(search, ?) > 0"] * len(words))
        args: list[object] = list(words)
        if ratings is not None:
            where += f" AND rating IN ({','.join('?' * len(ratings))})"
            args.extend(ratings)
        with self._reader() as db:
            found = db.execute(
                f"SELECT key, title, tale, rating FROM works WHERE {where} "  # noqa: S608
                "ORDER BY key != ?, instr(' ' || search || ' ', ?) = 0, tale, rowid LIMIT ? OFFSET ?",
                [*args, "-".join(words), f" {' '.join(words)} ", limit, offset],
            )
            return [Work(key, title, bool(tale), rating) for key, title, tale, rating in found]

    def work(self, key: str) -> Work | None:
        with self._reader() as db:
            row = db.execute("SELECT key, title, tale, rating FROM works WHERE key = ?", (key,)).fetchone()
            return None if row is None else Work(row[0], row[1], bool(row[2]), row[3])

    def count(self) -> int:
        with self._reader() as db:
            return int(db.execute("SELECT count(*) FROM works").fetchone()[0])
