"""What a reader request costs around the work itself: trips to worker threads, and the bytes of the JSON answers."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import anyio.to_thread
import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from oneshelf.api import schemas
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


def test_no_profile_is_still_refused(app_client: TestClient, seed: Callable[..., Seeded]) -> None:
    uid = seed().unit("fm-1").id
    for path in ("", "/pages", "/pages/0", "/book", "/book/spine/0", "/book/res/x.png"):
        r = app_client.get(f"/api/reader/units/{uid}{path}")
        assert r.status_code == 409 or (r.status_code == 401 and r.json()["code"] == "PROFILE_REQUIRED")
