"""Open Hadith index: the pinned commit's archive -> SQLite (hadith text + contentless FTS5 of the text without
diacritics), built in the background. The repository is static, so an index of the pinned commit never goes stale.

The archive is kept under ``work_dir`` until the index is installed, so a restart in between does not download it
again. It is read as a stream and only the nine expected members are read; nothing is unpacked to disk.
"""

from __future__ import annotations

import csv
import io
import logging
import sqlite3
import tarfile
import threading
import time
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket
from oneshelf.sources.openhadith.books import BOOKS
from oneshelf.sources.openiti.normalize import norm, terms

log = logging.getLogger("oneshelf.openhadith")

BUILDING_RETRY_AFTER_S = 20
FAILURE_RETRY_AFTER_S = 60

_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE hadith (id INTEGER PRIMARY KEY, book TEXT NOT NULL, n INTEGER NOT NULL, body TEXT NOT NULL);
CREATE INDEX hadith_book ON hadith(book, n);
CREATE VIRTUAL TABLE hadith_fts USING fts5(body, content='', tokenize='unicode61 remove_diacritics 0');
"""


def clean(text: str) -> str:
    """Drop the right-to-left marks the files put around names (and any other control or format character) and
    collapse the double spaces they leave."""
    kept = "".join(
        " " if c.isspace() else c for c in text if c.isspace() or unicodedata.category(c)[0] != "C"
    )
    return " ".join(kept.split())


class HadithIndex:
    def __init__(
        self,
        path: Path,
        http: HttpClientLike,
        url: str,
        ref: str,
        *,
        work_dir: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.path = path
        self._work_dir = work_dir if work_dir is not None else path.parent
        self._http = http
        self._url = url
        self._ref = ref
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None
        self._ready = False

    # ---- state -----------------------------------------------------------------------------
    @property
    def archive(self) -> Path:
        return self._work_dir / f"openhadith-{self._ref}.tar.gz"

    @property
    def part(self) -> Path:
        return self.archive.with_name(self.archive.name + ".part")

    @property
    def building(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    @property
    def ready(self) -> bool:
        """An index of the pinned commit is in place (checked once)."""
        if not self._ready and self.path.exists():
            try:
                with self._reader() as db:
                    row = db.execute("SELECT value FROM meta WHERE key = 'ref'").fetchone()
                self._ready = row is not None and row[0] == self._ref
            except sqlite3.Error:
                return False
        return self._ready

    def _recent_failure(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < FAILURE_RETRY_AFTER_S

    def ensure(self) -> None:
        """Start a build when there is no index, and raise ``catalog_building`` / ``unavailable``."""
        if self.ready:
            return
        self.start()
        if self._recent_failure():
            raise SourceError(
                "unavailable", "the hadith books could not be downloaded", retry_after=FAILURE_RETRY_AFTER_S
            )
        raise SourceError("catalog_building", "building the hadith index", retry_after=BUILDING_RETRY_AFTER_S)

    def start(self) -> bool:
        with self._lock:
            if self.building or self.ready or self._recent_failure():
                return False
            self._thread = threading.Thread(target=self._build_safely, name="openhadith-index", daemon=True)
            self._thread.start()
            return True

    def wait(self, timeout: float) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout)
        return not self.building and self.ready

    # ---- building --------------------------------------------------------------------------
    def _build_safely(self) -> None:
        try:
            self._build()
            self._failed_at = None
        except Exception as e:  # noqa: BLE001  (a failed build must not kill the server; reported via search)
            self._failed_at = self._clock()
            log.warning("openhadith index build failed: %s", e)

    def _download(self) -> None:
        if self.archive.exists():
            return  # downloaded before a restart
        # a download that fails keeps or drops its own part: what is left can be resumed
        self._http.download(
            self._url,
            self.part,
            priority=Ticket(Priority.BACKGROUND),
            max_bytes=defaults.OPENHADITH_ARCHIVE_MAX_BYTES,
        )
        self.part.replace(self.archive)

    def _build(self) -> None:
        self._work_dir.mkdir(parents=True, exist_ok=True)
        self._download()
        tmp = self._work_dir / f"{self.path.name}.tmp"
        try:
            tmp.unlink(missing_ok=True)
            db = build_io.scratch_db(tmp)
            try:
                db.executescript(_SCHEMA)
                self._fill(db)
                db.execute("INSERT INTO meta(key, value) VALUES ('ref', ?)", (self._ref,))
                db.commit()
            finally:
                db.close()
            build_io.install(tmp, self.path)  # atomic swap
        except (tarfile.TarError, csv.Error, UnicodeError, EOFError, SourceError):
            self.archive.unlink(missing_ok=True)  # a bad archive is downloaded again
            raise
        finally:
            tmp.unlink(missing_ok=True)
        self.archive.unlink(missing_ok=True)

    def _fill(self, db: sqlite3.Connection) -> None:
        wanted = {b.path: b.key for b in BOOKS}
        csv.field_size_limit(defaults.OPENHADITH_CSV_MAX_BYTES)  # commentary cells pass the 128 KiB default
        found: set[str] = set()
        rowid = 0
        with tarfile.open(self.archive, "r|gz") as tar:
            for member in tar:
                book = wanted.get(member.name.partition("/")[2])
                if book is None or not member.isfile():
                    continue
                if member.size > defaults.OPENHADITH_CSV_MAX_BYTES:
                    raise SourceError("too_large", "a hadith file exceeds the size cap")
                fh = tar.extractfile(member)
                text = io.StringIO(fh.read().decode("utf-8-sig") if fh is not None else "", newline="")
                for row in csv.reader(text):
                    if len(row) < 2 or not row[0].strip().isdigit():
                        continue
                    body = clean(row[1])
                    if not body:
                        continue
                    rowid += 1
                    db.execute(
                        "INSERT INTO hadith(id, book, n, body) VALUES (?,?,?,?)",
                        (rowid, book, int(row[0]), body),
                    )
                    db.execute("INSERT INTO hadith_fts(rowid, body) VALUES (?,?)", (rowid, norm(body)))
                    found.add(book)
        if len(found) != len(BOOKS):
            raise SourceError("parse_error", "the archive lacks some of the books")

    # ---- reading ---------------------------------------------------------------------------
    @contextmanager
    def _reader(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        try:
            yield db
        finally:
            db.close()

    def count(self) -> int:
        with self._reader() as db:
            return int(db.execute("SELECT count(*) FROM hadith").fetchone()[0])

    def hadiths(self, book: str) -> list[tuple[int, str]]:
        with self._reader() as db:
            rows = db.execute("SELECT n, body FROM hadith WHERE book = ? ORDER BY n, id", (book,))
            return [(int(n), str(body)) for n, body in rows]

    def last_numbers(self) -> dict[str, int]:
        with self._reader() as db:
            return {str(b): int(n) for b, n in db.execute("SELECT book, max(n) FROM hadith GROUP BY book")}

    def matches(self, query: str, chapter: int) -> list[tuple[str, int, int]]:
        """``(book, chapter index, hadiths matching all the words)``, the fullest chapters first."""
        words = terms(query)
        if not words:
            return []
        match = " ".join(f'"{w}"*' for w in words)
        sql = (
            "SELECT h.book, (h.n - 1) / ? AS ch, count(*) AS c FROM hadith_fts"
            " JOIN hadith h ON h.id = hadith_fts.rowid WHERE hadith_fts MATCH ?"
            " GROUP BY h.book, ch ORDER BY c DESC, h.book, ch"
        )
        with self._reader() as db:
            return [(str(b), int(ch), int(c)) for b, ch, c in db.execute(sql, (chapter, match))]
