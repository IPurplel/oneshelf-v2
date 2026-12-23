"""E100 GET /search and E101 GET /latest: many sources over one connection, one NDJSON line per source."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.base import SourceError
from tests.integration._catalog_helpers import fake_of

AsProfile = Callable[..., str]


def lines(r: Any) -> dict[str, dict[str, Any]]:
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    assert r.headers["cache-control"] == "no-store"
    return {x["source_id"]: x for x in map(json.loads, r.text.splitlines())}


@pytest.mark.parametrize("kind", ["search", "latest"])
def test_each_line_is_what_the_sources_own_endpoint_answers(
    client: TestClient, member: ProfileRow, as_profile: AsProfile, kind: str
) -> None:
    as_profile(client, member)
    q = {"q": "fake"} if kind == "search" else {}
    got = lines(client.get(f"/api/{kind}", params={**q, "source": ["fake", "nope", "fake"]}))
    own = client.get(f"/api/sources/fake/{kind}", params=q)
    assert set(got) == {"fake", "nope"}
    assert got["fake"]["status"] == own.status_code
    assert got["fake"].get("data", got["fake"].get("problem")) == own.json()
    missing = client.get(f"/api/sources/nope/{kind}", params=q)
    assert got["nope"]["status"] == missing.status_code and got["nope"]["problem"] == missing.json()


def test_the_content_filter_applies(client: TestClient, member: ProfileRow, as_profile: AsProfile) -> None:
    as_profile(client, member)
    data = lines(client.get("/api/search", params={"q": "ecchi", "source": "fake"}))["fake"]["data"]
    own = client.get("/api/sources/fake/search", params={"q": "ecchi"}).json()
    assert data["items"] == own["items"] and data["hidden_by_filter"] == own["hidden_by_filter"]


def test_a_failing_source_is_a_line_with_the_stable_code(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    fake_of(app).fail_next("search", SourceError("unavailable", "secret detail of the site"))
    line = lines(client.get("/api/search", params={"q": "fake", "source": "fake"}))["fake"]
    assert line["status"] == 503 and line["problem"]["code"] == "SOURCE_UNAVAILABLE"


def test_bad_requests(client: TestClient, member: ProfileRow, as_profile: AsProfile) -> None:
    assert client.get("/api/search", params={"q": "x", "source": "fake"}).status_code in (401, 409)
    as_profile(client, member)
    assert client.get("/api/search", params={"q": " ", "source": "fake"}).status_code == 422
    assert client.get("/api/search", params={"q": "x"}).status_code == 422
    assert client.get("/api/latest").status_code == 422


@pytest.mark.parametrize("kind", ["search", "latest"])
def test_more_than_forty_sources_in_one_call(
    client: TestClient, member: ProfileRow, as_profile: AsProfile, kind: str
) -> None:
    as_profile(client, member)
    many = ["fake", *(f"nope-{i}" for i in range(119))]
    params: dict[str, Any] = {"source": many, **({"q": "fake"} if kind == "search" else {})}
    got = lines(client.get(f"/api/{kind}", params=params))
    assert len(got) == 120 and got["fake"]["status"] == 200
