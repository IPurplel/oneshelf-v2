"""Wall clock. Tests freeze time with ``monkeypatch.setattr(clock, "now", ...)``.

Callers must use ``clock.now()`` / ``clock.now_iso()`` through the module so the patch takes effect.
"""

from __future__ import annotations

from datetime import UTC, datetime


def now() -> datetime:
    return datetime.now(UTC)


def to_iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def now_iso() -> str:
    return to_iso(now())
