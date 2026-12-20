"""P4-0 wiring: the follow runtime starts and stops with the app and exposes its seams."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.follows import runtime


def test_runtime_state_is_present_while_the_app_runs(app: FastAPI, client: TestClient) -> None:
    assert hasattr(app.state.events, "publish")
    assert hasattr(app.state.release_sink, "on_releases")
    assert app.state.release_sink.download_allowed("fake") is False  # phase 3 not wired yet (INV-9)
    assert hasattr(app.state, "follow_scheduler")


def test_unknown_phase4_paths_answer_json_404(client: TestClient) -> None:
    r = client.get("/api/notifications/nope/nope")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/")


def test_dependency_getters_read_app_state(app: FastAPI, client: TestClient) -> None:
    class _Req:
        def __init__(self, a: FastAPI) -> None:
            self.app = a

    req = _Req(app)
    assert runtime.get_publisher(req) is app.state.events  # type: ignore[arg-type]
    assert runtime.get_release_sink(req) is app.state.release_sink  # type: ignore[arg-type]
    assert runtime.get_follow_scheduler(req) is app.state.follow_scheduler  # type: ignore[arg-type]
