"""Pure prefetch planning, no I/O (ARCHITECTURE 8.2). The fetcher executes the jobs under the governor; a
planner never gives prefetch VIEW/NEAR priority except ``on_view`` raising the pages next to the one on screen."""

from __future__ import annotations

from collections.abc import Set
from dataclasses import dataclass
from typing import Literal

from oneshelf.reader.fetcher import UnitRef
from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority

JobKind = Literal["descriptor", "page", "book", "spine"]


@dataclass(frozen=True)
class Job:
    kind: JobKind
    unit: UnitRef
    priority: Priority
    index: int | None = None  # page / spine index; for kind "book": spine item to warm once the file is in
    origin: str | None = None  # the unit whose plan this job belongs to (what ``forget`` drops)


def on_context(unit: UnitRef, kind: str) -> list[Job]:
    """E29: descriptor + first pages (images), or the book file (+ spine 0 once present)."""
    p = Priority.PREFETCH
    if kind == "pages" and unit.page_source == "images":
        return [
            Job("descriptor", unit, p, None, unit.unit_id),
            *(Job("page", unit, p, i, unit.unit_id) for i in range(defaults.CONTEXT_WARM_PAGES)),
        ]
    if kind == "epub":
        return [Job("book", unit, p, 0, unit.unit_id)]
    if kind in ("pdf", "pages"):  # a PDF: only the download; rendering waits for a real open
        return [Job("book", unit, p, None, unit.unit_id)]
    return []


def on_page_list(
    unit: UnitRef, desc: PageDescriptor, cached: Set[int], next_unit: UnitRef | None
) -> list[Job]:
    n = desc.count
    if unit.page_source == "pdf":
        n = min(n, defaults.PDF_AHEAD_PAGES)
    jobs = [Job("page", unit, Priority.AHEAD, i, unit.unit_id) for i in range(n) if i not in cached]
    if next_unit is not None and unit.page_source == "images":
        p = Priority.PREFETCH
        jobs.append(Job("descriptor", next_unit, p, None, unit.unit_id))
        jobs.extend(Job("page", next_unit, p, i, unit.unit_id) for i in range(defaults.NEXT_UNIT_WARM_PAGES))
    return jobs


def on_view(unit: UnitRef, desc: PageDescriptor, index: int, cached: Set[int]) -> list[Job]:
    n = desc.count
    near_idx = [index + d for d in range(1, defaults.READER_NEAR_PAGES + 1)] + [index - 1]
    near = [i for i in near_idx if 0 <= i < n and i not in cached]
    jobs = [Job("page", unit, Priority.NEAR, i, unit.unit_id) for i in near]
    if unit.page_source == "pdf":
        ahead_range = range(
            index + defaults.READER_NEAR_PAGES + 1, min(n, index + defaults.PDF_AHEAD_PAGES + 1)
        )
    else:
        ahead_range = range(index + defaults.READER_NEAR_PAGES + 1, n)
    ahead = [i for i in ahead_range if i not in cached]
    if unit.page_source != "pdf":  # wrap round: pages before k last (the reader may have jumped ahead)
        ahead += [i for i in range(0, max(index - 1, 0)) if i not in cached]
    jobs.extend(Job("page", unit, Priority.AHEAD, i, unit.unit_id) for i in ahead)
    return jobs


def on_spine(unit: UnitRef, index: int, spine_count: int) -> list[Job]:
    return [
        Job("spine", unit, Priority.PREFETCH, i, unit.unit_id)
        for i in (index + 1, index - 1)
        if 0 <= i < spine_count
    ]
