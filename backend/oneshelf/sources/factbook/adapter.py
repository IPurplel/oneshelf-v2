"""The World Factbook (archive). Source: github.com/factbook/factbook.json (CC0-1.0), one JSON per country.

The CIA closed the Factbook in February 2026, so this is a frozen archive: there is no "latest" list. The only
request is the tarball of the pinned commit (``catalog_index``); search, work, units and the EPUB are answered
from the local index. See docs/source-ledger/factbook.md.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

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
from oneshelf.sources.factbook.catalog_index import CatalogIndex, Row
from oneshelf.sources.factbook.epub import write_epub
from oneshelf.sources.factbook.text import fold
from oneshelf.sources.http import HttpStack

_REPO = "https://github.com/factbook/factbook.json"
_CODE = re.compile(r"[a-z]{2}")
_PROFILE = r"[a-z][a-z-]{2,60}/([a-z]{2})\.json"
_SHOWN = re.compile(
    r"https://(?:github\.com/factbook/factbook\.json/(?:blob|raw)"
    r"|raw\.githubusercontent\.com/factbook/factbook\.json)/(?:master|[0-9a-f]{40})/" + _PROFILE
)
_ARCHIVE_NOTE = (
    "Frozen archive: the CIA closed The World Factbook in February 2026, so these figures are not updated."
)


def _file_url(row: Row, kind: str) -> str:
    return f"{_REPO}/{kind}/{defaults.FACTBOOK_REF}/{row.region}/{row.code}.json"


def _listing(row: Row) -> Listing:
    return Listing(
        source_key=row.code,
        title=row.title,
        alt_titles=(row.long_title,) if row.long_title else (),
        description=f"{_ARCHIVE_NOTE} Country code (GEC): {row.code.upper()}.",
        creator="Central Intelligence Agency",
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=None,
        source_url=_file_url(row, "blob"),
        content_rating=None,
    )


class FactbookAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.FACTBOOK_HOSTS, defaults.FACTBOOK_CLASSES
        )
        self.info = SourceInfo(
            id="factbook",
            name="The World Factbook (archive) · كتاب حقائق العالم (أرشيف)",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=_REPO,
            attribution="CIA World Factbook (public domain), from factbook/factbook.json (CC0-1.0)",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["factbook"],
            rating_scheme=None,
            book_format="epub",
        )
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._clock = clock
        self._http = http
        self._stack: HttpStack | None = None
        self._index: CatalogIndex | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        path = None if self._data_dir is None else self._data_dir / "factbook_catalog.sqlite"
        self._index = CatalogIndex(path, http, clock=self._clock, work_dir=self._work_dir)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("The World Factbook has no settings")

    def close(self) -> None:
        if self._index is not None:
            self._index.close()
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        return ("ok", None)

    def _idx(self) -> CatalogIndex:
        if self._index is None:
            raise SourceError("unavailable", "The World Factbook has no HTTP client bound")
        return self._index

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

    # ---- search / work ---------------------------------------------------------------------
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
        if languages and "en" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        code = self.resolve_url(query)
        words = fold(query).split()
        if page < 1 or not (code or words):
            return SearchResult((), None)
        asked = code or query.strip().lower()
        hits: list[tuple[int, Row]] = []
        for row in idx.rows():  # 261 rows, by title
            if row.code == asked:
                hits.append((0, row))
            elif code is None and all(w in row.search for w in words):
                hits.append((1 if row.search.startswith(words[0]) else 2, row))
        hits.sort(key=lambda hit: hit[0])
        size = defaults.FACTBOOK_SEARCH_PAGE_SIZE
        end = page * size
        more = page + 1 if end < len(hits) else None
        return SearchResult(tuple(_listing(r) for _, r in hits[end - size : end]), more)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "the Factbook is a frozen archive: it has no latest list")

    def resolve_url(self, url: str) -> str | None:
        found = _SHOWN.fullmatch(url.strip())
        return found.group(1) if found else None

    def _row(self, source_key: str) -> Row:
        if not isinstance(source_key, str) or not _CODE.fullmatch(source_key):
            raise SourceError("not_found", "not a Factbook country code")
        idx = self._idx()
        idx.ensure()
        row = idx.get(source_key)
        if row is None:
            raise SourceError("not_found", "no such country profile")
        return row

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._row(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        row = self._row(source_key)
        units: tuple[UnitMeta, ...] = ()
        if language.lower().split("-")[0] == "en":
            units = (
                UnitMeta(
                    source_key=row.code, title=row.title, unit_type="one_shot", availability="available"
                ),
            )
        if progress is not None and units:
            progress(units)
        return CatalogResult(units, complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(url=_file_url(self._row(unit_key), "raw"), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        """Built from the index: ``ref.url`` only names the profile and is never requested."""
        if ref.format != "epub":
            raise SourceError("capability", "Factbook profiles are read as EPUB")
        found = _SHOWN.fullmatch(ref.url)
        row = None if found is None else self._row(found.group(1))
        if row is None or ref.url != _file_url(row, "raw"):
            raise SourceError("forbidden_host", "not a Factbook profile at the pinned commit")
        about = [
            *([row.long_title] if row.long_title else []),
            _ARCHIVE_NOTE,
            "Source: The World Factbook, Central Intelligence Agency (public domain), as published in "
            "factbook/factbook.json (CC0-1.0).",
            _file_url(row, "blob"),
        ]
        try:
            write_epub(dest, self._idx().document(row.code), title=row.title, code=row.code, about=about)
            size = dest.stat().st_size
            if size > max_bytes:
                raise SourceError("too_large", "the profile exceeds the size cap")
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)
            raise
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "the Factbook has no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Factbook profiles are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Factbook profiles are read as EPUB, not as page images")
