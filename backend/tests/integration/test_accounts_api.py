"""An account per person (ARCHITECTURE 4.6). Every browser here is its own cookie jar."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.core import clock
from oneshelf.profiles.session_repo import hash_token
from oneshelf.settings import defaults
from tests import factories

Browser = Callable[..., TestClient]
LOOK = {"avatar": "A", "color": "sky"}


@pytest.fixture
def browser(app: FastAPI, client: TestClient) -> Iterator[Browser]:
    n = iter(range(10, 250))

    def make() -> TestClient:  # the app is already started by `client`: no second lifespan
        return TestClient(app, base_url="http://127.0.0.1", client=(f"127.0.0.{next(n)}", 50000))

    yield make


@dataclass
class Account:
    id: str
    username: str
    password: str


@dataclass
class World:
    """The owner with a brother; a friend who may add people, and the friend's child."""

    owner_browser: TestClient
    friend_browser: TestClient
    owner: Account
    owner_pin: str
    brother: Account
    friend: Account
    child: Account


def sign_in(c: TestClient, who: Account, password: str | None = None) -> Any:
    return c.post(
        "/api/accounts/sign-in", json={"username": who.username, "password": password or who.password}
    )


def add(c: TestClient, name: str, **extra: Any) -> Account:
    username, password = name.lower(), factories.random_password()
    r = c.post(
        "/api/profiles", json={"name": name, "username": username, "password": password, **LOOK, **extra}
    )
    assert r.status_code == 201, r.text
    return Account(r.json()["id"], username, password)


def set_up_owner(c: TestClient) -> tuple[str, str]:
    pin = factories.random_pin()
    r = c.post("/api/setup", json={"name": "Owner", "pin": pin, **LOOK})
    assert r.status_code == 201
    return r.json()["profile"]["id"], pin


@pytest.fixture
def world(browser: Browser) -> World:
    o = browser()
    owner_id, pin = set_up_owner(o)
    owner = Account(owner_id, "boss", factories.random_password())
    r = o.put("/api/me/account", json={"username": owner.username, "new_password": owner.password})
    assert r.status_code == 200, r.text
    brother = add(o, "Brother")
    friend = add(o, "Friend", can_add_people=True)
    f = browser()
    assert sign_in(f, friend).status_code == 200
    own = factories.random_password()
    r = f.put("/api/me/account", json={"current_password": friend.password, "new_password": own})
    assert r.status_code == 200
    friend.password = own
    return World(o, f, owner, pin, brother, friend, add(f, "Child"))


def ids(r: Any) -> set[str]:
    assert r.status_code == 200, r.text
    return {i["id"] for i in r.json()["items"]}


# ---- before the owner turns accounts on -------------------------------------------------------------
def test_nothing_changes_until_the_owner_sets_a_password(browser: Browser) -> None:
    o, phone = browser(), browser()
    owner_id, _ = set_up_owner(o)
    r = o.post("/api/profiles", json={"name": "Brother", **LOOK})
    assert r.status_code == 201
    assert ids(phone.get("/api/profiles")) == {owner_id, r.json()["id"]}
    assert phone.put("/api/session", json={"profile_id": r.json()["id"]}).status_code == 200
    assert phone.get("/api/session").json()["accounts_on"] is False
    body = {"username": "me", "new_password": factories.random_password()}
    assert phone.put("/api/me/account", json=body).json()["code"] == "ACCOUNTS_OFF"
    assert sign_in(phone, Account("", "me", "whatever1")).json()["code"] == "ACCOUNTS_OFF"


def test_a_profile_from_before_keeps_its_device_and_library_and_can_choose_a_password(
    browser: Browser, conn: Any
) -> None:
    o, phone = browser(), browser()
    set_up_owner(o)
    pid = o.post("/api/profiles", json={"name": "Brother", **LOOK}).json()["id"]
    assert phone.put("/api/session", json={"profile_id": pid}).status_code == 200
    work = factories.make_work(conn)
    assert phone.put(f"/api/shelf/{work.id}", json={}).status_code == 201
    assert o.put(
        "/api/me/account", json={"username": "boss", "new_password": factories.random_password()}
    ).is_success
    assert phone.get(f"/api/shelf/{work.id}").json()["entry"] is not None
    assert ids(phone.get("/api/profiles")) == {pid}
    assert ids(browser().get("/api/profiles")) == set()
    me = Account(pid, "أخوي", factories.random_password())
    assert phone.put("/api/me/account", json={"new_password": me.password}).status_code == 422  # needs both
    r = phone.put("/api/me/account", json={"username": me.username, "new_password": me.password})
    assert r.status_code == 200
    other = browser()
    assert sign_in(other, me).status_code == 200
    assert other.get(f"/api/shelf/{work.id}").json()["entry"] is not None


