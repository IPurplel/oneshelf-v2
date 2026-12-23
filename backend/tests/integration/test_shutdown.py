"""The server stops promptly although a tab holds the endless /api/events stream (2026-12-23: a deploy waited for
the full grace period and the app refused visits for three minutes)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator

import httpx
import pytest

from oneshelf.__main__ import Server, make_server
from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry
from tests import factories


def _until(done: Callable[[], bool], timeout: float = 15) -> None:
    end = time.monotonic() + timeout
    while not done():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


@pytest.fixture
def running(config: Config, fake_registry: SourceRegistry) -> Iterator[tuple[Server, threading.Thread, str]]:
    server = make_server(create_app(config, registry=fake_registry), config, port=0)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _until(lambda: server.started)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield server, thread, f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(20)


def test_an_open_event_stream_does_not_hold_up_the_stop(
    running: tuple[Server, threading.Thread, str], config: Config
) -> None:
    server, thread, base = running
    conn = connect(config.db_path)
    try:
        token = factories.make_session(conn, factories.make_profile(conn).id)
    finally:
        conn.close()
    with (
        httpx.Client(cookies={SESSION_COOKIE: token}, trust_env=False) as client,
        client.stream("GET", f"{base}/api/events", timeout=20) as r,
    ):
        assert r.status_code == 200
        lines = r.iter_lines()
        assert next(lines).startswith("retry:")
        began = time.monotonic()
        server.should_exit = True
        list(lines)  # ends by itself, cleanly: the browser then reconnects on its own
        thread.join(20)
        assert not thread.is_alive()
        assert time.monotonic() - began < defaults.SHUTDOWN_GRACE_S / 2


def test_any_other_slow_request_has_a_limit(
    running: tuple[Server, threading.Thread, str],
) -> None:
    assert running[0].config.timeout_graceful_shutdown == defaults.SHUTDOWN_GRACE_S
