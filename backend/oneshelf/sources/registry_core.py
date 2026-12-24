"""The one SourceRegistry implementation (CONTRACT FILE). P2a/P2b do not write another."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from oneshelf.db.connection import transaction
from oneshelf.settings import defaults
from oneshelf.sources import sources_repo
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    PageDescriptor,
    SearchResult,
    SourceAdapter,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.governor import check_caps
from oneshelf.sources.http import HttpStack

_POLICY_OFF = "_off_by_content_rule"


def _public(settings: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in settings.items() if not k.startswith("_")}


class SimpleRegistry:
    def __init__(self, adapters: Sequence[SourceAdapter]) -> None:
        self._adapters: dict[str, SourceAdapter] = {}
        for a in adapters:
            if a.info.id in self._adapters:
                raise ValueError(f"duplicate source id {a.info.id!r}")
            check_caps(a.info.id, a.host_classes)  # a declared budget above the cap is a startup error
            self._adapters[a.info.id] = a
        self._enabled: dict[str, bool] = dict.fromkeys(self._adapters, True)
        self._settings: dict[str, dict[str, Any]] = {
            i: dict(a.info.default_settings) for i, a in self._adapters.items()
        }
        self._marks: dict[str, dict[str, Any]] = {i: {} for i in self._adapters}  # stored, never settings

    def ids(self) -> list[str]:
        return list(self._adapters)

    def info(self, source_id: str) -> SourceInfo:
        return self._adapters[source_id].info

    def is_enabled(self, source_id: str) -> bool:
        return self._enabled[source_id]

    def settings(self, source_id: str) -> Mapping[str, Any]:
        return dict(self._settings[source_id])

    def get(self, source_id: str) -> SourceAdapter:
        adapter = self._adapters[source_id]  # KeyError if unknown
        if not self._enabled[source_id]:
            raise SourceError("disabled", f"source {source_id} is disabled")
        return adapter

    def sync_from_db(self, conn: sqlite3.Connection) -> None:
        with transaction(conn):
            for sid, adapter in self._adapters.items():
                sources_repo.ensure_source(conn, sid, adapter.info.default_settings)
        stored = {r.id: r for r in sources_repo.list_sources(conn)}
        for sid, adapter in self._adapters.items():
            row = stored[sid]
            enabled = row.enabled
            marks = {k: v for k, v in row.settings.items() if k.startswith("_")}
            if sid in defaults.SOURCES_OFF_BY_POLICY and not marks.get(_POLICY_OFF):
                # switched off once by the owner's content rule; switching it back on is the owner's to do
                marks[_POLICY_OFF] = True
                enabled = False
                with transaction(conn):
                    sources_repo.update_source(conn, sid, enabled=False, settings={**row.settings, **marks})
            merged = {**adapter.info.default_settings, **_public(row.settings)}
            try:
                adapter.configure(merged)
            except ValueError:  # a stored setting the adapter no longer accepts: fall back to defaults
                merged = dict(adapter.info.default_settings)
                adapter.configure(merged)
            self._settings[sid] = merged
            self._marks[sid] = marks
            self._enabled[sid] = enabled

    def apply(
        self,
        conn: sqlite3.Connection,
        source_id: str,
        *,
        enabled: bool | None,
        settings: Mapping[str, Any] | None,
    ) -> None:
        adapter = self._adapters[source_id]
        merged = None if settings is None else {**self._settings[source_id], **settings}
        previous = self._settings[source_id]
        if merged is not None:
            adapter.configure(merged)  # ValueError on invalid settings, nothing persisted
        try:
            with transaction(conn):
                stored = None if merged is None else {**merged, **self._marks[source_id]}
                sources_repo.update_source(conn, source_id, enabled=enabled, settings=stored)
        except BaseException:
            if merged is not None:
                adapter.configure(previous)
            raise
        if merged is not None:
            self._settings[source_id] = merged
        if enabled is not None:
            self._enabled[source_id] = enabled

    def close(self) -> None:
        for adapter in self._adapters.values():
            adapter.close()


class StubAdapter:
    """Placeholder until the owning package ships a source: reports unavailable and refuses every call.

    A phase-2 stub subclass sets ``info`` and ``host_classes`` and may implement ``bind_stack`` (the registry
    builds the governed ``SourceHttp`` from ``host_classes`` and binds it; the stub keeps it only to close it).
    """

    info: SourceInfo
    host_classes: tuple[HostClass, ...] = ()
    _stack: HttpStack | None = None

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack

    def _off(self) -> SourceError:
        return SourceError("disabled", "not implemented")

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("this source has no settings")

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        raise self._off()

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise self._off()

    def get_work(self, source_key: str) -> WorkMeta:
        raise self._off()

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        raise self._off()

    def resolve_url(self, url: str) -> str | None:
        return None

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise self._off()

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise self._off()

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise self._off()

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise self._off()

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise self._off()

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        return ("unavailable", "not implemented")
