"""What a reader request costs around the work itself: trips to worker threads, and the bytes of the JSON answers."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import anyio.to_thread
import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from oneshelf.api import schemas
from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.db.connection import LazyConnection
from oneshelf.profiles.models import ProfileRow
from tests import factories
from tests.integration.reader.conftest import Seeded
from tests.integration.reader.test_reader_speed import settle


def _trips(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    real = anyio.to_thread.run_sync

    async def counting(func: Any, *a: Any, **k: Any) -> Any:
        seen.append(getattr(getattr(func, "func", func), "__name__", "?"))
        return await real(func, *a, **k)

    monkeypatch.setattr(anyio.to_thread, "run_sync", counting)
    return seen


def test_a_cached_answer_makes_few_trips_to_worker_threads(
    signed_in: TestClient, seed: Callable[..., Seeded], monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = seed().unit("fm-1").id
    signed_in.get(f"/api/reader/units/{pages}/pages")
    signed_in.get(f"/api/reader/units/{pages}/pages/0")
    book = seed("fake-book").units[0].id
    signed_in.get(f"/api/reader/units/{book}")
    settle(signed_in)
    signed_in.get(f"/api/reader/units/{book}/book/spine/0")
    signed_in.get(f"/api/reader/units/{book}/book")
    settle(signed_in)
    seen = _trips(monkeypatch)
    for path in (f"{pages}/pages/0", f"{book}/book", f"{book}/book/spine/0"):
        seen.clear()
        assert signed_in.get(f"/api/reader/units/{path}").status_code == 200
        assert len(seen) <= 2, (path, seen)  # the profile check and the handler


@pytest.mark.parametrize(
    ("work", "path", "model"),
    [
        ("fake-manga", "", schemas.ReaderContext),
        ("fake-manga", "/pages", schemas.PageList),
        ("fake-book", "/book", schemas.BookManifest),
    ],
)
def test_json_answers_keep_their_shape(
    signed_in: TestClient, seed: Callable[..., Seeded], work: str, path: str, model: type[Any]
) -> None:
    uid = seed(work).units[0].id
    signed_in.get(f"/api/reader/units/{uid}")
    settle(signed_in)
    r = signed_in.get(f"/api/reader/units/{uid}{path}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/json"
    assert r.json() == jsonable_encoder(model.model_validate(r.json()))  # every field, defaults included


PATHS = ("", "/pages", "/pages/0", "/book", "/book/spine/0", "/book/res/x.png")


def test_a_request_without_a_profile_is_refused(
    app_client: TestClient, member: ProfileRow, seed: Callable[..., Seeded]
) -> None:
    uid = seed().unit("fm-1").id
    for path in PATHS:
        r = app_client.get(f"/api/reader/units/{uid}{path}")
        assert r.status_code == 401 and r.json()["code"] == "PROFILE_REQUIRED", path


def test_a_locked_owner_session_reads_nothing(
    app_client: TestClient, conn: Any, seed: Callable[..., Seeded]
) -> None:
    owner, _pin = factories.make_owner(conn)
    app_client.cookies.set(SESSION_COOKIE, factories.make_session(conn, owner.id, pin_verified_at=None))
    uid = seed().unit("fm-1").id
    for path in PATHS:
        r = app_client.get(f"/api/reader/units/{uid}{path}")
        assert r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED", path


def test_the_database_connection_is_closed_after_the_answer(
    signed_in: TestClient, seed: Callable[..., Seeded], monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = seed().unit("fm-1").id
    used: list[LazyConnection] = []
    real = LazyConnection.__init__

    def spy(self: LazyConnection, path: Any) -> None:
        used.append(self)
        real(self, path)

    closed: list[bool] = []
    real_close = LazyConnection.close
    monkeypatch.setattr(LazyConnection, "__init__", spy)
    monkeypatch.setattr(LazyConnection, "close", lambda c: closed.append(c.connected) or real_close(c))
    assert signed_in.get(f"/api/reader/units/{uid}").status_code == 200
    assert signed_in.get("/api/reader/units/nope").status_code == 404
    assert len(used) == 2 and closed == [True, True] and not any(c.connected for c in used)