# ---- who is told about whom --------------------------------------------------------------------------
def test_a_new_browser_is_told_about_nobody(world: World, browser: Browser) -> None:
    c = browser()
    assert c.get("/api/profiles").json() == {"items": []}
    state = c.get("/api/session").json()
    assert state["accounts_on"] is True and state["profile"] is None
    for who in (world.owner, world.brother, world.friend, world.child):
        r = c.put("/api/session", json={"profile_id": who.id})
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_the_picker_holds_only_this_browsers_accounts(world: World, browser: Browser) -> None:
    c = browser()
    sign_in(c, world.friend)
    sign_in(c, world.child)
    assert ids(c.get("/api/profiles")) == {world.friend.id, world.child.id}
    assert c.put("/api/session", json={"profile_id": world.friend.id}).status_code == 200  # no password again
    assert c.delete(f"/api/accounts/device/{world.friend.id}").status_code == 204
    assert ids(c.get("/api/profiles")) == {world.child.id}
    assert c.get("/api/me").status_code == 401
    assert c.put("/api/session", json={"profile_id": world.friend.id}).status_code == 404


def test_the_owner_and_the_friend_see_only_the_people_they_added(world: World) -> None:
    mine = world.owner_browser.get("/api/people")
    assert ids(mine) == {world.owner.id, world.brother.id, world.friend.id}
    assert "Child" not in mine.text and world.child.username not in mine.text
    assert ids(world.friend_browser.get("/api/people")) == {world.child.id}


def test_someone_elses_person_does_not_exist(world: World) -> None:
    for c, stranger in (
        (world.owner_browser, world.child),
        (world.friend_browser, world.brother),
        (world.friend_browser, world.owner),
    ):
        base = f"/api/profiles/{stranger.id}"
        answers = [
            c.patch(base, json={"name": "X"}),
            c.delete(base),
            c.get(f"{base}/content-filter"),
            c.put(f"{base}/content-filter", json={"mangadex": ["safe"]}),
            c.get(f"{base}/hidden-sources"),
            c.put(f"{base}/hidden-sources", json={"source_ids": []}),
            c.put(f"/api/people/{stranger.id}/account", json={"password": factories.random_password()}),
        ]
        assert [r.status_code for r in answers] == [404] * len(answers)


def test_people_without_the_permission_manage_nobody(world: World, browser: Browser) -> None:
    for who in (world.brother, world.child):
        c = browser()
        sign_in(c, who)
        assert c.get("/api/people").status_code == 403
        assert c.post("/api/profiles", json={"name": "X", **LOOK}).status_code == 403


def test_only_the_owner_lets_someone_add_people(world: World) -> None:
    f = world.friend_browser
    r = f.put(f"/api/people/{world.child.id}/account", json={"can_add_people": True})
    assert r.status_code == 403
    body = {
        "name": "Y",
        "username": "yy",
        "password": factories.random_password(),
        "can_add_people": True,
        **LOOK,
    }
    assert f.post("/api/profiles", json=body).status_code == 403


def test_the_same_display_name_in_two_families_says_nothing(world: World) -> None:
    add(world.owner_browser, "Noura")
    body = {"name": "Noura", "username": "noura2", "password": factories.random_password(), **LOOK}
    assert world.friend_browser.post("/api/profiles", json=body).status_code == 201


