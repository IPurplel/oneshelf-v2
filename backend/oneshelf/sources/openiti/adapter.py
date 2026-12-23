"""OpenITI adapter. Corpus: github.com/OpenITI/RELEASE (CC BY-NC-SA 4.0), read only through raw.githubusercontent.com.

search/latest/work/catalog are answered from the local FTS5 index of the release metadata TSV (no request). Only
``fetch_book`` touches the network (one text file per book, converted to an EPUB on the server).
The unit and its ``book_file`` URL come from the index's ``local_path`` column; see docs/source-ledger/openiti.md.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    HttpClientLike,
    Listing,
    PageDescriptor,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack
from oneshelf.sources.openiti.catalog_index import CatalogIndex, WorkRow
from oneshelf.sources.openiti.epub import markdown_to_epub

HOST = "raw.githubusercontent.com"
_REF = defaults.OPENITI_RELEASE_REF
RAW = f"https://{HOST}/OpenITI/RELEASE/{_REF}"
DATA_PREFIX = f"/OpenITI/RELEASE/{_REF}/data/"
METADATA_URL = f"{RAW}/{defaults.OPENITI_METADATA_FILE}"
BLOB = f"https://github.com/OpenITI/RELEASE/blob/{_REF}"
_KEY = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{2,250}$")
_RECHECK_S = 600.0
_EXT = re.compile(r"\.(?:mARkdown|completed|inProgress)$")


def _check_key(key: str) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise SourceError("not_found", "not an OpenITI version URI")
    return key


def _listing(r: WorkRow) -> Listing:
    latin = r.author_lat.split("::")[0].strip()
    bits = [x for x in (r.title_lat.split("::")[0].strip(), latin, f"d. {r.died} AH" if r.died else "") if x]
    return Listing(
        source_key=r.key,
        title=r.title,
        alt_titles=r.alt_titles,
        description=" · ".join(bits) or None,
        creator=r.creator,
        content_type="book",
        original_language="ar",
        languages=("ar",),
        cover_url=None,
        source_url=f"{BLOB}/{quote(r.local_path, safe='/')}",
        content_rating=None,
    )


class OpenItiAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
        metadata_url: str = METADATA_URL,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.OPENITI_HOSTS, defaults.OPENITI_CLASSES
        )
        self.info = SourceInfo(
            id="openiti",
            name="OpenITI",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url="https://openiti.org/",
            attribution="Open Islamicate Texts Initiative (OpenITI / KITAB), CC BY-NC-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["openiti"],
            rating_scheme=None,
            book_format="epub",
        )
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._http = http
        self._stack: HttpStack | None = None
        self._url = metadata_url
        self._clock = clock
        self._mono = monotonic
        self._down: tuple[str, float] | None = None
        self._index: CatalogIndex | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        if http is not None:
            self._make_index()

    # ---- plumbing --------------------------------------------------------------------------
    def _make_index(self) -> None:
        path = None if self._data_dir is None else self._data_dir / "openiti_catalog.sqlite"
        if self._http is not None:
            self._index = CatalogIndex(
                path, self._http, self._url, clock=self._clock, work_dir=self._work_dir
            )

    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        self._make_index()

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("OpenITI has no settings")

    def close(self) -> None:
        if self._index is not None:
            self._index.close()
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _idx(self) -> CatalogIndex:
        if self._index is None:
            raise SourceError("unavailable", "OpenITI has no HTTP client bound")
        return self._index

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "OpenITI has no HTTP client bound")
        if self._down is not None and self._mono() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"OpenITI unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._mono())
            raise
        self._down = None
        return result

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index is not None and self._index.building

    def start_build(self) -> bool:
        return self._idx().start()

    def rebuild(self) -> bool:
        return self._idx().start(force=True)

    def wait_built(self, timeout: float) -> bool:
        return self._idx().wait(timeout)

    def index_count(self) -> int:
        return self._idx().count()

    # ---- search / work / catalogue ---------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        idx = self._idx()
        idx.ensure()
        if languages and "ar" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        q = query.strip()
        key = self.resolve_url(q)
        if key is not None:
            row = idx.get(key) if page == 1 else None
            return SearchResult((_listing(row),) if row else (), None)
        rows, more = idx.search(q, max(1, page))
        return SearchResult(tuple(_listing(r) for r in rows), max(1, page) + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or port is not None or host not in (HOST, "github.com"):
            return None
        path = unquote(parts.path)
        if host == HOST and not path.startswith(DATA_PREFIX):
            return None
        if host == "github.com" and not path.startswith(f"/OpenITI/RELEASE/blob/{_REF}/data/"):
            return None
        key = _EXT.sub("", path.rsplit("/", 1)[-1])
        return key if _KEY.match(key) else None

    def _row(self, source_key: str) -> WorkRow:
        key = _check_key(source_key)
        idx = self._idx()
        idx.ensure()
        row = idx.get(key)
        if row is None:
            raise SourceError("not_found", "no such OpenITI text")
        return row

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """A browse list from the local index, no request. OpenITI records no date of addition, so "latest" is
        the latest authors first: by death year (AH), newest first, then by version URI; one version per book,
        the one search shows. Like search, it raises ``catalog_building`` until the index exists."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        rows, more = idx.latest(page)
        more = more and page < defaults.LATEST_MAX_PAGE
        return SearchResult(tuple(_listing(r) for r in rows), page + 1 if more else None)

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._row(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="rtl")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        row = self._row(source_key)
        unit = UnitMeta(source_key=row.key, title=row.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        row = self._row(unit_key)
        return FileRef(url=f"{RAW}/{quote(row.local_path, safe='/')}", format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "OpenITI texts are read as EPUB")
        parts = urlsplit(ref.url)
        try:
            port = parts.port
        except ValueError:
            port = -1
        if (
            parts.scheme != "https"
            or (parts.hostname or "").lower() != HOST
            or port is not None
            or parts.query
            or not parts.path.startswith(DATA_PREFIX)
            or ".." in unquote(parts.path)
        ):
            raise SourceError("forbidden_host", "file is not an OpenITI text on raw.githubusercontent.com")
        key = _EXT.sub("", unquote(parts.path).rsplit("/", 1)[-1])
        title, author = key, None
        idx = self._index
        if idx is not None and idx.ready:
            row = idx.get(key)
            if row is not None:
                title, author = row.title, row.creator
        cap = min(max_bytes, defaults.OPENITI_TEXT_MAX_BYTES)
        part = dest.with_name(dest.name + ".part")
        validator = part.with_name(part.name + ".validator")
        keep_part = False
        try:
            self._call(
                lambda c: c.download(
                    ref.url, part, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                )
            )
            return markdown_to_epub(part, dest, title=title, author=author, identifier=key)
        except SourceError as e:
            dest.unlink(missing_ok=True)
            keep_part = e.code == "preempted"  # the download engine resumes it (Range on the .part file)
            raise
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        finally:
            if not keep_part:
                part.unlink(missing_ok=True)
                validator.unlink(missing_ok=True)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "OpenITI has no covers")

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "OpenITI is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "OpenITI is read as an EPUB, not as page images")
