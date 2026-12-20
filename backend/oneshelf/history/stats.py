"""Reading stats from sessions (pure; docs/plan/phase-5.md P5-4, E94). Days are counted in the caller's zone."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from oneshelf.core import clock
from oneshelf.history.types import HistorySession
from oneshelf.settings import defaults

_RANGE_DAYS = {"7d": 7, "30d": 30, "365d": 365}


@dataclass(frozen=True)
class Stats:
    active_seconds: int
    sessions: int
    days_read: int
    units_completed: int
    works_read: int
    current_streak_days: int
    longest_streak_days: int
    top_works: list[tuple[str, int]]  # (work_id, active seconds), most time first


def parse_zone(name: str) -> ZoneInfo:
    """An IANA zone, or ValueError (an unknown name, a path-like string, an absurdly long one)."""
    if not name or len(name) > 64 or name.startswith("/") or ".." in name:
        raise ValueError("unknown time zone")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as e:
        raise ValueError("unknown time zone") from e


def counts(s: HistorySession) -> bool:
    """A session where something was read (a lone note with no time and no completion is only an open)."""
    return s.active_s > 0 or s.completed


def local_day(started_at: str, tz: ZoneInfo) -> date:
    return clock.from_iso(started_at).astimezone(tz).date()


def range_start_day(range_: str, tz: ZoneInfo, now: datetime) -> date | None:
    days = _RANGE_DAYS.get(range_)
    if days is None:
        return None
    return now.astimezone(tz).date() - timedelta(days=days - 1)


def range_start_utc_iso(range_: str, tz: ZoneInfo, now: datetime) -> str | None:
    """The UTC instant of local midnight of the first day in range (a cheap lower bound for the stored read)."""
    first = range_start_day(range_, tz, now)
    if first is None:
        return None
    return clock.to_iso(datetime(first.year, first.month, first.day, tzinfo=tz))


def _longest(days: set[date]) -> int:
    best = run = 0
    prev: date | None = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    return best


def _current(days: set[date], today: date) -> int:
    day = today if today in days else today - timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= timedelta(days=1)
    return n


def compute(sessions: Iterable[HistorySession], range_: str, tz: ZoneInfo, now: datetime) -> Stats:
    """``sessions`` should be the profile's whole (visible) history: the current streak needs days outside the range."""
    first = range_start_day(range_, tz, now)
    today = now.astimezone(tz).date()
    all_days: set[date] = set()
    in_range = []
    for s in sessions:
        if not counts(s):
            continue
        d = local_day(s.started_at, tz)
        all_days.add(d)
        if first is None or d >= first:
            in_range.append((d, s))
    range_days = {d for d, _ in in_range}
    per_work: dict[str, int] = defaultdict(int)
    for _, s in in_range:
        per_work[s.work_id] += s.active_s
    top = sorted(per_work.items(), key=lambda kv: (-kv[1], kv[0]))[: defaults.STATS_TOP_WORKS]
    return Stats(
        active_seconds=sum(s.active_s for _, s in in_range),
        sessions=len(in_range),
        days_read=len(range_days),
        units_completed=len({s.unit_id for _, s in in_range if s.completed}),
        works_read=len({s.work_id for _, s in in_range}),
        current_streak_days=_current(all_days, today),
        longest_streak_days=_longest(range_days),
        top_works=top,
    )
