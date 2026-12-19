"""ReaderFetcher (stub; P3 implements - docs/plan/phase-1.md 4.5). The only reader path to adapters."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from oneshelf.core.caches import Caches
from oneshelf.core.diskcache import CachedFile
from oneshelf.reader.pdf_types import PdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceRegistry


@dataclass(frozen=True)
class UnitRef:
    unit_id: str
    source_id: str
    unit_key: str
    quality: str


class ReaderFetcher:
    def __init__(
        self,
        registry: SourceRegistry,
        caches: Caches,
        *,
        workers: int = defaults.READER_FETCH_WORKERS,
        clock: Callable[[], float] = time.monotonic,
        pdf_renderer: PdfRenderer | None = None,
    ) -> None:
        self.registry = registry
        self.caches = caches
        self.pdf_renderer = pdf_renderer

    def descriptor(self, unit: UnitRef, priority: Priority) -> PageDescriptor:
        raise NotImplementedError("owned by P3")

    def page(
        self, unit: UnitRef, desc: PageDescriptor, index: int, priority: Priority, *, timeout_s: float
    ) -> CachedFile:
        raise NotImplementedError("owned by P3")

    def book(self, unit: UnitRef, priority: Priority, *, timeout_s: float) -> CachedFile:
        raise NotImplementedError("owned by P3")

    def book_state(self, unit: UnitRef) -> Any:
        raise NotImplementedError("owned by P3")

    def schedule(self, unit: UnitRef, jobs: Sequence[Any]) -> None:
        raise NotImplementedError("owned by P3")

    def forget(self, unit_id: str) -> int:
        raise NotImplementedError("owned by P3")

    def stats(self) -> Any:
        raise NotImplementedError("owned by P3")

    def close(self) -> None:
        return None
