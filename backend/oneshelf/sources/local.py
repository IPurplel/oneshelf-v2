"""The ``local`` source: imported files, "ملفاتي · My files" (STUB: P3-4; plan 6 P3-4).

No network, no host classes. ``LocalTitles`` is the in-memory title index of local works (loaded at startup via
``reload(conn)``, updated by the importer); ``LocalAdapter`` answers search and catalogue questions from it and
raises ``capability`` for anything that would need pages or a book file (local units are read only through
``LocalIndex``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from oneshelf.files.local_index import LocalIndex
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
    """STUB: P3-4 fills it (normalised titles of local works, memory only)."""

    def reload(self, conn: Any) -> None:
        return None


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
        return SearchResult((), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "local files have no latest list")

    def get_work(self, source_key: str) -> WorkMeta:
        raise SourceError("not_found", source_key)

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        raise SourceError("not_found", source_key)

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
