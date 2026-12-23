"""OpenITI catalogue index: the release metadata TSV -> SQLite FTS5, built in the background (like Gutenberg).

The TSV (~12 MB, one row per text version) is downloaded at BACKGROUND priority through SourceHttp, parsed into a
temporary file and swapped in atomically, so searches never see a half-built index. One builder thread at a time.
An existing index keeps answering while a stale one is rebuilt. ``path=None`` keeps the index in memory.
"""

from __future__ import annotations

import csv
import logging
import os
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket
from oneshelf.sources.openiti.normalize import norm, terms

log = logging.getLogger("oneshelf.openiti")

PAGE_SIZE = 20
BUILDING_RETRY_AFTER_S = 30
FAILURE_RETRY_AFTER_S = 60
SEP = " :: "

_SCHEMA = """
CREATE TABLE works (key TEXT PRIMARY KEY, book TEXT NOT NULL, title_ar TEXT NOT NULL, title_lat TEXT NOT NULL,
                    author_ar TEXT NOT NULL, author_lat TEXT NOT NULL, died TEXT NOT NULL,
                    local_path TEXT NOT NULL, rep INTEGER NOT NULL);
CREATE VIRTUAL TABLE works_fts USING fts5(title, author, tokenize='unicode61 remove_diacritics 0');
"""


@dataclass(frozen=True)
class WorkRow:
    key: str
    title_ar: str
    title_lat: str
    author_ar: str
    author_lat: str
    died: str
    local_path: str

    @property
    def title(self) -> str:
        return _first(self.title_ar) or _first(self.title_lat) or self.key

    @property
    def alt_titles(self) -> tuple[str, ...]:
        parts = [*_parts(self.title_ar), *_parts(self.title_lat)]
        return tuple(dict.fromkeys(p for p in parts if p != self.title))

    @property
    def creator(self) -> str | None:
        return _first(self.author_ar) or _first(self.author_lat) or None


def _parts(s: str) -> list[str]:
    return [p.strip() for p in s.split("::") if p.strip()]


def _first(s: str) -> str:
    p = _parts(s)
    return p[0] if p else ""


def _row(r: sqlite3.Row) -> WorkRow:
    return WorkRow(
        r["key"], r["title_ar"], r["title_lat"], r["author_ar"], r["author_lat"], r["died"], r["local_path"]
    )


def _rank(r: dict[str, str]) -> tuple[int, int, str]:
    """Representative version of a book: the primary version first, then the longest text, then the name."""
    size = int(r["char_length"]) if r["char_length"].isdigit() else 0
    return (0 if r["status"] == "pri" else 1, -size, r["version_uri"])


