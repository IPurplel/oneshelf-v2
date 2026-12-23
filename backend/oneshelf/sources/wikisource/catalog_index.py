"""Local index of one wiki (``project``): the content export -> SQLite (titles FTS5 + compressed wikitext).

The export is downloaded at preemptible BACKGROUND priority (resumable ``.part``), checked against SHA256SUMS,
stream-parsed and deleted; the index is swapped in atomically. One builder thread at a time; an existing index
keeps answering while a newer one is built.

A work is a title without "/"; it and its sub-pages are the parts of one book, kept in ``units`` in order. A
root without prose (a table of contents) is not a part of its own; its text is kept in ``tops``. Text that a
page transcludes from scans is put in its place at build time (``transclude``). Pages with no renderable text
are left out. A work with less than ``WIKISOURCE_MIN_TEXT_CHARS`` that is not mostly verse is kept but not listed:
search does not show it, its keys still open it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket
from oneshelf.sources.openiti.normalize import norm, terms
from oneshelf.sources.wikisource import export, transclude
from oneshelf.sources.wikisource.project import ARWIKISOURCE, WikiProject
from oneshelf.sources.wikisource.wikitext import Dialect, parse

log = logging.getLogger("oneshelf.wikisource")

PAGE_SIZE = 20
BUILDING_RETRY_AFTER_S = 120
_DIGITS = re.compile(r"(\d+)")
_ROMAN = re.compile(r"\b[IVXL]+\b")
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50}
# Wikimedia allows 3 connections per address: all wiki sources together make one request to it at a time
DOWNLOAD_LOCK = threading.Lock()
# PRAGMA user_version of the index; an older index is rebuilt once (it keeps answering meanwhile)
# 4: the أبيات and قصيدة1 verse templates are read. A version 3 index left out the pages that held nothing else,
# so it cannot be corrected from its own text: it is built again from the export.
SCHEMA_VERSION = 4
# a list line that is only a link: a table of contents is not text
_TOC_LINE = re.compile(r"^[ \t]*[*#:;]+[ \t]*\[\[[^\[\]\n]*\]\][ \t]*$", re.MULTILINE)

_STAGING = """
CREATE TABLE raw (id INTEGER PRIMARY KEY, title TEXT NOT NULL, body BLOB NOT NULL);
CREATE TABLE scans (title TEXT PRIMARY KEY, body BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE pages (id INTEGER PRIMARY KEY, root TEXT NOT NULL, title TEXT NOT NULL, author TEXT,
                    links TEXT NOT NULL, prose INTEGER NOT NULL, chars INTEGER NOT NULL,
                    verse INTEGER NOT NULL, body BLOB NOT NULL);
"""
_SCHEMA = """
CREATE TABLE meta (run TEXT NOT NULL);
CREATE TABLE works (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, title TEXT NOT NULL, author TEXT,
                    listed INTEGER NOT NULL);
CREATE TABLE units (key TEXT PRIMARY KEY, work TEXT NOT NULL, seq INTEGER NOT NULL, title TEXT NOT NULL,
                    page TEXT NOT NULL UNIQUE, body BLOB NOT NULL);
CREATE INDEX units_work ON units(work, seq);
CREATE TABLE tops (work TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE VIRTUAL TABLE works_fts USING fts5(title, author, tokenize='unicode61 remove_diacritics 0');
"""


@dataclass(frozen=True)
class WorkRow:
    key: str
    title: str
    author: str | None


@dataclass(frozen=True)
class UnitRow:
    key: str
    work: str
    title: str
    page: str  # full page title


def _roman_value(m: re.Match[str]) -> str:
    values = [_ROMAN_VALUES[c] for c in m[0]]
    return str(sum(-v if v < max(values[i + 1 :], default=0) else v for i, v in enumerate(values)))


def natural_key(s: str, *, roman: bool = False) -> list[object]:
    if roman:
        s = _ROMAN.sub(_roman_value, s)
    return [int(t) if t.isdigit() else t for t in _DIGITS.split(s)]


def _text_chars(text: str, blocks: list[tuple[str, str]], dialect: Dialect) -> tuple[int, int]:
    """``(characters of text, of which verse)``; lines that are only a link do not count."""
    stripped, n = _TOC_LINE.subn("", text)
    if n:
        blocks = parse(stripped, dialect).blocks
    verse = sum(len(t) for k, t in blocks if k == "v")
    return verse + sum(len(t) for k, t in blocks if k in ("p", "li")), verse


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


class CatalogIndex:
    def __init__(
        self,
        directory: Path,
        http: HttpClientLike,
        *,
        project: WikiProject = ARWIKISOURCE,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.project = project
        self.path = directory / f"{project.source_id}_catalog.sqlite"
        self._work_dir = directory / f"{project.source_id}-export"
        self._bad_run = directory / f"{project.source_id}_failed.json"  # outside _work_dir, which is cleaned
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._bad_export = False  # the last failure was the export itself (see _bad_run)
        self._current = False  # the index file is known to have SCHEMA_VERSION

    def close(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(5)

    # ---- state -----------------------------------------------------------------------------
    @property
    def building(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    @property
    def ready(self) -> bool:
        return self.path.exists()

    @property
    def failed(self) -> bool:
        return self._failed_at is not None

    def _retry_after(self) -> int:
        if self.ready or self._bad_export:
            return self.project.limit("STALE_RETRY_S")
        return self.project.limit("FAILURE_RETRY_S")

    def _recent_failure(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < self._retry_after()

    def ensure(self) -> None:
        """Start a build when the index is missing, a month old or of an older schema; raise when there is
        nothing to answer from."""
        ready = self.ready
        if (
            not ready
            or self._clock() - self.path.stat().st_mtime > self.project.limit("CATALOG_MAX_AGE_S")
            or not self._has_current_schema()
        ):
            self.start()
        if ready:
            return
        if self._recent_failure():
            raise SourceError(
                "unavailable",
                f"the {self.project.label} export could not be read",
                retry_after=self._retry_after(),
            )
        raise SourceError(
            "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
        )

    def start(self, *, force: bool = False) -> bool:
        with self._lock:
            if self.building or self._stop.is_set() or (not force and self._recent_failure()):
                return False
            self._thread = threading.Thread(
                target=self._build_safely, name=f"{self.project.source_id}-index", daemon=True
            )
            self._thread.start()
            return True

    def wait(self, timeout: float) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout)
        return self.ready and not self.building

    # ---- building --------------------------------------------------------------------------
    def _build_safely(self) -> None:
        self._bad_export = False
        try:
            self._build()
            self._failed_at = None
        except Exception as e:  # noqa: BLE001  (a failed build must not kill the server; reported via search)
            self._failed_at = self._clock()
            log.warning("%s catalogue build failed: %s", self.project.source_id, e)

    @contextmanager
    def _one_at_a_time(self) -> Iterator[None]:
        while not DOWNLOAD_LOCK.acquire(timeout=0.02):
            if self._stop.is_set():
                raise SourceError("preempted", "shutting down")
        try:
            if self._stop.is_set():
                raise SourceError("preempted", "shutting down")
            yield
        finally:
            DOWNLOAD_LOCK.release()

    def _text(self, url: str, accept: str) -> str:
        with self._one_at_a_time():
            return self._http.get_text(url, priority=Ticket(Priority.BACKGROUND), accept=accept)

    def _newest_run(self) -> tuple[str, list[tuple[str, str]]]:
        base = self.project.export_url
        for run in export.runs(self._text(base, "text/html"))[:3]:
            try:
                sums = self._text(f"{base}{run}/xml/bzip2/SHA256SUMS", "text/plain")
            except SourceError as e:
                if e.code != "not_found":
                    raise
                continue  # no checksums yet: the run is not complete
            found = export.parts(sums, run, self.project.db)
            if found:
                return run, found
        raise SourceError("unavailable", "no complete export run found")

    def _fetch(self, run: str, name: str, digest: str) -> Path:
        dest = self._work_dir / name
        if dest.exists() and _sha256(dest) == digest:
            return dest
        part = dest.with_name(name + ".part")
        ticket = Ticket(Priority.BACKGROUND, preemptible=True, should_abort=self._stop.is_set)
        while True:
            try:
                with self._one_at_a_time():
                    self._http.download(
                        f"{self.project.export_url}{run}/xml/bzip2/{name}",
                        part,
                        priority=ticket,
                        max_bytes=self.project.limit("EXPORT_MAX_BYTES"),
                    )
                break
            except SourceError as e:
                if e.code == "too_large":
                    self._remember_bad_export(run)
                if e.code != "preempted" or self._stop.wait(0.1):
                    raise  # an unavailable download also keeps the .part; the next build resumes it
        if _sha256(part) != digest:
            part.unlink(missing_ok=True)
            self._remember_bad_export(run)
            raise SourceError("unavailable", "export checksum mismatch")
        os.replace(part, dest)
        return dest

    def _remember_bad_export(self, run: str) -> None:
        """Persisted, so that a run which failed its checksum (or the size cap) is not fetched again for a
        month, not even after a restart."""
        self._bad_export = True
        self._bad_run.parent.mkdir(parents=True, exist_ok=True)
        self._bad_run.write_text(json.dumps({"run": run, "at": self._clock()}), encoding="utf-8")

    def _is_bad_export(self, run: str) -> bool:
        try:
            record = json.loads(self._bad_run.read_text(encoding="utf-8"))
            age = self._clock() - float(record["at"])
            return bool(record["run"] == run and age < self.project.limit("CATALOG_MAX_AGE_S"))
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _indexed_run(self) -> str | None:
        if not self.ready:
            return None
        with self._reader() as db:
            r = db.execute("SELECT run FROM meta").fetchone()
        return None if r is None else str(r[0])

    def _has_current_schema(self) -> bool:
        if not self._current:  # once true it stays true: this code only writes the current schema
            with self._reader() as db:
                self._current = int(db.execute("PRAGMA user_version").fetchone()[0]) >= SCHEMA_VERSION
        return self._current

    def _build(self) -> None:
        run, found = self._newest_run()
        if run == self._indexed_run() and self._has_current_schema():
            now = self._clock()
            os.utime(self.path, (now, now))
            return
        if self._is_bad_export(run):
            self._bad_export = True
            raise SourceError("unavailable", f"export run {run} failed before; not downloading it again yet")
        self._work_dir.mkdir(parents=True, exist_ok=True)
        for old in self._work_dir.iterdir():
            if not old.name.startswith(f"{self.project.db}-{run}-"):
                old.unlink()
        self._check_space()
        files = [self._fetch(run, name, digest) for name, digest in found]
        self._check_space()
        staging = self._work_dir / "staging.sqlite"
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            staging.unlink(missing_ok=True)
            tmp.unlink(missing_ok=True)
            src = sqlite3.connect(staging)
            db = sqlite3.connect(tmp)
            try:
                src.executescript(_STAGING)
                for f in files:
                    self._stage(src, f)
                self._resolve(src)
                src.commit()
                db.executescript(_SCHEMA)
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                db.execute("INSERT INTO meta(run) VALUES (?)", (run,))
                self._fill(db, src)
                db.commit()
            finally:
                src.close()
                db.close()
            os.replace(tmp, self.path)  # atomic swap
        finally:
            tmp.unlink(missing_ok=True)
            staging.unlink(missing_ok=True)
        shutil.rmtree(self._work_dir, ignore_errors=True)
        self._bad_run.unlink(missing_ok=True)

    def _check_space(self) -> None:
        """A build that would fill the disk is not started; retried like any other failed build."""
        if shutil.disk_usage(self._work_dir).free < self.project.limit("MIN_FREE_BYTES"):
            raise SourceError("unavailable", "not enough free disk space to build the catalogue")

    def _stage(self, src: sqlite3.Connection, path: Path) -> None:
        """Keep the raw text of the main pages and the bodies of all scanned pages (which may sit in another
        part of the export than the pages that transclude them); both live on disk only until the swap."""
        project = self.project
        for page in export.pages(
            path,
            max_bytes=project.limit("XML_MAX_BYTES"),
            work_namespaces=project.work_namespaces,
            scan_names=project.scan_names,
            default_scan_ns=project.scan_ns,
        ):
            if self._stop.is_set():
                raise SourceError("preempted", "shutting down")
            if page.scan:
                body = transclude.body(page.text)
                if body:
                    src.execute(
                        "INSERT OR REPLACE INTO scans VALUES (?,?)",
                        (transclude.scan_key(page.title), zlib.compress(body.encode(), 1)),
                    )
            elif not (
                page.title.startswith(project.skip_prefixes) or page.title.endswith(project.skip_suffixes)
            ):
                src.execute(
                    "INSERT OR REPLACE INTO raw VALUES (?,?,?)",
                    (page.id, page.title, zlib.compress(page.text.encode(), 1)),
                )

    def _resolve(self, src: sqlite3.Connection) -> None:
        """Put the scanned text in place and keep the pages that have something to read."""
        left = self.project.limit("EXPANDED_TOTAL_MAX_BYTES")
        for pid, title, blob in src.execute("SELECT id, title, body FROM raw"):
            if self._stop.is_set():
                raise SourceError("preempted", "shutting down")
            text = raw = zlib.decompress(blob).decode()
            if left > 0:
                expanded = transclude.expand(src, raw)
                if expanded != raw:
                    size = len(expanded.encode())
                    if size <= left:
                        text = expanded
                        left -= size
                    else:
                        log.warning(
                            "%s: expanded text limit reached; later pages are not transcluded",
                            self.project.source_id,
                        )
                        left = 0
            parsed = parse(text, self.project.dialect)
            kinds = {k for k, _ in parsed.blocks}
            if parsed.disambiguation or not kinds & {"p", "v", "li"}:
                continue
            src.execute(
                "INSERT OR REPLACE INTO pages VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    pid,
                    title.split("/", 1)[0],
                    title,
                    parsed.author,
                    json.dumps(parsed.links, ensure_ascii=False),
                    1 if kinds & {"p", "v"} else 0,
                    *_text_chars(text, parsed.blocks, self.project.dialect),
                    zlib.compress(text.encode()),
                ),
            )

    def _fill(self, db: sqlite3.Connection, src: sqlite3.Connection) -> None:
        src.execute("CREATE INDEX pages_root ON pages(root)")
        src.row_factory = sqlite3.Row
        cursor = src.execute(
            "SELECT id, root, title, author, links, prose, chars, verse FROM pages ORDER BY root, id"
        )

        def body(pid: int) -> bytes:
            return bytes(src.execute("SELECT body FROM pages WHERE id = ?", (pid,)).fetchone()[0])

        max_bytes, stored = self.project.index_max_bytes(), 0
        roman = self.project.roman_order
        hidden = 0
        for root, group in groupby(cursor, key=lambda r: str(r["root"])):
            if self._stop.is_set():
                raise SourceError("preempted", "shutting down")
            if max_bytes is not None and stored >= max_bytes:
                log.warning("%s: index size limit reached; later works are left out", self.project.source_id)
                break
            rows = list(group)
            chars = sum(r["chars"] for r in rows)
            if not chars:
                continue  # never keep a book that would open empty
            poem = 2 * sum(r["verse"] for r in rows) >= chars
            listed = poem or chars >= self.project.limit("MIN_TEXT_CHARS")
            hidden += not listed
            head = next((r for r in rows if r["title"] == root), None)
            subs = [r for r in rows if r is not head]
            title = root if head is not None or len(subs) > 1 else str(subs[0]["title"])
            key = f"w{head['id'] if head is not None else rows[0]['id']}"
            author = (head["author"] if head is not None else None) or next(
                (r["author"] for r in rows if r["author"]), None
            )
            if head is not None and subs:
                wanted = [
                    t.split("#")[0].replace("_", " ").strip().rstrip("/") for t in json.loads(head["links"])
                ]
                order = {
                    (root + t if t.startswith("/") else t): i for i, t in reversed(list(enumerate(wanted)))
                }
                subs.sort(
                    key=lambda r: (order.get(r["title"], len(order)), natural_key(r["title"], roman=roman))
                )
                if head["prose"]:  # a root that is only a table of contents is not a unit
                    subs.insert(0, head)
            elif head is not None:
                subs = [head]
            else:
                subs.sort(key=lambda r: natural_key(r["title"], roman=roman))
            if head is not None and head not in subs:
                top = body(head["id"])
                stored += len(top)
                db.execute("INSERT INTO tops VALUES (?,?)", (key, top))
            cur = db.execute(
                "INSERT INTO works(key, title, author, listed) VALUES (?,?,?,?)",
                (key, title, author, int(listed)),
            )
            db.execute(
                "INSERT INTO works_fts(rowid, title, author) VALUES (?,?,?)",
                (cur.lastrowid, norm(title), norm(author or "")),
            )
            for seq, r in enumerate(subs, 1):
                name = str(r["title"])
                short = title if name == title else name.split("/", 1)[-1]
                part = body(r["id"])
                stored += len(part)
                db.execute(
                    "INSERT INTO units VALUES (?,?,?,?,?,?)",
                    (f"p{r['id']}", key, seq, short, name, part),
                )
        log.info("%s: %d short works are kept but not listed", self.project.source_id, hidden)

    # ---- reading ---------------------------------------------------------------------------
    @contextmanager
    def _reader(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(f"{self.path.absolute().as_uri()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def _listed_only(self) -> str:
        """An index of an older schema, still answering while it is rebuilt, is not filtered: what it marked as
        unlisted may have been misread (its books are parsed with the current rules when they are opened)."""
        return "works.listed" if self._has_current_schema() else "1"

    def count(self, *, listed: bool = True) -> int:
        where = self._listed_only() if listed else "1"
        with self._reader() as db:
            return int(db.execute(f"SELECT count(*) FROM works WHERE {where}").fetchone()[0])  # noqa: S608

    def work(self, key: str) -> WorkRow | None:
        with self._reader() as db:
            r = db.execute("SELECT key, title, author FROM works WHERE key = ?", (key,)).fetchone()
        return None if r is None else WorkRow(r["key"], r["title"], r["author"])

    def units(self, work: str) -> list[UnitRow]:
        with self._reader() as db:
            rows = db.execute(
                "SELECT key, work, title, page FROM units WHERE work = ? ORDER BY seq", (work,)
            ).fetchall()
        return [UnitRow(r["key"], r["work"], r["title"], r["page"]) for r in rows]

    def unit(self, *, key: str | None = None, page: str | None = None) -> UnitRow | None:
        sql = (
            "SELECT key, work, title, page FROM units WHERE key = ?"
            if key is not None
            else "SELECT key, work, title, page FROM units WHERE page = ?"
        )
        with self._reader() as db:
            r = db.execute(sql, (key if key is not None else page,)).fetchone()
        return None if r is None else UnitRow(r["key"], r["work"], r["title"], r["page"])

    def work_by_title(self, title: str) -> str | None:
        unit = self.unit(page=title)
        if unit is not None:
            return unit.work
        with self._reader() as db:
            r = db.execute("SELECT key FROM works WHERE title = ?", (title,)).fetchone()
        return None if r is None else str(r["key"])

    def texts(self, work: str) -> tuple[bytes | None, dict[str, bytes]]:
        """The compressed wikitext of a work, read over one connection: the root page that is not a part itself
        (None also for an index built before ``tops``), and each part by its key."""
        with self._reader() as db:
            top = None
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'tops'").fetchone():
                top = db.execute("SELECT body FROM tops WHERE work = ?", (work,)).fetchone()
            rows = db.execute("SELECT key, body FROM units WHERE work = ?", (work,)).fetchall()
        return None if top is None else top["body"], {r["key"]: r["body"] for r in rows}

    def latest(self, page: int) -> tuple[list[WorkRow], bool]:
        """The listed works, newest first: a work's key is ``w`` + the id of its top page (or of its first
        sub-page), and MediaWiki gives page ids in creation order. Pages of ``LATEST_ROW_LIMIT`` rows; whether
        another page follows."""
        size = defaults.LATEST_ROW_LIMIT
        sql = (
            "SELECT key, title, author FROM works"  # noqa: S608
            f" WHERE {self._listed_only()}"
            " ORDER BY CAST(substr(key, 2) AS INTEGER) DESC LIMIT ? OFFSET ?"
        )
        with self._reader() as db:
            rows = db.execute(sql, (size + 1, (page - 1) * size)).fetchall()
        out = [WorkRow(r["key"], r["title"], r["author"]) for r in rows]
        return out[:size], len(out) > size

    def search(self, query: str, page: int) -> tuple[list[WorkRow], bool]:
        ts = terms(query)
        if not ts:
            return [], False
        match = " ".join(f'"{t}"*' for t in ts)
        sql = (
            "SELECT works.key, works.title, works.author FROM works_fts JOIN works ON works.id = works_fts.rowid"  # noqa: S608
            f" WHERE works_fts MATCH ? AND {self._listed_only()}"
            " ORDER BY bm25(works_fts, 5.0, 1.0), works.key LIMIT ? OFFSET ?"
        )
        with self._reader() as db:
            rows = db.execute(sql, (match, PAGE_SIZE + 1, (page - 1) * PAGE_SIZE)).fetchall()
        out = [WorkRow(r["key"], r["title"], r["author"]) for r in rows]
        return out[:PAGE_SIZE], len(out) > PAGE_SIZE
