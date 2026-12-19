"""Progress service (stub; P3 implements - docs/plan/phase-1.md 4.5)."""

from __future__ import annotations

from typing import Any

from oneshelf.api.schemas import ContinueItem, Progress, ProgressWrite, WorkProgress


class ProgressConflict(Exception):
    current: Progress


def get(conn: Any, profile_id: str, unit_id: str) -> Progress:
    raise NotImplementedError("owned by P3")


def write(conn: Any, profile_id: str, unit_id: str, data: ProgressWrite) -> Progress:
    raise NotImplementedError("owned by P3")


def mark(conn: Any, profile_id: str, unit_id: str, read: bool) -> Progress:
    raise NotImplementedError("owned by P3")


def work_progress(conn: Any, profile_id: str, work_id: str) -> WorkProgress:
    raise NotImplementedError("owned by P3")


def continue_items(
    conn: Any, profile_id: str, limit: int, *, allowed: frozenset[str] | None
) -> list[ContinueItem]:
    raise NotImplementedError("owned by P3")
