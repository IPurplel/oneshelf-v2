"""A FakeAdapter whose chapter lists a test can change (P4-0; phase-4 exit tests).

``grow`` adds chapters, ``collapse`` makes the site list only a few (a broken catalogue, INV-1), ``restore`` brings
the full list back, ``rekey`` gives every chapter a new key (a site migration). A scripted list is served complete,
or newest-first in pages of 50 through ``progress`` like 3asq, so "first page only" checks can be tested.
Every call is still recorded in ``calls`` with its ticket priority.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from oneshelf.sources import fake as fake_source
from oneshelf.sources.base import CatalogResult, SourceError, Ticket, UnitMeta
from oneshelf.sources.fake import FakeAdapter

PAGE = 50


class GrowingFakeAdapter(FakeAdapter):
    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self._full: dict[str, list[UnitMeta]] = {}  # the source's real list per work (grown, rekeyed)
        self._shown: dict[str, int | None] = {}  # None = full list; n = only the first n are listed

    def _list(self, key: str) -> list[UnitMeta]:
        if key not in self._full:
            self._full[key] = list(fake_source._units_for(key))
            self._shown[key] = None
        return self._full[key]

    def grow(self, key: str, n: int = 1) -> list[str]:
        units = self._list(key)
        added: list[str] = []
        for _ in range(n):
            number = str(
                max((int(u.number) for u in units if u.number and u.number.isdigit()), default=0) + 1
            )
            new_key = f"{key}-g{sum(1 for u in units if '-g' in u.source_key) + 1}"
            units.append(
                UnitMeta(
                    source_key=new_key,
                    title=f"Chapter {number}",
                    number=number,
                    availability="available",
                    published_at="2026-02-01T00:00:00.000Z",
                )
            )
            added.append(new_key)
        return added

    def collapse(self, key: str, keep: int) -> None:
        self._list(key)
        self._shown[key] = keep

    def restore(self, key: str) -> None:
        self._list(key)
        self._shown[key] = None

    def rekey(self, key: str) -> None:
        self._full[key] = [replace(u, source_key=f"{u.source_key}-r") for u in self._list(key)]

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        if source_key not in self._full:
            return super().list_units(source_key, language, ticket=ticket, progress=progress)
        self._enter("list_units", source_key, None, ticket)
        if source_key not in fake_source._BY_KEY:
            raise SourceError("not_found", source_key)
        shown = self._shown[source_key]
        units = self._full[source_key][: shown if shown is not None else None]
        if progress is None:
            return CatalogResult(tuple(units), complete=True)
        newest_first = list(reversed(units))
        seen: list[UnitMeta] = []
        for start in range(0, len(newest_first), PAGE):
            batch = newest_first[start : start + PAGE]
            seen.extend(batch)
            if not progress(tuple(batch)):
                return CatalogResult(tuple(reversed(seen)), complete=False, stopped_early=True)
        return CatalogResult(tuple(reversed(seen)), complete=True)
