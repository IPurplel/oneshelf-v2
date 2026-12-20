"""P5-0 wiring (plan 4.5): app state, routers, and the history hook on progress writes.

The history hook never writes the database itself (the recorder batches in memory, P-7 / plan 4.5) and never fails
or blocks a progress PUT; a conflict (409) records nothing."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.history.types import HistorySink, NullHistorySink, ProgressNote
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from tests import factories

ROUTERS = ("collections", "tags", "notes", "annotations", "history", "corrections", "smart_shelves")


class RecordingSink:
    def __init__(self) -> None:
        self.notes: list[ProgressNote] = []
        self.forgotten: list[tuple[str, str | None]] = []

    def note(self, note: ProgressNote) -> None:
        self.notes.append(note)

    def forget(self, profile_id: str, work_id: str | None = None) -> None:
        self.forgotten.append((profile_id, work_id))

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass


class ExplodingSink(RecordingSink):
    def note(self, note: ProgressNote) -> None:
        raise RuntimeError("history is broken")


def _body(base: int, fraction: float = 0.2) -> dict[str, Any]:
    return {
        "base_revision": base,
        "locator": {"type": "pages", "page_index": 1, "page_count": 6},
        "fraction": fraction,
        "client_id": "desktop",
    }


def test_app_state_has_history_sink_and_correction_store(app: FastAPI, client: TestClient) -> None:
    assert isinstance(app.state.history, HistorySink)
    assert isinstance(app.state.corrections, CorrectionStore)


def test_null_sink_satisfies_the_protocol() -> None:
    assert isinstance(NullHistorySink(), HistorySink)


def test_every_phase5_router_module_exists_and_is_mounted(app: FastAPI, client: TestClient) -> None:
    for name in ROUTERS:
        module = importlib.import_module(f"oneshelf.api.{name}")
        assert module.router is not None
    # an empty router answers 404 problem JSON for its prefix until its package lands
    r = client.get("/api/collections")
    assert r.status_code in (200, 401, 404)


def test_progress_put_and_mark_note_history(
    app: FastAPI, client: TestClient, conn: Any, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    sink = RecordingSink()
    app.state.history = sink
    w = factories.make_work(conn)
    t = factories.make_track(conn, w.id)
    (u,) = factories.make_units(conn, t.id, 1)
    conn.commit()
    as_profile(client, member)
    assert client.put(f"/api/progress/units/{u.id}", json=_body(0)).status_code == 200
    assert client.put(f"/api/progress/units/{u.id}", json=_body(0)).status_code == 409  # conflict: no note
    assert client.post(f"/api/progress/units/{u.id}/read", json={"read": True}).status_code == 200
    assert [(n.profile_id, n.unit_id, n.work_id, n.state) for n in sink.notes] == [
        (member.id, u.id, w.id, "partial"),
        (member.id, u.id, w.id, "read"),
    ]
    assert sink.notes[0].fraction == 0.2 and sink.notes[0].at


def test_a_failing_history_sink_never_fails_the_progress_put(
    app: FastAPI, client: TestClient, conn: Any, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    app.state.history = ExplodingSink()
    w = factories.make_work(conn)
    t = factories.make_track(conn, w.id)
    (u,) = factories.make_units(conn, t.id, 1)
    conn.commit()
    as_profile(client, member)
    r = client.put(f"/api/progress/units/{u.id}", json=_body(0))
    assert r.status_code == 200 and r.json()["revision"] == 1
