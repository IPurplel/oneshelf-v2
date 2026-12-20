"""Leak attribution for the files tests.

An unclosed ``sqlite3.Connection`` is reported by CPython as an *unraisable* ResourceWarning when it is garbage
collected, which pytest turns into an error in whichever test happens to be running at that moment. Collecting
here, after each test's own fixtures, pins the failure on the test that leaked.
"""

from __future__ import annotations

import contextlib
import gc
import sqlite3
from collections.abc import Iterator

import pytest

_TRACKED: list[sqlite3.Connection] = []


def track(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Register a connection a test helper opened outside a fixture; it is closed when the test ends."""
    _TRACKED.append(conn)
    return conn


@pytest.fixture(autouse=True)
def _close_tracked_and_collect() -> Iterator[None]:
    yield
    while _TRACKED:
        with contextlib.suppress(sqlite3.Error):
            _TRACKED.pop().close()
    gc.collect()
