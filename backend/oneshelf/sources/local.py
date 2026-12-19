"""The ``local`` source: imported files, "ملفاتي · My files" (plan 6 P3-4).

No network, no host classes. ``LocalTitles`` is the in-memory title index of local works (loaded at startup via
``reload(conn)``, updated by the importer); ``LocalAdapter`` answers search and catalogue questions from it and
raises ``capability`` for anything that would need pages or a book file (local units are read only through
``LocalIndex``).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from oneshelf.core.text import normalize_key
from oneshelf.files.local_index import LocalIndex
from oneshelf.library import catalog_local
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    PageDescriptor,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)

LOCAL_SOURCE_ID = "local"


class LocalTitles:
    """Local works held in memory (normalised titles, work and unit metadata). Loaded at startup (``reload``) and
    refreshed per work by the importer (``reload_work``); search, ``get_work`` and ``list_units`` never touch the
    database or the network. Readers see immutable snapshots: maps are replaced, never mutated in place."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._works: dict[str, tuple[str, WorkMeta]] = {}  # source_key -> (search key, meta)
        self._units: dict[str, tuple[UnitMeta, ...]] = {}

    @staticmethod
    def _entry(row: catalog_local.LocalWorkRow) -> tuple[str, WorkMeta, tuple[UnitMeta, ...]]:
        meta = WorkMeta(
            source_key=row.source_key,
            title=row.title,
            description=row.description,
            creator=row.creator,
            content_type=row.content_type,
            original_language=None if row.language == "und" else row.language,
            languages=(row.language,),
            cover_url=row.cover_url,
            content_rating=None,
            reading_direction=row.reading_direction,  # type: ignore[arg-type]
        )
        units = tuple(
            UnitMeta(
                source_key=u.source_key,
                title=u.title,
                number=u.number,
                volume=u.volume,
                unit_type=u.unit_type,  # type: ignore[arg-type]
                availability="available",
                page_count=u.page_count,
            )
            for u in row.units
        )
        return normalize_key(f"{row.title} {row.creator or ''}"), meta, units

    def reload(self, conn: Any) -> None:
        works: dict[str, tuple[str, WorkMeta]] = {}
        units: dict[str, tuple[UnitMeta, ...]] = {}
        for row in catalog_local.list_local_works(conn):
            key, meta, us = self._entry(row)
            works[row.source_key] = (key, meta)
            units[row.source_key] = us
        with self._lock:
            self._works, self._units = works, units

    def reload_work(self, conn: Any, source_key: str) -> None:
        row = catalog_local.get_local_work(conn, source_key)
        with self._lock:
            works, units = dict(self._works), dict(self._units)
            if row is None:
                works.pop(source_key, None)
                units.pop(source_key, None)
            else:
                key, meta, us = self._entry(row)
                works[source_key], units[source_key] = (key, meta), us
            self._works, self._units = works, units

    def search(self, query: str, languages: Sequence[str]) -> tuple[WorkMeta, ...]:
        q = normalize_key(query)
        if not q:
            return ()
        wanted = {lang.lower() for lang in languages}
        out = [
            meta
            for key, meta in self._works.values()
            if all(part in key for part in q.split())
            and (not wanted or meta.languages[0] in wanted or meta.languages[0] == "und")
        ]
        out.sort(key=lambda m: normalize_key(m.title))
        return tuple(out)

    def get_work(self, source_key: str) -> WorkMeta | None:
        hit = self._works.get(source_key)
        return None if hit is None else hit[1]

    def units(self, source_key: str) -> tuple[UnitMeta, ...] | None:
        return self._units.get(source_key)


class LocalAdapter:
    host_classes: tuple[HostClass, ...] = ()

    def __init__(self, local_index: LocalIndex, titles: LocalTitles) -> None:
        self._index = local_index
        self._titles = titles
        self.info = SourceInfo(
            id=LOCAL_SOURCE_ID,
            name="ملفاتي · My files",
            kinds=("manga", "comic", "book"),
            languages=None,
            capabilities=frozenset({"search", "work", "catalog"}),
            homepage_url="",
            attribution="Imported files",
            default_settings={},
            rating_scheme=None,
        )

    def configure(self, settings: Mapping[str, Any]) -> None:
        return None

    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        return SearchResult(self._titles.search(query, languages), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "local files have no latest list")

    def get_work(self, source_key: str) -> WorkMeta:
        meta = self._titles.get_work(source_key)
        if meta is None:
            raise SourceError("not_found", source_key)
        return meta

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        units = self._titles.units(source_key)
        if units is None:
            raise SourceError("not_found", source_key)
        return CatalogResult(units, complete=True)

    def resolve_url(self, url: str) -> str | None:
        return None

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "local units are read through the local index")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "local units are read through the local index")

    def book_file(self, unit_key: str) -> FileRef:
        raise SourceError("capability", "local units are read through the local index")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "local units are read through the local index")

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "local covers come from the covers cache")

    def close(self) -> None:
        return None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        return ("ok", None)
