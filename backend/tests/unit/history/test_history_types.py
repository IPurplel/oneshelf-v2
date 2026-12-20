"""History seam contract (plan 4.5): the null sink and the session shape P5-4 fills."""

from __future__ import annotations

import dataclasses

from oneshelf.history.types import HistorySession, HistorySink, NullHistorySink, ProgressNote


def test_null_sink_satisfies_the_protocol_and_has_no_pending_sessions() -> None:
    sink = NullHistorySink()
    assert isinstance(sink, HistorySink)
    sink.note(ProgressNote("p", "u", "w", "partial", 0.5, "2026-12-20T10:00:00Z"))
    assert sink.snapshot("p") == []


def test_history_session_mirrors_a_reading_history_row() -> None:
    fields = [f.name for f in dataclasses.fields(HistorySession)]
    assert fields == [
        "id",
        "profile_id",
        "unit_id",
        "work_id",
        "started_at",
        "ended_at",
        "active_s",
        "fraction_start",
        "fraction_end",
        "completed",
    ]


def test_the_shared_fake_satisfies_the_protocol() -> None:
    from tests.fakes.history import RecordingSink

    sink = RecordingSink()
    assert isinstance(sink, HistorySink)
    s = HistorySession("h1", "p", "u", "w", "t0", "t1", 30, 0.1, 0.2, False)
    sink.pending = [s, dataclasses.replace(s, id="h2", profile_id="q")]
    assert sink.snapshot("p") == [s]
    sink.forget("p")
    assert sink.snapshot("p") == []
