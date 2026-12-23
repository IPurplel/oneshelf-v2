"""Factbook catalogue index: the repository tarball at the pinned commit -> one SQLite row per country profile.

The tarball is downloaded once at BACKGROUND priority through SourceHttp, read as a stream (nothing is unpacked
to disk), parsed into a temporary database and swapped in atomically. Each row keeps its profile's JSON, so
reading a book needs no further request. The index records its commit: at the pinned commit it is never built
again; after the pin moves, the old index answers until the new one is ready. ``path=None`` keeps it in memory.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import tarfile
import tempfile
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket
from oneshelf.sources.factbook.text import fold, plain

log = logging.getLogger("oneshelf.factbook")

_BUILDING_RETRY_AFTER_S = 15
_FAILURE_RETRY_AFTER_S = 60
_MEMBER = re.compile(r"[^/]+/([a-z][a-z-]{2,60})/([a-z]{2})\.json")
# The profiles whose JSON names no country (oceans, the world), or names one as a list of islands.
_NAMES = {
    "oo": "Southern Ocean",
    "um": "United States Pacific Island Wildlife Refuges",
    "xo": "Indian Ocean",
    "xq": "Arctic Ocean",
    "xx": "World",
    "zh": "Atlantic Ocean",
    "zn": "Pacific Ocean",
}
_SCHEMA = """
CREATE TABLE meta (ref TEXT NOT NULL);
CREATE TABLE works (code TEXT PRIMARY KEY, region TEXT NOT NULL, title TEXT NOT NULL, long_title TEXT NOT NULL,
                    search TEXT NOT NULL, doc BLOB NOT NULL);
