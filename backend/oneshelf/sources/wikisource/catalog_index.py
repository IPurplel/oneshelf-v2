"""Local index of one wiki (``project``): the content export -> SQLite (titles FTS5 + compressed wikitext).

The export is downloaded at preemptible BACKGROUND priority (resumable ``.part``), checked against SHA256SUMS,
stream-parsed and deleted; the index is swapped in atomically. One builder thread at a time; an existing index
keeps answering while a newer one is built.

Downloads, staging and the half-written index are kept in ``work_dir`` (on the cache disk, see ``build_io``);
only the finished index is put in ``directory``.

The build survives a restart: ``staging.sqlite`` and the half-written index (``.tmp``) are committed in chunks
with a checkpoint, and are deleted only when the build completes or the export run (or the schema) changes.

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
from oneshelf.sources import build_io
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
CREATE TABLE checkpoint (signature TEXT NOT NULL, raw_rows INTEGER NOT NULL, linked_id INTEGER NOT NULL,
                         linked_rows INTEGER NOT NULL, page_rows INTEGER NOT NULL, budget INTEGER NOT NULL);
CREATE TABLE parts (name TEXT PRIMARY KEY, pages INTEGER NOT NULL, done INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE raw (id INTEGER PRIMARY KEY, title TEXT NOT NULL, body BLOB NOT NULL);
CREATE TABLE scans (title TEXT PRIMARY KEY, body BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE pages (id INTEGER PRIMARY KEY, root TEXT NOT NULL, title TEXT NOT NULL, author TEXT,
                    links TEXT NOT NULL, prose INTEGER NOT NULL, chars INTEGER NOT NULL,
                    verse INTEGER NOT NULL, body BLOB NOT NULL);
"""
# where to take a half-read part up again; added to a staging file that has none, which keeps working
_POSITIONS = """
CREATE TABLE IF NOT EXISTS positions (name TEXT PRIMARY KEY, pages INTEGER NOT NULL, offset INTEGER NOT NULL,
                                      skip INTEGER NOT NULL, bytes INTEGER NOT NULL) WITHOUT ROWID
"""
# in the new index while it is being filled; dropped before it replaces the old one
_FILL_CHECKPOINT = """
CREATE TABLE checkpoint (root TEXT, sorted_rows INTEGER NOT NULL, stored INTEGER NOT NULL,
                         hidden INTEGER NOT NULL, done INTEGER NOT NULL);
INSERT INTO checkpoint VALUES (NULL, 0, 0, 0, 0);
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


_STEPS = {"reading": 1, "linking": 2, "sorting": 3}


@dataclass
class BuildProgress:
    """Where the running build is. The rate is measured since this process took the stage up."""

    stage: str  # a key of _STEPS
    total: int  # bytes of the export (reading) or pages (linking, sorting)
    done: int
    since: float
    base: int
    at: float

    def eta_s(self) -> float | None:
        moved, spent = self.done - self.base, self.at - self.since
        if moved <= 0 or spent <= 0:
            return None
        return max(0, self.total - self.done) * spent / moved

    def describe(self) -> str:
        percent = min(100, 100 * self.done // self.total) if self.total else 0
        eta = self.eta_s()
        if eta is None:
            left = "time left not yet known"
        elif eta >= 5400:
            left = f"about {round(eta / 3600)} h left in this step"
        else:
            left = f"about {max(1, round(eta / 60))} min left in this step"
        return f"step {_STEPS[self.stage]} of {len(_STEPS)} ({self.stage}), {percent}%, {left}"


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


def _free(path: Path) -> int:
    """Free bytes on the disk that holds ``path``, which may not exist yet."""
    while not path.exists() and path != path.parent:
        path = path.parent
    return int(shutil.disk_usage(path).free)


class CatalogIndex:
    def __init__(
        self,
        directory: Path,
        http: HttpClientLike,
        *,
        project: WikiProject = ARWIKISOURCE,
        clock: Callable[[], float] = time.time,
        work_dir: Path | None = None,
    ) -> None:
        self.project = project
        self.path = directory / f"{project.source_id}_catalog.sqlite"
        old = directory / f"{project.source_id}-export"  # where builds without a work_dir write
        self._work_dir = old if work_dir is None else work_dir
        self._old_dir = None if work_dir is None else old
        self._cache_work, self._data_work = work_dir, old
        self._reserve = 0  # cache-disk room kept for the caches while the build works there
        self._bad_run = directory / f"{project.source_id}_failed.json"  # outside _work_dir, which is cleaned
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._bad_export = False  # the last failure was the export itself (see _bad_run)
        self._current = False  # the index file is known to have SCHEMA_VERSION
        self._progress: BuildProgress | None = None
        self._logged_at = 0.0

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
    def progress(self) -> str | None:
        """The running build's step and an estimate from its measured speed; None when nothing is known."""
        p = self._progress
        return p.describe() if p is not None and self.building else None

    def _begin(self, stage: str, total: int, done: int) -> None:
        now = self._clock()
        self._progress = BuildProgress(stage, total, done, since=now, base=done, at=now)
        self._logged_at = now

    def _advance(self, done: int) -> None:
        p = self._progress
        if p is None:
            return
        p.done, p.at = done, self._clock()
        if p.at - self._logged_at >= self.project.limit("BUILD_LOG_S"):
            self._logged_at = p.at
            log.info("%s catalogue build: %s", self.project.source_id, p.describe())

    def _check_stop(self) -> None:
        if self._stop.is_set():
            raise SourceError("preempted", "shutting down")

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
        detail = "building the catalogue index"
        if now := self.progress:
            detail += f": {now}"
        raise SourceError("catalog_building", detail, retry_after=BUILDING_RETRY_AFTER_S)

    def start(self, *, force: bool = False) -> bool:
        with self._lock:
            if self.building or self._stop.is_set() or (not force and self._recent_failure()):
                return False
            self._thread = threading.Thread(
                target=self._build_safely, name=f"{self.project.source_id}-index", daemon=True
            )
            self._thread.start()
            return True

    def resume_interrupted(self) -> bool:
        """Start the build again when an earlier one left its files; without any, no request is made."""
        dirs = [d for d in (self._cache_work, self._data_work) if d is not None and d.is_dir()]
        return any(any(d.iterdir()) for d in dirs) and self.start()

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
        self._progress = None
        run, found = self._newest_run()
        if run == self._indexed_run() and self._has_current_schema():
            now = self._clock()
            os.utime(self.path, (now, now))
            self._drop_scratch()  # left over if the process died at the swap
            return
        if self._is_bad_export(run):
            self._bad_export = True
            raise SourceError("unavailable", f"export run {run} failed before; not downloading it again yet")
        self._choose_disk()
        self._work_dir.mkdir(parents=True, exist_ok=True)
        self._move_old_scratch()
        for old in self._work_dir.iterdir():
            if not old.name.startswith((f"{self.project.db}-{run}-", self._staging.name, self._tmp.name)):
                old.unlink()
        signature = json.dumps([run, SCHEMA_VERSION, found])
        if self._staging.exists() and not self._belongs(signature):
            self._discard_staging()
        self._check_space()
        files = [self._fetch(run, name, digest) for name, digest in found]
        if self._reserve and self._cache_work is not None:  # hours may have passed: the caches hold more now
            self._reserve = build_io.cache_reserve(self._cache_work)
        self._check_space()
        try:
            self._assemble(run, signature, files)
        except sqlite3.DatabaseError as e:
            if type(e) is sqlite3.DatabaseError:  # damaged files would fail the same way every time
                self._discard_staging()
            raise
        build_io.install(self._tmp, self.path)  # atomic swap
        self._drop_scratch()
        self._bad_run.unlink(missing_ok=True)

    def _choose_disk(self) -> None:
        """Build on the cache disk when it has room beside the caches' caps, else on the data disk (where
        scratch commits are unsynced and chunked), so a big build never waits forever for room. What the build
        already holds on either disk counts, and is moved to the chosen one."""
        cache, data = self._cache_work, self._data_work
        if cache is None:
            return
        need = self.project.limit("MIN_FREE_BYTES")
        old_tmp = [self._old_tmp, self._old_tmp.with_name(self._old_tmp.name + "-journal")]
        on_data = [f for f in (list(data.iterdir()) if data.is_dir() else []) + old_tmp if f.is_file()]
        on_cache = [f for f in (list(cache.iterdir()) if cache.is_dir() else []) if f.is_file()]
        held = sum(f.stat().st_size for f in on_data + on_cache)
        reserve = build_io.cache_reserve(cache)
        if _free(cache) + held - reserve >= need or _free(data) + held < need:
            self._work_dir, self._old_dir, self._reserve = cache, data, reserve
            return
        log.info(
            "%s catalogue build: the cache disk is kept for the caches; building on the data disk",
            self.project.source_id,
        )
        self._work_dir, self._old_dir, self._reserve = data, None, 0
        data.mkdir(parents=True, exist_ok=True)
        for f in on_cache:
            self._check_stop()
            tmp = f.name.startswith(self._old_tmp.name)
            build_io.install(f, self._old_tmp.with_name(f.name) if tmp else data / f.name)
        shutil.rmtree(cache, ignore_errors=True)

    def _move_old_scratch(self) -> None:
        """An export and a half-finished build that an earlier version left in the data directory are moved
        to the work directory once, so nothing is downloaded or built again."""
        if self._old_dir is None:
            return
        files = list(self._old_dir.iterdir()) if self._old_dir.is_dir() else []
        files += [
            f
            for f in (self._old_tmp, self._old_tmp.with_name(self._old_tmp.name + "-journal"))
            if f.is_file()
        ]
        for f in files:
            self._check_stop()
            build_io.install(f, self._work_dir / f.name)
        shutil.rmtree(self._old_dir, ignore_errors=True)

    def _drop_scratch(self) -> None:
        shutil.rmtree(self._work_dir, ignore_errors=True)
        if self._old_dir is not None:
            shutil.rmtree(self._old_dir, ignore_errors=True)
            self._old_tmp.unlink(missing_ok=True)

    @property
    def _old_tmp(self) -> Path:
        return self.path.with_name(self.path.name + ".tmp")

    @property
    def _staging(self) -> Path:
        return self._work_dir / "staging.sqlite"

    @property
    def _tmp(self) -> Path:
        return self._old_tmp if self._old_dir is None else self._work_dir / self._old_tmp.name

    def _discard_staging(self) -> None:
        for path in (self._staging, self._tmp):
            path.unlink(missing_ok=True)
            path.with_name(path.name + "-journal").unlink(missing_ok=True)

    def _belongs(self, signature: str) -> bool:
        """Whether the staging file is of this export run and can be continued."""
        try:
            db = sqlite3.connect(self._staging)
            try:
                row = db.execute("SELECT signature FROM checkpoint").fetchone()
            finally:
                db.close()
        except sqlite3.DatabaseError:
            return False
        return row is not None and row[0] == signature

    def _assemble(self, run: str, signature: str, files: list[Path]) -> None:
        if not self._staging.exists():
            self._discard_staging()  # a half-written index without its staging file
        src = build_io.scratch_db(self._staging)
        try:
            if not src.execute("SELECT 1 FROM sqlite_master WHERE name = 'checkpoint'").fetchone():
                src.executescript("BEGIN;" + _STAGING)  # one transaction with the first checkpoint
                src.execute(
                    "INSERT INTO checkpoint VALUES (?,0,-1,0,0,?)",
                    (signature, self.project.limit("EXPANDED_TOTAL_MAX_BYTES")),
                )
                src.commit()
            self._stage(src, files)
            self._resolve(src)
            db = build_io.scratch_db(self._tmp)
            try:
                made = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
                if "meta" in made and "checkpoint" not in made:
                    return  # filled by an earlier try that ended while the index was put in place
                if "checkpoint" not in made:
                    db.close()
                    self._tmp.unlink(missing_ok=True)
                    db = build_io.scratch_db(self._tmp)
                    db.executescript("BEGIN;" + _SCHEMA + _FILL_CHECKPOINT)
                    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                    db.execute("INSERT INTO meta(run) VALUES (?)", (run,))
                    db.commit()
                self._fill(db, src)
                db.execute("DROP TABLE checkpoint")
                db.commit()
            finally:
                db.close()
        finally:
            src.close()  # an uncommitted chunk is rolled back; the checkpoint stays true

    def _check_space(self) -> None:
        """A build that would fill the disk is not started; retried like any other failed build. What an
        earlier try of this build already holds counts towards the room it needs."""
        files = set(self._work_dir.iterdir()) | {self._tmp}
        held = sum(f.stat().st_size for f in files if f.is_file())
        if _free(self._work_dir) + held - self._reserve < self.project.limit("MIN_FREE_BYTES"):
            raise SourceError("unavailable", "not enough free disk space to build the catalogue")

    def _stage(self, src: sqlite3.Connection, files: list[Path]) -> None:
        """Keep the raw text of the main pages and the bodies of all scanned pages (which may sit in another
        part of the export than the pages that transclude them); both live on disk only until the swap.
        A part taken up again is read from the bz2 stream where the last commit was (``export.Position``)."""
        project = self.project
        state = {r[0]: (r[1], r[2]) for r in src.execute("SELECT name, pages, done FROM parts")}
        src.execute(_POSITIONS)
        saved_at = {
            r[0]: (r[1], export.Position(r[2], r[3], r[4]))
            for r in src.execute("SELECT name, pages, offset, skip, bytes FROM positions")
        }
        sizes = {f.name: f.stat().st_size for f in files}
        total = sum(sizes.values())
        before = sum(sizes[n] for n, (_, done) in state.items() if done)
        if all(state.get(f.name, (0, 0))[1] for f in files):
            return
        if saved := sum(pages for pages, _ in state.values()):
            log.info("%s catalogue build: resuming, %d pages already saved", project.source_id, saved)
        self._begin("reading", total, before)
        every = project.limit("BUILD_COMMIT_PAGES")
        for path in files:
            skip, done = state.get(path.name, (0, 0))
            if done:
                continue
            # a position may lie before the last commit (saved while passing, or by this code before an
            # older version went on with the part): the rest up to the commit is then passed by counting
            seen, start = saved_at.get(path.name, (0, None))
            if seen > skip:
                seen, start = 0, None
            fresh = rows = 0
            position = start
            if start:
                log.info(
                    "%s catalogue build: taking %s up at byte %d, passing %d pages",
                    project.source_id,
                    path.name,
                    start.offset,
                    start.skip,
                )
            elif skip:
                log.info(
                    "%s catalogue build: no saved position in %s; reading it from its start",
                    project.source_id,
                    path.name,
                )

            def save_position() -> None:
                if position is not None:  # noqa: B023
                    src.execute(
                        "INSERT OR REPLACE INTO positions VALUES (?,?,?,?,?)",
                        (path.name, seen, position.offset, position.skip, position.bytes),  # noqa: B023
                    )

            def commit(finished: int) -> None:
                nonlocal fresh, rows
                src.execute("INSERT OR REPLACE INTO parts VALUES (?,?,?)", (path.name, seen, finished))  # noqa: B023
                save_position()  # noqa: B023
                src.execute("UPDATE checkpoint SET raw_rows = raw_rows + ?", (rows,))
                src.commit()
                fresh = rows = 0

            with path.open("rb") as raw:
                for page in export.pages(
                    raw,
                    max_bytes=project.limit("XML_MAX_BYTES"),
                    work_namespaces=project.work_namespaces,
                    scan_names=project.scan_names,
                    default_scan_ns=project.scan_ns,
                    start=start,
                    check=self._check_stop,
                ):
                    self._check_stop()
                    seen += 1
                    if seen <= skip:
                        if seen % every == 0:  # so that a stop while passing does not start over
                            position = page.position
                            save_position()
                            src.commit()
                        continue
                    if seen == skip + 1 and skip:
                        self._begin("reading", total, before + raw.tell())  # skipping is not the speed
                    rows += self._store(src, page)
                    position = page.position
                    fresh += 1
                    if fresh >= every:
                        commit(0)
                    self._advance(before + raw.tell())
            commit(1)
            before += sizes[path.name]

    def _store(self, src: sqlite3.Connection, page: export.Page) -> int:
        """Stage one page; the number of rows that linking will have to read."""
        project = self.project
        if page.scan:
            body = transclude.body(page.text)
            if body:
                src.execute(
                    "INSERT OR REPLACE INTO scans VALUES (?,?)",
                    (transclude.scan_key(page.title), zlib.compress(body.encode(), 1)),
                )
        elif not (page.title.startswith(project.skip_prefixes) or page.title.endswith(project.skip_suffixes)):
            src.execute(
                "INSERT OR REPLACE INTO raw VALUES (?,?,?)",
                (page.id, page.title, zlib.compress(page.text.encode(), 1)),
            )
            return 1
        return 0

    def _resolve(self, src: sqlite3.Connection) -> None:
        """Put the scanned text in place and keep the pages that have something to read. Raw pages are taken
        by id, a chunk at a time, each chunk committed with the last id it reached."""
        total, last, linked, left = src.execute(
            "SELECT raw_rows, linked_id, linked_rows, budget FROM checkpoint"
        ).fetchone()
        every = self.project.limit("BUILD_COMMIT_PAGES")
        self._begin("linking", total, linked)
        while True:
            self._check_stop()
            batch = src.execute(
                "SELECT id, title, body FROM raw WHERE id > ? ORDER BY id LIMIT ?", (last, every)
            ).fetchall()
            if not batch:
                return
            kept = 0
            for pid, title, blob in batch:
                self._check_stop()
                text = raw = zlib.decompress(blob).decode()
                if left > 0:
                    expanded = transclude.expand(src, raw, self.project.scan_names)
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
                kept += self._keep(src, pid, title, text)
                linked += 1
                self._advance(linked)
            last = batch[-1][0]
            src.execute(
                "UPDATE checkpoint SET linked_id = ?, linked_rows = ?, page_rows = page_rows + ?, budget = ?",
                (last, linked, kept, left),
            )
            src.commit()

    def _keep(self, src: sqlite3.Connection, pid: int, title: str, text: str) -> int:
        parsed = parse(text, self.project.dialect)
        kinds = {k for k, _ in parsed.blocks}
        if parsed.disambiguation or not kinds & {"p", "v", "li"}:
            return 0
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
        return 1

    def _fill(self, db: sqlite3.Connection, src: sqlite3.Connection) -> None:
        src.execute("CREATE INDEX IF NOT EXISTS pages_root ON pages(root)")
        total = src.execute("SELECT page_rows FROM checkpoint").fetchone()[0]
        after, sorted_rows, stored, hidden, done = db.execute("SELECT * FROM checkpoint").fetchone()
        if done:
            return
        self._begin("sorting", total, sorted_rows)
        src.row_factory = sqlite3.Row
        cursor = src.execute(
            "SELECT id, root, title, author, links, prose, chars, verse FROM pages"
            " WHERE ? IS NULL OR root > ? ORDER BY root, id",
            (after, after),
        )

        def body(pid: int) -> bytes:
            return bytes(src.execute("SELECT body FROM pages WHERE id = ?", (pid,)).fetchone()[0])

        max_bytes = self.project.index_max_bytes()
        roman = self.project.roman_order
        every, fresh = self.project.limit("BUILD_COMMIT_PAGES"), 0

        def commit(root: str | None, finished: int) -> None:
            db.execute(
                "UPDATE checkpoint SET root = coalesce(?, root), sorted_rows = ?, stored = ?, hidden = ?,"
                " done = ?",
                (root, sorted_rows, stored, hidden, finished),
            )
            db.commit()

        previous: str | None = None
        for root, group in groupby(cursor, key=lambda r: str(r["root"])):
            self._check_stop()
            if fresh >= every:  # between two works: all of the previous one is written
                commit(previous, 0)
                fresh = 0
            previous = root
            if max_bytes is not None and stored >= max_bytes:
                log.warning("%s: index size limit reached; later works are left out", self.project.source_id)
                break
            rows = list(group)
            fresh += len(rows)
            sorted_rows += len(rows)
            self._advance(sorted_rows)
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
        commit(previous, 1)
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
