"""INV-1 "suspicious catalogue" (phase 4): the trust state of a track's stored chapter list.

Table ``catalog_trust`` is owned by ``library`` and written only here (ARCHITECTURE 3, one writer per table).
P4-0 implements the read side (``get_state``); P4-1 implements ``assess`` / ``record`` and calls them from
``catalog_write.apply_catalog`` (docs/plan/phase-4.md §4.2, P4-1). Functions run inside the caller's
transaction and never commit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from oneshelf.sources.base import CatalogResult

TrustName = Literal["trusted", "suspicious"]
SuspicionReason = Literal["collapse", "disjoint"]
Verdict = Literal["trusted", "hold", "confirm"]


@dataclass(frozen=True)
class TrustState:
    track_id: str
    state: TrustName
    reason: SuspicionReason | None
    lost_count: int
    known_count: int
    suspicious_since: str | None
    rebased_at: str | None  # a held change was confirmed by a second agreeing check at this time

    @classmethod
    def trusted(cls, track_id: str) -> TrustState:
        return cls(track_id, "trusted", None, 0, 0, None, None)


@dataclass(frozen=True)
class Assessment:
    """``trusted``: apply as phase 1 did. ``hold``: suspicious; apply without marking anything missing and without
    renumbering known units (INV-1). ``confirm``: a second agreeing complete check; apply normally and rebase."""

    verdict: Verdict
    reason: SuspicionReason | None = None
    lost: frozenset[str] = frozenset()
    known_count: int = 0


def get_state(conn: Any, track_id: str) -> TrustState:
    row = conn.execute(
        "SELECT track_id, state, reason, lost_count, known_count, suspicious_since, rebased_at"
        " FROM catalog_trust WHERE track_id = ?",
        (track_id,),
    ).fetchone()
    if row is None:
        return TrustState.trusted(track_id)
    return TrustState(
        track_id=row["track_id"],
        state=row["state"],
        reason=row["reason"],
        lost_count=int(row["lost_count"]),
        known_count=int(row["known_count"]),
        suspicious_since=row["suspicious_since"],
        rebased_at=row["rebased_at"],
    )


def assess(conn: Any, track_id: str, result: CatalogResult, *, fetched_at: str) -> Assessment:
    """P4-1: compare ``result`` with the units stored as listed (``missing_since IS NULL``) and the pending
    suspicion. Rules in docs/plan/phase-4.md P4-1. Reads only."""
    raise NotImplementedError("P4-1")


def record(conn: Any, track_id: str, assessment: Assessment, *, fetched_at: str) -> None:
    """P4-1: persist the outcome of ``assess`` (pending suspicion, confirmation -> ``rebased_at``, recovery)."""
    raise NotImplementedError("P4-1")
