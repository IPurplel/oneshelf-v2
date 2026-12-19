"""E43 GET /api/sources/{id}/latest?page=: cached, filtered, capability-gated."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.base import SourceError
from tests import factories
from tests.integration._catalog_helpers import count, fake_of, set_filter

AsProfile = Callable[..., str]


def latest(c: TestClient, page: int = 1, source: str = "fake") -> Any:
    return c.get(f"/api/sources/{source}/latest", params={"page": page})


def latest_calls(app: FastAPI) -> int:
    return sum(1 for call in fake_of(app).calls if call[0] == "latest")


def test_first_call_hits_the_adapter_once_second_is_served_from_cache(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    first = latest(client)
    assert first.status_code == 200
    body = first.json()
    assert body["source_id"] == "fake" and body["query"] == "" and body["page"] == 1
    assert [i["source_key"] for i in body["items"]] == ["fake-pdf", "fake-long"]
    assert body["next_page"] == 2
    assert latest_calls(app) == 1
    fake_of(app).offline()
    t0 = time.perf_counter()
    second = latest(client)
    elapsed = time.perf_counter() - t0
    assert second.status_code == 200 and second.json() == body
    assert latest_calls(app) == 1  # the adapter was not asked again
    assert elapsed <= 0.05


def test_pages_are_cached_separately_and_the_filter_applies(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    page3 = latest(client, 3).json()  # fake-ecchi (erotica) and fake-manga
    assert [i["source_key"] for i in page3["items"]] == ["fake-manga"]
    assert page3["hidden_by_filter"] == 1 and page3["next_page"] is None
    assert latest(client, 2).json()["page"] == 2
    assert latest_calls(app) == 2


def test_the_cache_is_per_filter(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    other = factories.make_profile(conn, name="Wide")
    set_filter(conn, other.id, ["safe", "suggestive", "erotica", "pornographic"])
    as_profile(client, member)
    assert [i["source_key"] for i in latest(client, 3).json()["items"]] == ["fake-manga"]
    as_profile(client, other)
    assert [i["source_key"] for i in latest(client, 3).json()["items"]] == ["fake-ecchi", "fake-manga"]


def test_covers_are_registered_for_the_listing(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    items = latest(client).json()["items"]
    assert items and all(i["cover_id"] for i in items)
    assert count(conn, "covers") >= len(items)


def test_source_without_the_capability_is_409(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    fake_of(app).fail_next("latest", SourceError("capability", "no latest"))
    r = latest(client)
    assert r.status_code == 409 and r.json()["code"] == "CAPABILITY_UNAVAILABLE"


def test_unknown_source_is_404_and_page_is_bounded(
    client: TestClient, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    assert latest(client, source="nope").status_code == 404
    assert latest(client, 11).status_code == 422
    assert latest(client, 0).status_code == 422


def test_a_source_failure_is_a_problem_and_is_not_cached(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    fake_of(app).fail_next("latest", SourceError("unavailable", "down", retry_after=3))
    assert latest(client).status_code == 503
    assert latest(client).status_code == 200


@pytest.mark.parametrize("method", ["get"])
def test_requires_a_profile(client: TestClient, method: str) -> None:
    assert getattr(client, method)("/api/sources/fake/latest").status_code in (401, 409)
