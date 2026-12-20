"""Per-profile metadata corrections: the in-memory store and the overlay (CONTRACT, docs/plan/phase-5.md 4.4).

A correction overrides title, content type and/or reading direction of one work **for one profile** (owner
decision O-28, provisional). It lives in ``work_corrections`` and is applied when a work is served to the profile,
so a source refresh can never overwrite it (INV-4). Every phase-5 list and every overlaid phase-1 response
(E13 shelf, E23 work, E29 reader context, E39 continue) goes through these helpers.

``CorrectionStore`` memoises each profile's corrections (one query per profile per process; the table is small);
E96 writes call ``invalidate``. A memo hit touches no connection, so an E29 served from the reader's memo stays
database-free for corrections (P-7).
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping
from typing import Any

from oneshelf.api.schemas import Direction, WorkSummary
from oneshelf.library.catalog_read import effective_direction
from oneshelf.organise import corrections_repo
from oneshelf.organise.corrections_repo import CorrectionRow

_ALL = ""  # generation key for invalidate(None); profile ids are never empty


class CorrectionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_profile: dict[str, dict[str, CorrectionRow]] = {}
        self._generation: dict[str, int] = {}  # bumped by every invalidate; guards a load racing a write

    def for_profile(self, conn: Any, profile_id: str) -> Mapping[str, CorrectionRow]:
        with self._lock:
            hit = self._by_profile.get(profile_id)
            if hit is not None:
                return hit
            generation = self._generation.get(profile_id, 0)
            global_gen = self._generation.get(_ALL, 0)
        loaded = {c.work_id: c for c in corrections_repo.list_for_profile(conn, profile_id)}
        with self._lock:
            if (
                self._generation.get(profile_id, 0) == generation
                and self._generation.get(_ALL, 0) == global_gen
            ):
                return self._by_profile.setdefault(profile_id, loaded)
        # An invalidate ran while we loaded: the rows may predate that write, so do not memoise them.
        return loaded

    def get(self, conn: Any, profile_id: str, work_id: str) -> CorrectionRow | None:
        return self.for_profile(conn, profile_id).get(work_id)

    def invalidate(self, profile_id: str | None = None) -> None:
        """Forget one profile's memo (after its E96 write or deletion), or every profile's (None)."""
        with self._lock:
            if profile_id is None:
                self._by_profile.clear()
                self._generation[_ALL] = self._generation.get(_ALL, 0) + 1
            else:
                self._by_profile.pop(profile_id, None)
                self._generation[profile_id] = self._generation.get(profile_id, 0) + 1


def overlay_summary(summary: WorkSummary, correction: CorrectionRow | None) -> WorkSummary:
    """Title and content type from the correction; everything else (id, creator, cover) from the source."""
    if correction is None or (correction.title is None and correction.content_type is None):
        return summary
    update: dict[str, Any] = {}
    if correction.title is not None:
        update["title"] = correction.title
    if correction.content_type is not None:
        update["content_type"] = correction.content_type
    return summary.model_copy(update=update)


def overlay_summaries(
    store: CorrectionStore, conn: Any, profile_id: str, summaries: Iterable[WorkSummary]
) -> list[WorkSummary]:
    corr = store.for_profile(conn, profile_id)
    return [overlay_summary(s, corr.get(s.id)) for s in summaries]


def corrected_content_type(source_content_type: str, correction: CorrectionRow | None) -> str:
    if correction is not None and correction.content_type is not None:
        return correction.content_type
    return source_content_type


def corrected_direction(
    track_direction: str, source_content_type: str, correction: CorrectionRow | None
) -> Direction:
    """An explicit direction correction wins; otherwise a corrected content type re-resolves an ``auto`` track
    (ARCHITECTURE 8.1); a direction the source set explicitly is kept."""
    if correction is not None and correction.reading_direction is not None:
        return correction.reading_direction  # type: ignore[return-value]
    return effective_direction(track_direction, corrected_content_type(source_content_type, correction))


__all__ = [
    "CorrectionRow",
    "CorrectionStore",
    "corrected_content_type",
    "corrected_direction",
    "overlay_summaries",
    "overlay_summary",
]
