"""A screen that shows a few works asks for a few: ``limit`` on the shelf (E13) and on a smart shelf's items (E99), and a
download job that brings its own cover (E46)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.core.ids import new_id
from oneshelf.profiles.models import ProfileRow
from tests.integration.test_query_plans import library


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str], conn: Any) -> TestClient:
    library(conn, member, 5)
    as_profile(client, member)
    return client


def test_the_shelf_can_be_asked_for_its_first_works(me: TestClient) -> None:
    whole = me.get("/api/shelf").json()["items"]
    assert len(whole) == 5
    assert me.get("/api/shelf?limit=2").json()["items"] == whole[:2]
    for bad in ("0", "99999999999999999999"):
        assert me.get(f"/api/shelf?limit={bad}").status_code == 422


def test_a_smart_shelf_gives_a_few_works_and_how_many_there_are(me: TestClient) -> None:
    made = me.post("/api/smart-shelves", json={"op_id": new_id(), "name": "All", "query": {"on_shelf": True}})
    assert made.status_code == 201, made.text
    url = f"/api/smart-shelves/{made.json()['id']}/items"
    whole = me.get(url).json()
    assert len(whole["items"]) == 5 and whole["total"] == 5
    few = me.get(f"{url}?limit=2").json()
    assert few["items"] == whole["items"][:2]
    assert few["total"] == 5 and few["truncated"] is False


def test_a_job_brings_the_cover_of_its_work(me: TestClient) -> None:
    covers = {i["work"]["id"]: i["work"]["cover_id"] for i in me.get("/api/shelf").json()["items"]}
    jobs = me.get("/api/files/jobs?scope=finished").json()["jobs"]
    assert len(jobs) == 5
    assert all(j["cover_id"] is not None and j["cover_id"] == covers[j["work_id"]] for j in jobs)