"""
_COLUMNS = "code, region, title, long_title, search"


@dataclass(frozen=True)
class Row:
    code: str
    region: str
    title: str
    long_title: str
    search: str


def names(code: str, doc: dict[str, Any]) -> tuple[str, str]:
    """(title, long form or '')."""

    def form(group: str, key: str) -> str:
        try:
            value = plain(doc["Government"][group][key]["text"])
        except (KeyError, TypeError):
            return ""
        return "" if value.lower() == "none" else value

    long = form("Country name", "conventional long form") or form("Union name", "conventional long form")
    short = form("Country name", "conventional short form")
    if len(short) > defaults.FACTBOOK_TITLE_MAX_CHARS:
        short = short.split(" (", 1)[0]
    title = _NAMES.get(code) or short or long or code.upper()
    return title, "" if long == title else long


class CatalogIndex:
    def __init__(
        self,
        path: Path | None,
        http: HttpClientLike,
        *,
        clock: Callable[[], float] = time.monotonic,
        work_dir: Path | None = None,
    ) -> None:
        self.path = path
        self.ref = defaults.FACTBOOK_REF
        self._work_dir = work_dir
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._current = False  # the index on hand is of ``self.ref`` (read once, then remembered)
        self._mem: sqlite3.Connection | None = None
        self._mem_lock = threading.Lock()

    def close(self) -> None:
        with self._mem_lock:
            mem, self._mem = self._mem, None
        if mem is not None:
            mem.close()

    def __del__(self) -> None:
        self.close()

    # ---- state -----------------------------------------------------------------------------
    @property
    def building(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    @property
    def ready(self) -> bool:
        return self._mem is not None if self.path is None else self.path.exists()

    @property
    def current(self) -> bool:
        if not self._current and self.ready:
            try:
                with self._reader() as db:
                    self._current = db.execute("SELECT ref FROM meta").fetchone()[0] == self.ref
            except sqlite3.DatabaseError as e:
                if e.sqlite_errorcode not in (sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_CORRUPT):
                    raise
                log.warning("factbook index is damaged, building it again: %s", e)
                if self.path is not None:
                    self.path.unlink(missing_ok=True)
        return self._current

    def _recent_failure(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < _FAILURE_RETRY_AFTER_S

    def ensure(self) -> None:
        """Start a build when there is no index of the pinned commit; raise ``catalog_building`` /
        ``unavailable`` when there is nothing to answer from yet."""
        if self.current:
            return
        self.start()
        if self.ready:
            return
        if self._recent_failure():
            raise SourceError(
                "unavailable", "the Factbook could not be downloaded", retry_after=_FAILURE_RETRY_AFTER_S
            )
        raise SourceError(
            "catalog_building", "building the catalogue index", retry_after=_BUILDING_RETRY_AFTER_S
        )

    def start(self, *, force: bool = False) -> bool:
        with self._lock:
            if self.building or (not force and (self.current or self._recent_failure())):
                return False
            self._thread = threading.Thread(target=self._build_safely, name="factbook-index", daemon=True)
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
            log.warning("factbook index build failed: %s", e)

    def _scratch(self, suffix: str) -> Path:
        base = self.path if self.path is not None else Path(tempfile.gettempdir()) / "factbook-index"
        name = f"{base.name}{suffix}.{os.getpid()}"
        return base.with_name(name) if self._work_dir is None else self._work_dir / name

    def _build(self) -> None:
        tmp_tar, tmp_db = self._scratch(".tar.tmp"), self._scratch(".tmp")
        build_io.empty_dir(self._work_dir, tmp_db.parent)
        try:
            self._http.download(
                f"https://codeload.github.com/factbook/factbook.json/tar.gz/{self.ref}",
                tmp_tar,
                priority=Ticket(Priority.BACKGROUND),
                max_bytes=defaults.FACTBOOK_TARBALL_MAX_BYTES,
            )
            tmp_db.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp_db)
            try:
                db.executescript(_SCHEMA)
                db.execute("INSERT INTO meta(ref) VALUES (?)", (self.ref,))
                self._fill(db, tmp_tar)
                db.commit()
                if self.path is None:
                    mem = sqlite3.connect(":memory:", check_same_thread=False)
                    db.backup(mem)
                    with self._mem_lock:
                        old, self._mem = self._mem, mem
                    if old is not None:
                        old.close()
                else:
                    db.close()
                    build_io.install(tmp_db, self.path)  # atomic swap
            finally:
                db.close()
            self._current = True
        finally:
            tmp_tar.unlink(missing_ok=True)
            tmp_db.unlink(missing_ok=True)

    @staticmethod
    def _fill(db: sqlite3.Connection, archive: Path) -> None:
        unpacked = count = 0
        try:
            with tarfile.open(archive, "r|gz") as tar:
                for member in tar:
                    if not member.isreg():
                        continue
                    unpacked += member.size
                    if unpacked > defaults.FACTBOOK_UNPACKED_MAX_BYTES:
                        raise SourceError("too_large", "the archive unpacks past its cap")
                    found = _MEMBER.fullmatch(member.name)
                    if found is None:
                        continue
                    if member.size > defaults.FACTBOOK_PROFILE_MAX_BYTES:
                        raise SourceError("too_large", "a profile is larger than its cap")
                    fh = tar.extractfile(member)
                    assert fh is not None  # noqa: S101  (a regular file)
                    raw = fh.read()
                    doc = json.loads(raw)
                    if not isinstance(doc, dict):
                        raise SourceError("parse_error", "a profile that is not an object")
                    region, code = found.group(1), found.group(2)
                    title, long = names(code, doc)
                    db.execute(
                        "INSERT INTO works(code, region, title, long_title, search, doc) VALUES (?,?,?,?,?,?)",
                        (code, region, title, long, fold(f"{title} {long}"), zlib.compress(raw)),
                    )
                    count += 1
        except (tarfile.TarError, EOFError, OSError, zlib.error, ValueError, sqlite3.IntegrityError) as e:
            raise SourceError("parse_error", "not a Factbook archive") from e
        if not count:
            raise SourceError("parse_error", "the archive holds no country profiles")  # keep the old index

    # ---- reading ---------------------------------------------------------------------------
    @contextmanager
    def _reader(self) -> Iterator[sqlite3.Connection]:
        if self.path is None:
            with self._mem_lock:
                if self._mem is None:
                    raise SourceError("catalog_building", "building the catalogue index")
                yield self._mem
            return
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        try:
            yield db
        finally:
            db.close()

    def count(self) -> int:
        with self._reader() as db:
            return int(db.execute("SELECT count(*) FROM works").fetchone()[0])

    def get(self, code: str) -> Row | None:
        with self._reader() as db:
            r = db.execute(f"SELECT {_COLUMNS} FROM works WHERE code = ?", (code,)).fetchone()  # noqa: S608
            return None if r is None else Row(*r)

    def rows(self) -> list[Row]:
        with self._reader() as db:
            found = db.execute(f"SELECT {_COLUMNS} FROM works ORDER BY title, code")  # noqa: S608
            return [Row(*r) for r in found]

    def document(self, code: str) -> dict[str, Any]:
        with self._reader() as db:
            r = db.execute("SELECT doc FROM works WHERE code = ?", (code,)).fetchone()
        if r is None:
            raise SourceError("not_found", "no such country profile")
        doc: dict[str, Any] = json.loads(zlib.decompress(r[0]))
        return doc
