"""Aozora's catalogue CSV (``list_person_all_extended``, CC BY 4.0) -> local SQLite index, built in the background.

The CSV has one row per (work, person). A work is indexed only when the work and every person on it (translator
included) are flagged copyright-expired and its XHTML text is on www.aozora.gr.jp. One builder thread swaps the
finished file in atomically. An existing index keeps answering while a stale one is rebuilt. ``path=None`` keeps the
index in a temporary directory.
"""

from __future__ import annotations

import csv
import io
import logging
import os
import re
import sqlite3
import tempfile
import threading
import time
import unicodedata
import zipfile
import zlib
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import astuple, dataclass
from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import build_io
from oneshelf.sources.base import HttpClientLike, Priority, SourceError, Ticket

log = logging.getLogger("oneshelf.aozora")

LIST_URL = "https://www.aozora.gr.jp/index_pages/list_person_all_extended_utf8.zip"
BUILDING_RETRY_AFTER_S = 30
TEXT_URL = re.compile(r"^https://www\.aozora\.gr\.jp/cards/[0-9]{6}/files/[0-9]{1,6}(?:_[0-9]{1,6})?\.html$")
_CARD_URL = re.compile(r"^https://www\.aozora\.gr\.jp/cards/[0-9]{6}/card[0-9]{1,6}\.html$")
_WORK_ID = re.compile(r"^[0-9]{6}$")
_PUNCT = re.compile(r"[^\w\s]|_")
_HIRAGANA = {c: c - 0x60 for c in range(0x30A1, 0x30F7)}  # katakana -> hiragana
# old forms people type for names that the catalogue writes with the new form (芥川龍之介 is listed as 竜之介)
_OLD_KANJI = str.maketrans("龍澤齋齊國櫻邊邉廣濱", "竜沢斎斉国桜辺辺広浜")
_FREE = "なし"  # the copyright flags: なし = no copyright remains
_AUTHOR, _TRANSLATOR = "著者", "翻訳者"
_COLUMNS = frozenset(
    {
        "作品ID", "作品名", "作品名読み", "副題", "文字遣い種別", "作品著作権フラグ", "図書カードURL", "姓", "名",
        "姓読み", "名読み", "姓ローマ字", "名ローマ字", "役割フラグ", "人物著作権フラグ", "XHTML/HTMLファイルURL", "公開日",
    }
)  # fmt: skip
_SCHEMA = """
CREATE TABLE works (id TEXT PRIMARY KEY, title TEXT NOT NULL, subtitle TEXT NOT NULL, authors TEXT NOT NULL,
                    translators TEXT NOT NULL, spelling TEXT NOT NULL, card_url TEXT NOT NULL,
                    text_url TEXT NOT NULL, title_key TEXT NOT NULL, search_key TEXT NOT NULL,
                    sort_key TEXT NOT NULL, released TEXT NOT NULL);
CREATE INDEX works_text_url ON works(text_url);
CREATE INDEX works_released ON works(released DESC, id DESC);
"""
_FIELDS = "id, title, subtitle, authors, translators, spelling, card_url, text_url"


@dataclass(frozen=True)
class WorkRow:
    id: str
    title: str
    subtitle: str
    authors: str  # "姓 名", several joined with ", "
    translators: str
    spelling: str  # 文字遣い種別, e.g. 新字新仮名
    card_url: str
    text_url: str


def fold(text: str) -> str:
    """Search key: width and case folded, kana and old name kanji unified, punctuation removed."""
    s = unicodedata.normalize("NFKC", text).casefold().translate(_HIRAGANA).translate(_OLD_KANJI)
    return " ".join(_PUNCT.sub(" ", s).split())


def _joined(*parts: str) -> str:
    return "".join(fold(p) for p in parts).replace(" ", "")


def _work(rows: list[dict[str, str]]) -> tuple[str, ...] | None:
    """One database row from a work's CSV rows, or None when the work must not be offered."""
    first = rows[0]
    if any(r["作品著作権フラグ"] != _FREE or r["人物著作権フラグ"] != _FREE for r in rows):
        return None
    work_id, title = first["作品ID"], first["作品名"].strip()
    card, text = first["図書カードURL"], first["XHTML/HTMLファイルURL"]
    if not (_WORK_ID.match(work_id) and title and _CARD_URL.match(card) and TEXT_URL.match(text)):
        return None

    def names(role: str) -> str:
        return ", ".join(f"{r['姓']} {r['名']}".strip() for r in rows if r["役割フラグ"] == role)

    translators = names(_TRANSLATOR)
    authors = names(_AUTHOR) or ", ".join(f"{r['姓']} {r['名']}".strip() for r in rows)
    reading = first["作品名読み"]
    people = [
        key
        for r in rows
        for key in (
            _joined(r["姓"], r["名"]),
            _joined(r["姓読み"], r["名読み"]),
            _joined(r["姓ローマ字"], r["名ローマ字"]),
        )
    ]
    title_key = f"{_joined(title)} {_joined(reading)} {_joined(first['副題'])}"
    row = WorkRow(
        work_id, title, first["副題"].strip(), authors, translators, first["文字遣い種別"], card, text
    )
    search_key = " ".join((title_key, *people))
    return (*astuple(row), title_key, search_key, _joined(reading) or _joined(title), first["公開日"].strip())


