"""The shared phase-5 fixtures behave as documented (so package tests can rely on them)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from tests.integration.organise.conftest import Library, op


def test_library_visibility_for_alice(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    assert c.get(f"/api/works/{library.work.id}").status_code == 200
    assert c.get(f"/api/works/{library.filtered.id}").status_code == 404
    assert c.get(f"/api/progress/works/{library.hidden.id}").status_code == 404


def test_bob_sees_the_hidden_source_work(library: Library, as_bob: Callable[[], TestClient]) -> None:
    assert as_bob().get(f"/api/progress/works/{library.hidden.id}").status_code == 200


def test_op_ids_are_distinct_and_valid() -> None:
    assert op(1) != op(2) and len(op(1)) >= 8
