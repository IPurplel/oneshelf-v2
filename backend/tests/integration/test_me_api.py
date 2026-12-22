from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> TestClient:
    as_profile(client, member)
    return client


def test_settings_defaults_by_ui_language(
    client: TestClient, conn: Any, as_profile: Callable[..., str]
) -> None:
    from tests import factories

    ar = factories.make_profile(conn, name="Ar", ui_language="ar")
    en = factories.make_profile(conn, name="En", ui_language="en")
    as_profile(client, ar)
    j = client.get("/api/me/settings").json()
    assert j["content_languages"] == ["ar", "en"]
    assert j["reader_pages"] == {"mode": "auto", "direction": "auto", "fit": "auto", "spread": "auto"}
    assert j["reader_book"] == {
        "theme": "light",
        "font": "serif",
        "font_scale": 1.0,
        "line_height": 1.6,
        "measure": "normal",
    }
    assert j["content_filter"] == {"mangadex": ["safe", "suggestive"]}
    as_profile(client, en)
    assert client.get("/api/me/settings").json()["content_languages"] == ["en"]


def test_patch_deep_merge_and_array_replace(me: TestClient) -> None:
    r = me.patch(
        "/api/me/settings",
        json={"reader_pages": {"mode": "paged"}, "content_languages": ["PT-br".lower(), "en", "en"]},
    )
    assert r.status_code == 200
    j = r.json()
    assert j["reader_pages"] == {"mode": "paged", "direction": "auto", "fit": "auto", "spread": "auto"}
    assert j["content_languages"] == ["pt-br", "en"]
    r = me.patch("/api/me/settings", json={"reader_book": {"font_scale": 1.5}, "content_languages": ["ar"]})
    j = r.json()
    assert j["reader_pages"]["mode"] == "paged"  # earlier patch kept
    assert j["reader_book"] == {
        "theme": "light",
        "font": "serif",
        "font_scale": 1.5,
        "line_height": 1.6,
        "measure": "normal",
    }
    assert j["content_languages"] == ["ar"]
    assert me.get("/api/me/settings").json() == j


def test_invalid_values_report_every_error_and_write_nothing(me: TestClient) -> None:
    before = me.get("/api/me/settings").json()
    r = me.patch(
        "/api/me/settings",
        json={
            "reader_book": {"font_scale": 3.0, "line_height": 1.0},
            "content_languages": [],
            "bogus": 1,
            "reader_pages": {"mode": "sideways"},
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    locs = [e["loc"] for e in r.json()["errors"]]
    assert ["body", "reader_book", "font_scale"] in locs
    assert ["body", "reader_book", "line_height"] in locs
    assert ["body", "content_languages"] in locs
    assert ["body", "bogus"] in locs
    assert ["body", "reader_pages", "mode"] in locs
    assert me.get("/api/me/settings").json() == before


@pytest.mark.parametrize(
    "langs", [["EN"], ["english"], ["en_US"], ["a"], ["e n"], [f"l{i}x" for i in range(11)]]
)
def test_bad_language_tags(me: TestClient, langs: list[str]) -> None:
    assert me.patch("/api/me/settings", json={"content_languages": langs}).status_code == 422


def test_unknown_nested_key_and_non_object(me: TestClient) -> None:
    assert me.patch("/api/me/settings", json={"reader_pages": {"zoom": 1}}).status_code == 422
    assert me.patch("/api/me/settings", json={"reader_pages": "paged"}).status_code == 422
    assert (
        me.patch("/api/me/settings", content=b"[]", headers={"content-type": "application/json"}).status_code
        == 422
    )


def test_content_filter_in_patch_is_rejected_and_nothing_written(me: TestClient) -> None:
    before = me.get("/api/me/settings").json()
    r = me.patch(
        "/api/me/settings",
        json={"content_filter": {"mangadex": ["pornographic"]}, "reader_pages": {"mode": "paged"}},
    )
    assert r.status_code == 422
    err = next(e for e in r.json()["errors"] if e["loc"] == ["body", "content_filter"])
    assert err["msg"] == "set by the owner"
    assert me.get("/api/me/settings").json() == before


def test_reader_pages_accept_auto_and_explicit_values(me: TestClient) -> None:
    r = me.patch("/api/me/settings", json={"reader_pages": {"mode": "vertical", "fit": "width"}})
    assert r.status_code == 200 and r.json()["reader_pages"] == {
        "mode": "vertical",
        "direction": "auto",
        "fit": "width",
        "spread": "auto",
    }
    r = me.patch("/api/me/settings", json={"reader_pages": {"mode": "auto", "fit": "auto"}})
    assert r.status_code == 200 and r.json()["reader_pages"]["mode"] == "auto"
    assert r.json()["reader_pages"]["fit"] == "auto"
    assert me.patch("/api/me/settings", json={"reader_pages": {"fit": "stretch"}}).status_code == 422
