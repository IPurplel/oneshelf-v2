"""Follow & release contracts (CONTRACT FILE, P4-0; docs/plan/phase-4.md §4.2).

Row types shared by the follows packages, the ReleaseSink seam (download new releases; phase 3 implements it after
the rebase) and two small pure helpers every package uses.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from oneshelf.library.catalog_trust import TrustState
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceInfo

CheckResult = Literal["ok", "new", "suspicious", "error", "skipped"]
CheckState = Literal["pending", "ok", "suspicious", "error"]  # = schemas.FollowCheckState
DetectState = Literal["baseline", "none", "new", "suspicious", "absorbed"]


@dataclass(frozen=True)
class FollowRow:
    profile_id: str
    track_id: str
    work_id: str
    notify: bool
    download_new: bool
    created_at: str
    updated_at: str
    removed_at: str | None


@dataclass(frozen=True)
class WatchRow:
    track_id: str
    baseline_at: str | None
    last_check_at: str | None
    last_full_at: str | None
    next_check_at: str
    last_result: CheckResult | None
    last_error_code: str | None
    failures: int
    updated_at: str


@dataclass(frozen=True)
class DueTrack:
    track_id: str
    source_id: str
    next_check_at: str
    baseline_at: str | None
    last_full_at: str | None
    failures: int


@dataclass(frozen=True)
class ReleaseBatch:
    id: str
    track_id: str
    detected_at: str
    unit_ids: tuple[str, ...]  # reading order (units.source_order)


@dataclass(frozen=True)
class DetectResult:
    """``baseline``: no baseline existed, one was set, nothing released. ``none``: nothing new. ``new``: ``batch``
    holds the released units. ``suspicious``: catalogue held (INV-1), nothing released, baseline unchanged.
    ``absorbed``: a confirmed catalogue change moved the baseline without releases."""

    track_id: str
    state: DetectState
    batch: ReleaseBatch | None = None


@dataclass(frozen=True)
class ProfileRelease:
    """What one profile got from one batch: its new units (first seen after its follow) in reading order."""

    profile_id: str
    track_id: str
    work_id: str
    unit_ids: tuple[str, ...]
    download_new: bool


class ReleaseSink(Protocol):
    """Seam for "download new releases" (INV-9). Phase 4 ships ``NullReleaseSink``; after phase 3 merges,
    ``follows/download_sink.py`` queues downloads through phase 3's eligibility check and job queue."""

    def download_allowed(self, source_id: str) -> bool:
        """May a follow of this source opt in at all (E62 refuses ``download_new`` otherwise)."""
        ...

    def on_releases(self, conn: Any, releases: Sequence[ProfileRelease]) -> None:
        """Called after the notifications commit with the releases of follows that opted in. Never raises."""
        ...


class NullReleaseSink:
    def download_allowed(self, source_id: str) -> bool:
        return False

    def on_releases(self, conn: Any, releases: Sequence[ProfileRelease]) -> None:
        return None


def is_followable(info: SourceInfo) -> bool:
    """A track can be followed when its source lists units and is not a one-shot book source (O-22)."""
    return "catalog" in info.capabilities and info.id not in defaults.FOLLOW_EXCLUDED_SOURCES


def check_state(watch: WatchRow | None, trust: TrustState) -> CheckState:
    """The FollowItem.check_state shown to users."""
    if trust.state == "suspicious":
        return "suspicious"
    if watch is None or watch.last_result is None:
        return "pending"
    if watch.last_result == "error":
        return "error"
    return "ok"
