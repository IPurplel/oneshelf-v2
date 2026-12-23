"""People make their own accounts (ARCHITECTURE 4.6)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.settings import defaults
from tests import factories
from tests.integration.test_accounts_api import (  # noqa: F401  (fixtures)
    Browser,
    World,
    add,
    browser,
    ids,
    set_up_owner,
    world,
)


def sign_up(c: Any, username: str, name: str = "Noura", password: str | None = None) -> Any:
    body = {"name": name, "username": username, "password": password or factories.random_password()}
    return c.post("/api/accounts/sign-up", json=body)


def test_a_new_person_makes_an_account_and_is_in(world: World, browser: Browser) -> None:  # noqa: F811
    c, password = browser(), factories.random_password()
    assert c.get("/api/session").json()["sign_up_open"] is True
    r = sign_up(c, "noura", password=password)
    assert r.status_code == 201, r.text
    me = r.json()["profile"]
    assert not me["is_owner"] and not me["can_add_people"] and r.json()["password_change_required"] is False
    assert ids(c.get("/api/profiles")) == {me["id"]}  # told about nobody else
    assert c.get("/api/shelf").json()["items"] == []
    assert c.get("/api/people").status_code == 403
    assert "local" not in {s["id"] for s in c.get("/api/sources").json()["items"]}  # the owner's own files
    other = browser()
    signed = other.post("/api/accounts/sign-in", json={"username": "Noura", "password": password})
    assert signed.status_code == 200 and signed.json()["profile"]["id"] == me["id"]


def test_only_the_owner_sees_and_manages_self_made_accounts(world: World, browser: Browser) -> None:  # noqa: F811
    me = sign_up(browser(), "noura").json()["profile"]["id"]
    row = next(p for p in world.owner_browser.get("/api/people").json()["items"] if p["id"] == me)
    assert row["self_created"] is True and row["username"] == "noura"
    assert me not in ids(world.friend_browser.get("/api/people"))
    assert world.friend_browser.delete(f"/api/profiles/{me}").status_code == 404
    assert world.owner_browser.delete(f"/api/profiles/{me}").status_code == 204


def test_nothing_before_accounts_are_on(browser: Browser) -> None:  # noqa: F811
    set_up_owner(browser())
    c = browser()
    assert c.get("/api/session").json()["sign_up_open"] is False
    assert sign_up(c, "noura").json()["code"] == "ACCOUNTS_OFF"


def test_the_owner_closes_and_opens_it(world: World, browser: Browser) -> None:  # noqa: F811
    for c in (browser(), world.friend_browser):
        assert c.put("/api/accounts/sign-up", json={"open": False}).status_code in (401, 403)
    assert world.owner_browser.put("/api/accounts/sign-up", json={"open": False}).status_code == 200
    c = browser()
    assert c.get("/api/session").json()["sign_up_open"] is False
    r = sign_up(c, "noura")
    assert r.status_code == 403 and r.json()["code"] == "SIGN_UP_CLOSED"
    assert world.owner_browser.put("/api/accounts/sign-up", json={"open": True}).status_code == 200
    assert sign_up(c, "noura").status_code == 201


def test_a_shared_display_name_is_fine_and_a_taken_username_is_not(world: World, browser: Browser) -> None:  # noqa: F811
    assert sign_up(browser(), "noura", name="Brother").status_code == 201
    assert sign_up(browser(), "noura2", name="Brother").status_code == 201
    r = sign_up(browser(), "BROTHER")
    assert r.status_code == 409 and r.json()["code"] == "USERNAME_TAKEN"
    assert sign_up(browser(), "ok-name", name="   ").status_code == 422


def test_one_device_cannot_fill_the_server(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = browser()
    for i in range(defaults.SIGN_UPS_PER_CLIENT_DAY):
        assert sign_up(c, f"user{i}").status_code == 201
    c.cookies.clear()  # a new cookie jar does not help
    r = sign_up(c, "one-more")
    assert r.status_code == 429 and r.json()["code"] == "SIGN_UP_LOCKED" and r.json()["retry_after"] > 0
    assert sign_up(browser(), "elsewhere").status_code == 201
    later = clock.now() + timedelta(days=1, seconds=1)
    monkeypatch.setattr(clock, "now", lambda: later)
    assert sign_up(c, "one-more").status_code == 201


def test_usernames_cannot_be_looked_up_at_speed(world: World, browser: Browser) -> None:  # noqa: F811
    c = browser()
    codes = [sign_up(c, "brother").status_code for _ in range(defaults.SIGN_UP_TRIES_PER_CLIENT_HOUR + 1)]
    assert codes == [409] * defaults.SIGN_UP_TRIES_PER_CLIENT_HOUR + [429]


def test_there_is_a_last_account_and_it_leaves_the_owners_own_limit_alone(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(defaults, "SIGN_UP_MAX_ACCOUNTS", 2)
    monkeypatch.setattr(defaults, "MAX_PROFILES", 4)  # owner, brother, friend, and one more
    assert [sign_up(browser(), f"user{i}").status_code for i in range(3)] == [201, 201, 409]
    add(world.owner_browser, "Sister")


def test_no_answer_or_log_holds_the_password(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    password = factories.random_password()
    r = sign_up(browser(), "noura", password=password)
    bad = sign_up(browser(), "x y", password=password)
    assert bad.status_code == 422
    assert password not in r.text + bad.text + caplog.text