class CatalogIndex:
    def __init__(
        self,
        path: Path | None,
        http: HttpClientLike,
        metadata_url: str,
        *,
        clock: Callable[[], float] = time.time,
        work_dir: Path | None = None,
    ) -> None:
        self.path = path
        self._work_dir = work_dir
        self._http = http
        self._url = metadata_url
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._built_at: float | None = None
        self._failed_at: float | None = None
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

    def _age(self) -> float | None:
        if not self.ready:
            return None
        if self._built_at is not None:
            return self._clock() - self._built_at
        return self._clock() - (self.path.stat().st_mtime if self.path is not None else 0.0)

    def _recent_failure(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < FAILURE_RETRY_AFTER_S

    def ensure(self) -> None:
        """(Re)start a build when the index is missing or older than OPENITI_CATALOG_MAX_AGE_S, then raise
        ``catalog_building`` / ``unavailable`` when there is nothing to answer from yet."""
        age = self._age()
        if age is None or age > defaults.OPENITI_CATALOG_MAX_AGE_S:
            self.start()
        if age is None:
            if self._recent_failure():
                raise SourceError(
                    "unavailable",
                    "the OpenITI catalogue could not be downloaded",
                    retry_after=FAILURE_RETRY_AFTER_S,
                )
            raise SourceError(
                "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
            )

    def start(self, *, force: bool = False) -> bool:
        with self._lock:
            if self.building or (not force and self._recent_failure()):
                return False
            self._thread = threading.Thread(target=self._build_safely, name="openiti-index", daemon=True)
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
            log.warning("openiti catalogue build failed: %s", e)

    def _scratch(self, suffix: str) -> Path:
        base = self.path if self.path is not None else Path(tempfile.gettempdir()) / "openiti-index"
        name = f"{base.name}{suffix}.{os.getpid()}"
        return base.with_name(name) if self._work_dir is None else self._work_dir / name

    def _build(self) -> None:
        tmp_tsv, tmp_db = self._scratch(".tsv.tmp"), self._scratch(".tmp")
        build_io.empty_dir(self._work_dir, tmp_db.parent)
        try:
            self._http.download(
                self._url, tmp_tsv, priority=Ticket(Priority.BACKGROUND), max_bytes=defaults.BOOK_MAX_BYTES
            )
            tmp_db.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp_db)
            try:
                db.executescript(_SCHEMA)
                self._fill(db, tmp_tsv)
                db.commit()
                if self.path is None:
                    mem = sqlite3.connect(":memory:", check_same_thread=False)
                    mem.row_factory = sqlite3.Row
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
            self._built_at = self._clock()
        finally:
            tmp_tsv.unlink(missing_ok=True)
            tmp_db.unlink(missing_ok=True)

    @staticmethod
    def _fill(db: sqlite3.Connection, tsv: Path) -> None:
        reps: dict[str, dict[str, str]] = {}
        rows: list[dict[str, str]] = []
        with tsv.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
                r = {k: (v or "").strip() for k, v in r.items() if k}
                if r.get("language") != "ara" or r.get("uncorrected_OCR") == "True":
                    continue
                if not r.get("version_uri") or not r.get("local_path") or not r.get("book"):
                    continue
                rows.append(r)
                best = reps.get(r["book"])
                if best is None or _rank(r) < _rank(best):
                    reps[r["book"]] = r
        if not rows:
            raise SourceError("parse_error", "the catalogue lists no texts")  # keep the old index
        for r in rows:
            is_rep = reps[r["book"]] is r
            cur = db.execute(
                "INSERT INTO works(key, book, title_ar, title_lat, author_ar, author_lat, died, local_path, rep)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    r["version_uri"],
                    r["book"],
                    r.get("title_ar", ""),
                    r.get("title_lat", ""),
                    r.get("author_ar", ""),
                    r.get("author_lat", ""),
                    r.get("date", ""),
                    r["local_path"],
                    1 if is_rep else 0,
                ),
            )
            if is_rep:
                db.execute(
                    "INSERT INTO works_fts(rowid, title, author) VALUES (?,?,?)",
                    (
                        cur.lastrowid,
                        norm(f"{r.get('title_ar', '')} {r.get('title_lat', '')}"),
                        norm(f"{r.get('author_ar', '')} {r.get('author_lat', '')} {r['book']}"),
                    ),
                )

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
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def count(self) -> int:
        with self._reader() as db:
            return int(db.execute("SELECT count(*) FROM works WHERE rep = 1").fetchone()[0])

    def get(self, key: str) -> WorkRow | None:
        with self._reader() as db:
            r = db.execute("SELECT * FROM works WHERE key = ?", (key,)).fetchone()
            return None if r is None else _row(r)

    def search(self, query: str, page: int) -> tuple[list[WorkRow], bool]:
        ts = terms(query)
        if not ts:
            return [], False
        match = " ".join(f'"{t}"*' for t in ts)
        sql = (
            "SELECT works.* FROM works_fts JOIN works ON works.rowid = works_fts.rowid"
            " WHERE works_fts MATCH ? ORDER BY bm25(works_fts, 5.0, 1.0), works.key LIMIT ? OFFSET ?"
        )
        with self._reader() as db:
            rows = [
                _row(r) for r in db.execute(sql, (match, PAGE_SIZE + 1, (page - 1) * PAGE_SIZE)).fetchall()
            ]
        return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE

    def latest(self, page: int) -> tuple[list[WorkRow], bool]:
        """One version per book (the one search shows), the latest authors first: the release metadata records
        no date of addition, only the author's death year (AH), which also leads every version URI. Ties keep
        the corpus's own order (by version URI). Pages of ``LATEST_ROW_LIMIT`` rows; whether another follows."""
        size = defaults.LATEST_ROW_LIMIT
        sql = "SELECT * FROM works WHERE rep = 1 ORDER BY CAST(died AS INTEGER) DESC, key LIMIT ? OFFSET ?"
        with self._reader() as db:
            rows = [_row(r) for r in db.execute(sql, (size + 1, (page - 1) * size)).fetchall()]
        return rows[:size], len(rows) > size
