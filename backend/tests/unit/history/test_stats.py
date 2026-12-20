"""P5-4 stats: days are counted in the caller's time zone; streaks end today or yesterday."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from oneshelf.history import stats
from oneshelf.history.types import HistorySession

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def s(
    i: str, started: str, active: int = 60, *, work: str = "w1", unit: str = "u1", done: bool = False
) -> HistorySession:
    return HistorySession(i, "p", unit, work, started, started, active, 0.0, 0.5, done)


def test_stats_days_follow_the_time_zone() -> None:
    # 23:30 UTC on the 19th is already the 20th in Riyadh (UTC+3) but still the 19th in UTC
    sessions = [s("a", "2026-12-19T23:30:00.000Z"), s("b", "2026-12-20T01:00:00.000Z")]
    utc = stats.compute(sessions, "30d", ZoneInfo("UTC"), NOW)
    riyadh = stats.compute(sessions, "30d", ZoneInfo("Asia/Riyadh"), NOW)
    assert utc.days_read == 2
    assert riyadh.days_read == 1
    assert riyadh.active_seconds == 120 and riyadh.sessions == 2


def test_stats_streaks() -> None:
    days = ["2026-12-20", "2026-12-19", "2026-12-18", "2026-12-15", "2026-12-14"]
    sessions = [s(f"s{i}", f"{d}T10:00:00.000Z") for i, d in enumerate(days)]
    r = stats.compute(sessions, "30d", ZoneInfo("UTC"), NOW)
    assert (r.current_streak_days, r.longest_streak_days) == (3, 3)
    # nothing today: a streak ending yesterday still counts
    r = stats.compute(sessions[1:], "30d", ZoneInfo("UTC"), NOW)
    assert r.current_streak_days == 2
    # a gap of a full day breaks it
    r = stats.compute(sessions[3:], "30d", ZoneInfo("UTC"), NOW)
    assert (r.current_streak_days, r.longest_streak_days) == (0, 2)


def test_stats_ranges_totals_and_top_works() -> None:
    sessions = [
        s("a", "2026-12-20T10:00:00.000Z", 100, work="w1", unit="u1", done=True),
        s("b", "2026-12-19T10:00:00.000Z", 300, work="w2", unit="u2"),
        s("c", "2026-12-01T10:00:00.000Z", 900, work="w3", unit="u3", done=True),
        s("d", "2026-12-20T11:00:00.000Z", 0, work="w4", unit="u4"),  # nothing read: not a day, not a session
    ]
    week = stats.compute(sessions, "7d", ZoneInfo("UTC"), NOW)
    assert (week.active_seconds, week.sessions, week.days_read) == (400, 2, 2)
    assert (week.units_completed, week.works_read) == (1, 2)
    assert [(w, secs) for w, secs in week.top_works] == [("w2", 300), ("w1", 100)]
    month = stats.compute(sessions, "30d", ZoneInfo("UTC"), NOW)
    assert month.active_seconds == 1300 and month.units_completed == 2
    assert month.top_works[0] == ("w3", 900)
    week_only_old = stats.compute(sessions[2:3], "7d", ZoneInfo("UTC"), NOW)
    assert week_only_old.sessions == 0 and week_only_old.top_works == []
    # a longest streak is measured inside the range, the current streak is not
    all_time = stats.compute(sessions, "all", ZoneInfo("UTC"), NOW)
    assert all_time.sessions == 3


def test_top_works_are_capped() -> None:
    sessions = [s(f"s{i}", "2026-12-20T10:00:00.000Z", 10 + i, work=f"w{i}", unit=f"u{i}") for i in range(9)]
    r = stats.compute(sessions, "7d", ZoneInfo("UTC"), NOW)
    assert len(r.top_works) == 5 and r.top_works[0][0] == "w8"


def test_parse_zone_rejects_unknown_names() -> None:
    assert stats.parse_zone("Asia/Riyadh").key == "Asia/Riyadh"
    for bad in ("Mars/Base", "", "../etc/passwd", "x" * 300):
        with pytest.raises(ValueError):
            stats.parse_zone(bad)
