"""E50 GET /api/storage, E51 POST /api/storage/{kind}/adopt (owner only)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from oneshelf.config import Config
from oneshelf.settings import defaults
from tests import factories


def test_e50_lists_the_four_roots_with_counts(
    client: TestClient, as_owner: Callable[[TestClient], str], config: Config
) -> None:
    as_owner(client)
    r = client.get("/api/storage")
    assert r.status_code == 200
    body = r.json()
    assert [x["kind"] for x in body["roots"]] == ["data", "cache", "content", "backup"]
    states = {x["kind"]: x["state"] for x in body["roots"]}
    assert states["data"] == "ok" and states["cache"] == "ok" and states["content"] == "unadopted"
    assert body["roots"][0]["free_bytes"] > 0
    assert (body["content_files"], body["content_bytes"], body["strays"]) == (0, 0, 0)


def test_e50_reports_an_unmounted_content_disk(
    client: TestClient, as_owner: Callable[[TestClient], str], config: Config
) -> None:
    as_owner(client)
    client.app.state.storage_roots.ensure_marker("content")  # type: ignore[attr-defined]
    assert {x["kind"]: x["state"] for x in client.get("/api/storage").json()["roots"]}["content"] == "ok"
    (config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    roots = {x["kind"]: x for x in client.get("/api/storage").json()["roots"]}
    assert roots["content"]["state"] == "unavailable" and roots["content"]["free_bytes"] is None


def test_e51_adopt_refuses_a_root_that_is_ok(
    client: TestClient, as_owner: Callable[[TestClient], str]
) -> None:
    as_owner(client)
    r = client.post("/api/storage/data/adopt")
    assert r.status_code == 409 and r.json()["code"] == "VALIDATION_FAILED"


def test_e51_adopt_takes_a_replacement_disk(
    client: TestClient, as_owner: Callable[[TestClient], str], config: Config
) -> None:
    as_owner(client)
    roots = client.app.state.storage_roots  # type: ignore[attr-defined]
    roots.ensure_marker("content")
    (config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    r = client.post("/api/storage/content/adopt")
    assert r.status_code == 200 and r.json()["state"] == "ok" and r.json()["kind"] == "content"
    assert (config.content_dir / defaults.ROOT_MARKER_NAME).exists()
    assert client.post("/api/storage/content/adopt").status_code == 409


def test_e51_adopt_refuses_a_folder_with_files(
    client: TestClient, as_owner: Callable[[TestClient], str], config: Config
) -> None:
    as_owner(client)
    client.app.state.storage_roots.ensure_marker("content")  # type: ignore[attr-defined]
    (config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    (config.content_dir / "keep.txt").write_text("x")
    assert client.post("/api/storage/content/adopt").status_code == 409
    assert (config.content_dir / "keep.txt").exists()


def test_e51_unknown_kind_is_a_validation_error(
    client: TestClient, as_owner: Callable[[TestClient], str]
) -> None:
    as_owner(client)
    assert client.post("/api/storage/floppy/adopt").status_code == 422


def test_owner_only_member_403_locked_owner_401_nobody(
    client: TestClient, member: Any, owner: Any, as_profile: Callable[..., str]
) -> None:
    calls = [("GET", "/api/storage"), ("POST", "/api/storage/content/adopt")]
    as_profile(client, member)
    for method, url in calls:
        r = client.request(method, url)
        assert r.status_code == 403 and r.json()["code"] == "OWNER_REQUIRED"
    as_profile(client, owner)  # PIN not verified
    for method, url in calls:
        r = client.request(method, url)
        assert r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED"
    client.cookies.clear()
    for method, url in calls:
        assert client.request(method, url).status_code == 401


def test_the_data_root_guard_flag_is_exposed_on_the_app(client: TestClient) -> None:
    assert client.app.state.storage_roots.blocked_reason is None  # type: ignore[attr-defined]
    assert factories  # keeps the import used for the fixtures' side effects


def test_e50_does_not_run_the_root_listeners_on_the_request_thread(
    client: TestClient, as_owner: Callable[[TestClient], str]
) -> None:
    as_owner(client)
    calls: list[object] = []
    client.app.state.storage_roots.add_listener(calls.append)  # type: ignore[attr-defined]
    assert client.get("/api/storage").status_code == 200
    assert calls == []
