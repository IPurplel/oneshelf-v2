"""E44 GET/PUT /api/tracks/{id}/preferences: per profile, filtered like E26, validated."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow
from tests import factories

AsProfile = Callable[..., str]


def url(track_id: str) -> str:
    return f"/api/tracks/{track_id}/preferences"


def test_get_defaults_to_empty_with_the_tracks_groups(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    _, track, _ = factories.seed_fake(conn, "fake-manga", "en")
    as_profile(client, member)
    r = client.get(url(track.id))
    assert r.status_code == 200
    assert r.json() == {"track_id": track.id, "preferred_groups": [], "groups": ["Group A", "Group B"]}


def test_put_round_trip_normalises_and_keeps_order(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    _, track, _ = factories.seed_fake(conn, "fake-manga", "en")
    as_profile(client, member)
    r = client.put(url(track.id), json={"preferred_groups": [" Group B ", "Group A", "Group B"]})
    assert r.status_code == 200
    assert r.json()["preferred_groups"] == ["Group B", "Group A"]
    assert client.get(url(track.id)).json()["preferred_groups"] == ["Group B", "Group A"]
    assert client.put(url(track.id), json={"preferred_groups": []}).json()["preferred_groups"] == []
    assert client.get(url(track.id)).json()["preferred_groups"] == []


def test_another_profile_sees_nothing_and_cannot_change_it(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    _, track, _ = factories.seed_fake(conn, "fake-manga", "en")
    other = factories.make_profile(conn, name="Other")
    as_profile(client, member)
    client.put(url(track.id), json={"preferred_groups": ["Group B"]})
    as_profile(client, other)
    assert client.get(url(track.id)).json()["preferred_groups"] == []
    client.put(url(track.id), json={"preferred_groups": []})  # clearing 'my' preference ...
    as_profile(client, member)
    assert client.get(url(track.id)).json()["preferred_groups"] == ["Group B"]  # ... leaves the member's


def test_track_outside_the_content_filter_is_404(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    _, track, _ = factories.seed_fake(conn, "fake-ecchi", "en")  # rated erotica: hidden by the default filter
    as_profile(client, member)
    assert client.get(url(track.id)).status_code == 404
    assert client.put(url(track.id), json={"preferred_groups": ["x"]}).status_code == 404


def test_unknown_track_with_profile_is_404(
    client: TestClient, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    assert client.get(url("nope")).status_code == 404


def test_six_groups_empty_and_overlong_names_are_422(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    _, track, _ = factories.seed_fake(conn, "fake-manga", "en")
    as_profile(client, member)
    for bad in ([f"g{i}" for i in range(6)], [""], ["x" * 81]):
        r = client.put(url(track.id), json={"preferred_groups": bad})
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"


def test_preferences_steer_next_unit_in_the_reader(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    _, track, units = factories.seed_fake(conn, "fake-manga", "en")
    by = {u.source_key: u.id for u in units}
    as_profile(client, member)
    assert client.get(f"/api/reader/units/{by['fm-1']}").json()["next_unit_id"] == by["fm-2a"]
    client.put(url(track.id), json={"preferred_groups": ["Group B"]})
    assert client.get(f"/api/reader/units/{by['fm-1']}").json()["next_unit_id"] == by["fm-2b"]
    client.put(url(track.id), json={"preferred_groups": ["Group Z"]})  # absent everywhere: no skipping
    assert client.get(f"/api/reader/units/{by['fm-1']}").json()["next_unit_id"] == by["fm-2a"]


def test_saving_a_preferred_group_redirects_the_next_unit_warm_up(
    client: TestClient,
    conn: Any,
    member: ProfileRow,
    as_profile: AsProfile,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S4: E44 PUT drops the reader's per-unit memo, so E30's warm-up targets the newly preferred upload."""
    _, track, units = factories.seed_fake(conn, "fake-manga", "en")
    by = {u.source_key: u.id for u in units}
    as_profile(client, member)
    fetcher = client.app.state.fetcher  # type: ignore[attr-defined]
    warmed: list[str] = []
    real = fetcher.schedule

    def spy(unit: Any, jobs: Any) -> None:
        warmed.extend(j.unit.unit_id for j in jobs if j.kind == "descriptor")
        real(unit, jobs)

    monkeypatch.setattr(fetcher, "schedule", spy)
    assert client.get(f"/api/reader/units/{by['fm-1']}/pages").status_code == 200
    assert warmed[-1:] == [by["fm-2a"]]
    client.put(url(track.id), json={"preferred_groups": ["Group B"]})
    assert client.get(f"/api/reader/units/{by['fm-1']}/pages").status_code == 200
    assert warmed[-1:] == [by["fm-2b"]]