def test_downloads_are_seen_only_by_whoever_asked(world: World, conn: Any) -> None:
    from oneshelf.files import jobs_repo

    unit = factories.make_units(conn, factories.make_track(conn, factories.make_work(conn).id).id, 1)[0]
    job = jobs_repo.insert_download(conn, unit.id, world.child.id)
    assert job is not None
    conn.execute("UPDATE file_jobs SET state = 'failed' WHERE id = ?", (job.id,))
    for c in (world.owner_browser, world.friend_browser):
        assert c.get("/api/files/jobs?scope=finished").json()["jobs"] == []
        assert c.post(f"/api/files/jobs/{job.id}/cancel").status_code == 404
        assert c.post(f"/api/files/jobs/{job.id}/retry").status_code == 404


def test_a_familys_limits_never_exceed_what_the_owner_allowed(world: World, browser: Browser) -> None:
    o, f = world.owner_browser, world.friend_browser
    child = browser()
    sign_in(child, world.child)
    assert "fake" in {s["id"] for s in child.get("/api/sources").json()["items"]}
    assert o.put(f"/api/profiles/{world.friend.id}/content-filter", json={"mangadex": ["safe"]}).is_success
    assert o.put(f"/api/profiles/{world.friend.id}/hidden-sources", json={"source_ids": ["fake"]}).is_success
    wide = {"mangadex": list(defaults.CONTENT_RATINGS)}
    assert f.put(f"/api/profiles/{world.child.id}/content-filter", json=wide).is_success
    assert child.get("/api/me/settings").json()["content_filter"] == {"mangadex": ["safe"]}
    assert "fake" not in {s["id"] for s in child.get("/api/sources").json()["items"]}
    assert f.get(f"/api/profiles/{world.child.id}/hidden-sources").json() == {"source_ids": []}


# ---- passwords ---------------------------------------------------------------------------------------
def test_wrong_name_and_wrong_password_look_the_same(world: World, browser: Browser) -> None:
    a = sign_in(browser(), world.brother, factories.random_password())
    b = sign_in(browser(), Account("", "nobody", factories.random_password()))
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() and a.json()["code"] == "SIGN_IN_FAILED"


def test_a_name_that_exists_and_one_that_does_not_lock_the_same_way(world: World, browser: Browser) -> None:
    def codes(name: str) -> list[str]:
        c = browser()
        who = Account("", name, factories.random_password())
        return [sign_in(c, who).json()["code"] for _ in range(defaults.PIN_MAX_FAILURES_PER_CLIENT + 1)]

    assert codes(world.brother.username) == codes("nobody")
    assert codes("another")[-1] == "SIGN_IN_LOCKED"


def test_name_case_and_arabic_digits_do_not_matter(world: World, browser: Browser) -> None:
    o = world.owner_browser
    body = {"name": "Reem", "username": "Reem7", "password": "secret-1234", **LOOK}
    assert o.post("/api/profiles", json=body).status_code == 201
    assert sign_in(browser(), Account("", "rEEm٧", "secret-١٢٣٤")).status_code == 200
    assert (
        o.post("/api/profiles", json={**body, "name": "R2", "username": "REEM7"}).json()["code"]
        == "USERNAME_TAKEN"
    )


def test_a_new_password_signs_the_other_devices_out(world: World, browser: Browser) -> None:
    here, there = browser(), browser()
    sign_in(here, world.brother)
    sign_in(there, world.brother)
    new = factories.random_password()
    r = here.put(
        "/api/me/account", json={"current_password": factories.random_password(), "new_password": new}
    )
    assert r.status_code == 401 and r.json()["code"] == "PASSWORD_INVALID"
    assert here.put("/api/me/account", json={"new_password": new}).status_code == 422
    r = here.put("/api/me/account", json={"current_password": world.brother.password, "new_password": new})
    assert r.status_code == 200
    assert here.get("/api/me").status_code == 200
    assert there.get("/api/me").status_code == 401
    assert ids(there.get("/api/profiles")) == set()
    assert sign_in(there, world.brother).status_code == 401
    assert sign_in(there, world.brother, new).status_code == 200


def test_whoever_added_someone_can_give_a_new_password(world: World, browser: Browser) -> None:
    tablet = browser()
    sign_in(tablet, world.child)
    new = factories.random_password()
    r = world.friend_browser.put(f"/api/people/{world.child.id}/account", json={"password": new})
    assert r.status_code == 200
    assert tablet.get("/api/me").status_code == 401
    assert sign_in(tablet, world.child, new).status_code == 200


