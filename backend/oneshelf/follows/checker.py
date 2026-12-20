"""One scheduled check of one followed track (P4-4; docs/plan/phase-4.md P4-4)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from oneshelf.events.types import EventPublisher
from oneshelf.follows.types import CheckResult, ReleaseSink
from oneshelf.sources.base import SourceRegistry

CheckKind = Literal["full", "incremental"]


@dataclass(frozen=True)
class CheckOutcome:
    track_id: str
    result: CheckResult
    kind: CheckKind
    new_units: int = 0
    error_code: str | None = None
    retry_after: float | None = None


class FollowChecker:
    """Fetch (BACKGROUND ticket) -> apply through ``library.catalog_write`` -> ``detect`` -> ``notify_release`` ->
    ReleaseSink -> events. ``notify`` and ``detect_fn`` are injectable for tests."""

    def __init__(
        self,
        db_path: Path,
        registry: SourceRegistry,
        *,
        publisher: EventPublisher,
        sink: ReleaseSink,
        notify: Callable[..., Any] | None = None,
        detect_fn: Callable[..., Any] | None = None,
    ) -> None:
        raise NotImplementedError("P4-4")

    def check(self, track_id: str, *, full: bool) -> CheckOutcome:
        raise NotImplementedError("P4-4")
