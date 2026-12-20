"""Profile setting auto_download {next_units: 0..3} (O-20, INV-8: off by default) and the progress hook."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.files import auto_download
from oneshelf.profiles.models import ProfileRow
from tests import factories


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> TestClient:
    as_profile(client, member)
    return client


def test_auto_download_is_off_by_default(me: TestClient) -> None:
    assert me.get("/api/me/settings").json()["auto_download"] == {"next_units": 0}


@pytest.mark.parametrize("n", [0, 1, 2, 3])
def test_patch_sets_next_units(me: TestClient, n: int) -> None:
    r = me.patch("/api/me/settings", json={"auto_download": {"next_units": n}})
    assert r.status_code == 200 and r.json()["auto_download"] == {"next_units": n}
    assert me.get("/api/me/settings").json()["auto_download"] == {"next_units": n}


@pytest.mark.parametrize(
    "bad", [{"next_units": 4}, {"next_units": -1}, {"next_units": "2"}, {"every": 1}, "all"]
)
def test_invalid_values_are_422_and_change_nothing(me: TestClient, bad: Any) -> None:
    before = me.get("/api/me/settings").json()
    assert me.patch("/api/me/settings", json={"auto_download": bad}).status_code == 422
    assert me.get("/api/me/settings").json() == before


def test_one_profiles_setting_does_not_leak_to_another(
    client: TestClient, conn: Any, as_profile: Callable[..., str]
) -> None:
    a, b = factories.make_profile(conn, name="A"), factories.make_profile(conn, name="B")
    as_profile(client, a)
    client.patch("/api/me/settings", json={"auto_download": {"next_units": 2}})
    as_profile(client, b)
    assert client.get("/api/me/settings").json()["auto_download"] == {"next_units": 0}


# ---- the hook ----------------------------------------------------------------------------------------
@pytest.fixture
def hook_calls() -> Iterator[list[tuple[str, str]]]:
    calls: list[tuple[str, str]] = []
    auto_download.set_hook(lambda p, u: calls.append((p, u)))
    yield calls
    auto_download.set_hook(None)


def _put(client: TestClient, unit_id: str) -> int:
    body = {
        "base_revision": 0,
        "locator": {"type": "pages", "page_index": 1, "page_count": 6},
        "fraction": 0.2,
        "client_id": "desktop",
    }
    return client.put(f"/api/progress/units/{unit_id}", json=body).status_code


def _seed_unit(conn: Any) -> str:
    _, _, units = factories.seed_fake(conn, "fake-manga")
    return next(u.id for u in units if u.availability == "available")


def test_a_progress_write_notifies_the_hook_after_it_commits(
    me: TestClient, member: ProfileRow, conn: Any, hook_calls: list[tuple[str, str]]
) -> None:
    uid = _seed_unit(conn)
    assert _put(me, uid) == 200
    assert hook_calls == [(member.id, uid)]


def test_a_failing_hook_never_fails_the_put(me: TestClient, conn: Any) -> None:
    def boom(profile_id: str, unit_id: str) -> None:
        raise RuntimeError("engine is down")

    auto_download.set_hook(boom)
    try:
        assert _put(me, _seed_unit(conn)) == 200
    finally:
        auto_download.set_hook(None)


def test_a_conflicting_write_does_not_notify(
    me: TestClient, conn: Any, hook_calls: list[tuple[str, str]]
) -> None:
    uid = _seed_unit(conn)
    assert _put(me, uid) == 200
    hook_calls.clear()
    assert _put(me, uid) == 409  # base_revision 0 again: conflict
    assert hook_calls == []


def test_without_a_hook_notify_progress_is_a_no_op() -> None:
    auto_download.set_hook(None)
    auto_download.notify_progress("p", "u")