def test_the_friend_must_replace_the_password_the_owner_chose(world: World, browser: Browser) -> None:
    temp = factories.random_password()
    r = world.owner_browser.put(f"/api/people/{world.friend.id}/account", json={"password": temp})
    assert r.status_code == 200
    c = browser()
    assert sign_in(c, world.friend, temp).json()["password_change_required"] is True
    assert c.get("/api/people").json()["code"] == "PASSWORD_CHANGE_REQUIRED"
    own = {"current_password": temp, "new_password": factories.random_password()}
    assert c.put("/api/me/account", json=own).status_code == 200
    assert c.get("/api/session").json()["password_change_required"] is False
    assert ids(c.get("/api/people")) == {world.child.id}


def test_a_child_on_the_same_tablet_cannot_open_the_parents_controls(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    f = world.friend_browser
    sign_in(f, world.child)
    assert f.put("/api/session", json={"profile_id": world.friend.id}).status_code == 200
    assert f.get("/api/people").json()["code"] == "PASSWORD_REQUIRED"
    assert f.post("/api/me/verify-password", json={"password": "wrong"}).json()["code"] == "PASSWORD_INVALID"
    assert f.post("/api/me/verify-password", json={"password": world.friend.password}).status_code == 204
    assert f.get("/api/people").status_code == 200
    later = clock.now() + timedelta(seconds=defaults.PEOPLE_VERIFY_S + 5)
    monkeypatch.setattr(clock, "now", lambda: later)
    assert f.get("/api/me").status_code == 200  # reading goes on
    assert f.get("/api/people").json()["code"] == "PASSWORD_REQUIRED"


def test_switching_to_the_owner_still_needs_the_pin(world: World) -> None:
    o = world.owner_browser
    sign_in(o, world.brother)
    assert o.put("/api/session", json={"profile_id": world.owner.id}).json()["code"] == "PIN_REQUIRED"
    r = o.put("/api/session", json={"profile_id": world.owner.id, "pin": world.owner_pin})
    assert r.status_code == 200


def test_switching_keeps_the_browsers_accounts(world: World) -> None:
    f = world.friend_browser
    assert f.delete("/api/session").status_code == 204
    assert f.get("/api/me").status_code == 401
    assert ids(f.get("/api/profiles")) == {world.friend.id}


def test_sign_in_replaces_a_token_planted_before_it(world: World, browser: Browser) -> None:
    c = browser()
    sign_in(c, world.child)
    planted = c.cookies[SESSION_COOKIE]
    sign_in(c, world.friend)
    assert c.cookies[SESSION_COOKIE] != planted
    thief = browser()
    thief.cookies.set(SESSION_COOKIE, planted)
    assert thief.get("/api/me").status_code == 401 and ids(thief.get("/api/profiles")) == set()


def test_removing_a_friend_removes_their_family(world: World, browser: Browser, conn: Any) -> None:
    tablet = browser()
    sign_in(tablet, world.child)
    assert world.owner_browser.delete(f"/api/profiles/{world.friend.id}").status_code == 204
    assert tablet.get("/api/me").status_code == 401
    assert world.friend_browser.get("/api/me").status_code == 401
    left = {r[0] for r in conn.execute("SELECT id FROM profiles")}
    assert left == {world.owner.id, world.brother.id}


def test_no_answer_or_log_holds_a_password(
    world: World, browser: Browser, conn: Any, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    c, wrong = browser(), factories.random_password()
    texts = [
        sign_in(c, world.brother, wrong).text,
        sign_in(c, world.brother).text,
        c.put("/api/me/account", json={"current_password": wrong, "new_password": "short"}).text,
        world.owner_browser.get("/api/people").text,
    ]
    everything = "\n".join([*texts, caplog.text])
    for secret in (wrong, world.brother.password, "scrypt$", '"short"'):
        assert secret not in everything
    token = c.cookies[SESSION_COOKIE]
    assert conn.execute("SELECT 1 FROM sessions WHERE token_hash = ?", (hash_token(token),)).fetchone()
