"""P4-0 wiring: the follow runtime starts and stops with the app and exposes its seams."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.follows import runtime
from oneshelf.follows.download_sink import DownloadReleaseSink


def test_runtime_state_is_present_while_the_app_runs(app: FastAPI, client: TestClient) -> None:
    assert hasattr(app.state.events, "publish")
    assert hasattr(app.state.release_sink, "on_releases")
    assert hasattr(app.state, "follow_scheduler")


def test_release_sink_is_the_download_sink_when_the_engine_runs(app: FastAPI, client: TestClient) -> None:
    """P4-12: with phase 3's download engine running, "download new releases" goes through its job queue."""
    assert app.state.download_engine is not None
    assert isinstance(app.state.release_sink, DownloadReleaseSink)
    assert app.state.follow_scheduler._checker._sink is app.state.release_sink  # noqa: SLF001
    assert app.state.release_sink.download_allowed("fake") is True  # SOURCE_DOWNLOADS_DEFAULT
    assert app.state.release_sink.download_allowed("webtoon") is False  # DOWNLOADS_NEVER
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