def parse_catalog(data: bytes) -> list[tuple[str, ...]]:
    """Database rows from the zipped CSV. Raises ``parse_error`` on anything else."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            member = next((i for i in z.infolist() if i.filename.endswith(".csv")), None)
            if member is None or member.file_size > defaults.AOZORA_CSV_MAX_BYTES:
                raise SourceError("parse_error", "no usable CSV in the Aozora catalogue")
            text = z.read(member).decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        if not set(reader.fieldnames or ()) >= _COLUMNS:
            raise SourceError("parse_error", "the Aozora catalogue lacks expected columns")
        works: dict[str, list[dict[str, str]]] = {}
        for r in reader:
            if any(r[c] is None for c in _COLUMNS):
                raise SourceError("parse_error", "a short row in the Aozora catalogue")
            works.setdefault(r["作品ID"], []).append(r)
    except (zipfile.BadZipFile, zlib.error, UnicodeDecodeError, csv.Error, RuntimeError) as e:
        raise SourceError("parse_error", "the Aozora catalogue could not be read") from e
    out = [row for rows in works.values() if (row := _work(rows)) is not None]
    if not out:
        raise SourceError("parse_error", "no free works in the Aozora catalogue")
    return out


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
            self._tmp = tempfile.TemporaryDirectory(prefix="aozora-")
            path = Path(self._tmp.name) / "aozora_catalog.sqlite"
        self.path = path
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed_at: float | None = None

    def close(self) -> None:
        """Stop a running build before it writes."""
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
            self._failed_at is not None and self._clock() - self._failed_at < defaults.AOZORA_CATALOG_RETRY_S
        )

    def ensure(self) -> None:
        """(Re)start a build when the index is missing or stale, then raise ``catalog_building`` /
        ``unavailable`` when there is nothing to answer from yet."""
        ready = self.ready
        if not ready or self._clock() - self.path.stat().st_mtime > defaults.AOZORA_CATALOG_MAX_AGE_S:
            self.start()
        if ready:
            return
        if not self.building and self._recent_failure():
            raise SourceError(
                "unavailable",
                "the Aozora catalogue could not be read",
                retry_after=defaults.AOZORA_CATALOG_RETRY_S,
            )
        raise SourceError(
            "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
        )

    def start(self) -> bool:
        with self._lock:
            if self.building or self._recent_failure() or self._stop.is_set():
                return False
            self._thread = threading.Thread(target=self._build_safely, name="aozora-index", daemon=True)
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
            log.warning("aozora catalogue build failed: %s", e)

    def _build(self) -> None:
        res = self._http.get_bytes(
            LIST_URL, priority=Ticket(Priority.BACKGROUND), max_bytes=defaults.AOZORA_CATALOG_MAX_BYTES
        )
        rows = parse_catalog(res.data)
        if self._stop.is_set():
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        work = self.path.parent if self._work_dir is None else self._work_dir
        work.mkdir(parents=True, exist_ok=True)
        tmp = work / f"{self.path.name}.tmp.{os.getpid()}.{threading.get_ident()}"
        tmp.unlink(missing_ok=True)
        try:
            with closing(build_io.scratch_db(tmp)) as db:
                db.executescript(_SCHEMA)
                db.executemany(
                    f"INSERT OR IGNORE INTO works({_FIELDS}, title_key, search_key, sort_key, released)"  # noqa: S608
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    rows,
                )
                db.commit()
            build_io.install(tmp, self.path)  # atomic swap
        finally:
            tmp.unlink(missing_ok=True)

    # ---- reading ---------------------------------------------------------------------------
    def _select(self, sql: str, args: Iterable[object]) -> list[tuple[str, ...]]:
        with closing(sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            return db.execute(sql, tuple(args)).fetchall()

    def count(self) -> int:
        return int(self._select("SELECT count(*) FROM works", ())[0][0])

    def work(self, work_id: str) -> WorkRow | None:
        rows = self._select(f"SELECT {_FIELDS} FROM works WHERE id = ?", (work_id,))  # noqa: S608
        return WorkRow(*rows[0]) if rows else None

    def work_by_text(self, url: str) -> WorkRow | None:
        rows = self._select(f"SELECT {_FIELDS} FROM works WHERE text_url = ? ORDER BY id", (url,))  # noqa: S608
        return WorkRow(*rows[0]) if rows else None

    def latest(self, page: int, size: int) -> tuple[list[WorkRow], bool]:
        """Works by release date (公開日, ``YYYY-MM-DD``), newest first. An index built before the date was kept
        is rebuilt and ``catalog_building`` raised; it keeps answering everything else meanwhile."""
        sql = f"SELECT {_FIELDS} FROM works ORDER BY released DESC, id DESC LIMIT ? OFFSET ?"  # noqa: S608
        try:
            found = self._select(sql, (size + 1, (page - 1) * size))
        except sqlite3.OperationalError:
            if not self.start() and not self.building:
                raise SourceError(
                    "unavailable",
                    "the Aozora catalogue could not be read",
                    retry_after=defaults.AOZORA_CATALOG_RETRY_S,
                ) from None
            raise SourceError(
                "catalog_building", "building the catalogue index", retry_after=BUILDING_RETRY_AFTER_S
            ) from None
        rows = [WorkRow(*r) for r in found]
        return rows[:size], len(rows) > size

    def search(self, query: str, page: int, size: int) -> tuple[list[WorkRow], bool]:
        """Every word must occur in the title, its reading or a person's name; title matches come first."""
        words = fold(query).split()
        if not words:
            return [], False
        likes = [f"%{w}%" for w in words]  # fold() left no % or _ in a word
        where = " AND ".join("search_key LIKE ?" for _ in words)
        in_title = " AND ".join("title_key LIKE ?" for _ in words)
        sql = (
            f"SELECT {_FIELDS} FROM works WHERE {where}"  # noqa: S608  (only placeholders are joined)
            f" ORDER BY ({in_title}) DESC, sort_key, id LIMIT ? OFFSET ?"
        )
        rows = [WorkRow(*r) for r in self._select(sql, (*likes, *likes, size + 1, (page - 1) * size))]
        return rows[:size], len(rows) > size
