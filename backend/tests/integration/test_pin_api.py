"""Owner PIN (ARCHITECTURE 4.4): lockouts, owner gating, idle lock, change, leaks. Random PIN per test."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from oneshelf.api.schemas import PinChange, SessionSelect, SetupRequest
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db import connection
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from tests import factories


class FakeNow:
    def __init__(self) -> None:
        self.t = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> FakeNow:
    f = FakeNow()
    monkeypatch.setattr(clock, "now", f)
    return f


def peer(app: FastAPI, ip: str) -> TestClient:
    return TestClient(
        app, base_url="http://127.0.0.1", client=(ip, 40000), headers={"Sec-Fetch-Site": "same-origin"}
    )


def wrong_pin(real: str) -> str:
    while True:
        p = factories.random_pin(8)
        if p != real:
            return p


def select(c: TestClient, profile_id: str, pin: str | None = None) -> Any:
    body: dict[str, Any] = {"profile_id": profile_id}
    if pin is not None:
        body["pin"] = pin
    return c.put("/api/session", json=body)


@pytest.fixture
def world(client: TestClient, now: FakeNow) -> tuple[TestClient, dict[str, Any], str]:
    """The app set up through E3: (owner's client, owner profile json, owner PIN)."""
    pin = factories.random_pin(8)
    r = client.post("/api/setup", json={"name": "Owner", "avatar": "O", "color": "forest", "pin": pin})
    assert r.status_code == 201
    return client, r.json()["profile"], pin


# ---- setup ------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", ["123", "123456789", "12a4", "", "12 34"])
def test_setup_rejects_malformed_pin_without_echo(client: TestClient, bad: str) -> None:
    r = client.post("/api/setup", json={"name": "O", "avatar": "O", "color": "forest", "pin": bad})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    if bad:
        assert bad not in r.text


def test_setup_requires_pin(client: TestClient) -> None:
    r = client.post("/api/setup", json={"name": "O", "avatar": "O", "color": "forest"})
    assert r.status_code == 422
    assert client.get("/api/session").json()["setup_required"] is True


def test_arabic_indic_pin_is_normalised_and_hash_is_scrypt(
    client: TestClient, conn: sqlite3.Connection, app: FastAPI
) -> None:
    pin = factories.random_pin(6)
    arabic = pin.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    persian = pin.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    r = client.post("/api/setup", json={"name": "O", "avatar": "O", "color": "forest", "pin": arabic})
    assert r.status_code == 201
    owner_id = r.json()["profile"]["id"]
    stored = conn.execute("SELECT pin_hash FROM profiles WHERE id = ?", (owner_id,)).fetchone()[0]
    assert stored.startswith("scrypt$") and pin not in stored
    other = peer(app, "127.0.0.1")
    assert select(other, owner_id, pin).status_code == 200
    assert select(peer(app, "127.0.0.1"), owner_id, persian).status_code == 200  # Persian digits too


# ---- selecting the owner ------------------------------------------------------------------------
def test_select_owner_needs_pin(world: Any, app: FastAPI) -> None:
    _, owner, pin = world
    c = peer(app, "192.168.1.10")
    r = select(c, owner["id"])
    assert (
        r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED" and r.json()["profile_id"] == owner["id"]
    )
    assert select(c, owner["id"], pin).status_code == 200
    assert c.get("/api/me").status_code == 200


def test_wrong_pin_counts_down_then_locks_and_escalates(
    world: Any, app: FastAPI, now: FakeNow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, owner, pin = world
    c = peer(app, "192.168.1.10")
    lefts = []
    for _ in range(4):
        r = select(c, owner["id"], wrong_pin(pin))
        assert r.status_code == 401 and r.json()["code"] == "PIN_INVALID"
        assert r.json()["profile_id"] == owner["id"]
        lefts.append(r.json()["attempts_left"])
    assert lefts == [4, 3, 2, 1]
    r = select(c, owner["id"], wrong_pin(pin))
    assert r.status_code == 429 and r.json()["code"] == "PIN_LOCKED"
    assert (
        r.headers["Retry-After"] == str(defaults.PIN_LOCKOUT_S)
        and r.json()["retry_after"] == defaults.PIN_LOCKOUT_S
    )

    calls: list[int] = []
    real_verify = pin_mod.verify_pin
    monkeypatch.setattr(pin_mod, "verify_pin", lambda *a, **k: calls.append(1) or real_verify(*a, **k))
    r = select(c, owner["id"], pin)  # the correct PIN during a lockout
    assert r.status_code == 429 and calls == []  # scrypt never ran
    now.advance(defaults.PIN_LOCKOUT_S + 1)
    assert select(c, owner["id"], pin).status_code == 200 and calls == [1]
    # success reset the counters and the escalation
    c2 = peer(app, "192.168.1.10")
    assert select(c2, owner["id"], wrong_pin(pin)).json()["attempts_left"] == 4


def test_second_consecutive_lockout_doubles_and_caps(world: Any, app: FastAPI, now: FakeNow) -> None:
    _, owner, pin = world
    c = peer(app, "192.168.1.10")
    waits = []
    for _ in range(7):
        r = None
        for _ in range(5):
            r = select(c, owner["id"], wrong_pin(pin))
        assert r is not None and r.status_code == 429
        waits.append(r.json()["retry_after"])
        now.advance(waits[-1] + 1)
    assert waits[:3] == [300, 600, 1200]
    assert waits[-1] == defaults.PIN_LOCKOUT_MAX_S and max(waits) == defaults.PIN_LOCKOUT_MAX_S


def test_per_client_then_per_profile_lockout(world: Any, app: FastAPI) -> None:
    _, owner, pin = world
    a, b, third = peer(app, "192.168.1.10"), peer(app, "192.168.1.11"), peer(app, "192.168.1.12")
    for _ in range(5):
        select(a, owner["id"], wrong_pin(pin))
    assert select(a, owner["id"], pin).status_code == 429
    assert select(b, owner["id"], wrong_pin(pin)).status_code == 401  # B can still try
    for _ in range(4):
        select(b, owner["id"], wrong_pin(pin))  # 10 failures in total against the owner
    assert select(third, owner["id"], pin).status_code == 429  # every client is locked out now


def test_reselecting_owner_on_unlocked_session_needs_no_pin(world: Any) -> None:
    c, owner, _ = world
    assert select(c, owner["id"]).status_code == 200


def test_selecting_a_member_clears_the_unlock_and_ignores_pin(world: Any, conn: sqlite3.Connection) -> None:
    c, owner, pin = world
    kid = c.post("/api/profiles", json={"name": "Kid", "avatar": "K", "color": "sky"}).json()
    r = select(c, kid["id"], factories.random_pin(4))  # a pin field for a member is ignored
    assert r.status_code == 200
    assert conn.execute("SELECT count(*) FROM sessions WHERE pin_verified_at IS NOT NULL").fetchone()[0] == 0
    assert select(c, owner["id"]).json()["code"] == "PIN_REQUIRED"
    assert select(c, owner["id"], pin).status_code == 200


def test_old_scrypt_params_are_rehashed_on_success(
    world: Any, app: FastAPI, conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, owner, pin = world
    monkeypatch.setattr(defaults, "PIN_SCRYPT_LOG2_N", 5)
    assert select(peer(app, "10.0.0.5"), owner["id"], pin).status_code == 200
    stored = conn.execute("SELECT pin_hash FROM profiles WHERE id = ?", (owner["id"],)).fetchone()[0]
    assert stored.split("$")[1] == "5"
    assert pin_mod.verify_pin(pin, stored)


# ---- gating -------------------------------------------------------------------------------------
OWNER_ROUTES = [
    ("post", "/api/profiles", {"name": "N", "avatar": "N", "color": "sky"}),
    ("patch", "/api/profiles/{m}", {"name": "N2"}),
    ("delete", "/api/profiles/{m}", None),
    ("patch", "/api/sources/mangadex", {"enabled": True}),
    ("post", "/api/sources/gutenberg/catalog/rebuild", None),
    ("post", "/api/sources/scp/catalog/rebuild", None),
    ("put", "/api/me/pin", {"current_pin": factories.random_pin(8), "new_pin": factories.random_pin(8)}),
    ("get", "/api/profiles/{m}/content-filter", None),
    ("put", "/api/profiles/{m}/content-filter", {"mangadex": ["safe"]}),
]


def call(c: TestClient, method: str, path: str, body: Any, member: str) -> Any:
    return c.request(method, path.format(m=member), json=body)


@pytest.mark.parametrize(("method", "path", "body"), OWNER_ROUTES)
def test_member_gets_owner_required_everywhere(
    client: TestClient,
    member: ProfileRow,
    owner: ProfileRow,
    as_profile: Callable[..., str],
    method: str,
    path: str,
    body: Any,
) -> None:
    as_profile(client, member)
    r = call(client, method, path, body, member.id)
    assert r.status_code == 403 and r.json()["code"] == "OWNER_REQUIRED"


@pytest.mark.parametrize(("method", "path", "body"), OWNER_ROUTES)
def test_locked_owner_session_gets_pin_required_everywhere(
    client: TestClient,
    member: ProfileRow,
    owner: ProfileRow,
    as_profile: Callable[..., str],
    method: str,
    path: str,
    body: Any,
) -> None:
    as_profile(client, owner, pin_verified_at=None)
    r = call(client, method, path, body, member.id)
    assert r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED" and r.json()["profile_id"] == owner.id


def test_locked_owner_session_cannot_use_profile_routes_and_reports_lock(
    client: TestClient, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, owner, pin_verified_at=None)
    for path in ("/api/me", "/api/me/settings", "/api/shelf"):
        r = client.get(path)
        assert r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED", path
    assert client.get("/api/session").json() == {
        "profile": None,
        "setup_required": False,
        "locked_profile_id": owner.id,
        "accounts_on": False,
        "sign_up_open": False,
        "password_change_required": False,
    }


# ---- idle lock ----------------------------------------------------------------------------------
def test_idle_owner_session_locks_and_pin_reentry_unlocks(
    world: Any, now: FakeNow, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, owner, pin = world
    for _ in range(3):  # each request is activity, so 3 x 11 h never locks
        now.advance(11 * 3600)
        assert c.get("/api/me").status_code == 200
    now.advance(defaults.OWNER_PIN_IDLE_S + 1)
    r = c.get("/api/me")
    assert r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED"
    assert c.get("/api/session").json()["locked_profile_id"] == owner["id"]
    assert select(c, owner["id"], pin).status_code == 200
    assert c.get("/api/me").status_code == 200


def test_get_requests_never_write_sessions(world: Any, now: FakeNow, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _, _ = world
    statements: list[str] = []
    real_connect = connection.connect

    def traced(db_path: Path) -> sqlite3.Connection:
        conn = real_connect(db_path)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(connection, "connect", traced)
    for _ in range(5):
        now.advance(60)
        assert c.get("/api/me").status_code == 200
        assert c.get("/api/session").status_code == 200
        assert c.get("/api/profiles").status_code == 200
    assert not [s for s in statements if s.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE"))]


# ---- change (E40) -------------------------------------------------------------------------------
def test_change_pin_flow(world: Any, app: FastAPI, now: FakeNow) -> None:
    c, owner, pin = world
    device2 = peer(app, "192.168.1.20")
    assert select(device2, owner["id"], pin).status_code == 200
    assert device2.get("/api/me").status_code == 200
    new = factories.random_pin(8)

    r = c.put("/api/me/pin", json={"current_pin": wrong_pin(pin), "new_pin": new})
    assert r.status_code == 401 and r.json()["code"] == "PIN_INVALID" and r.json()["attempts_left"] == 4

    assert c.put("/api/me/pin", json={"current_pin": pin, "new_pin": new}).status_code == 204
    assert c.get("/api/me").status_code == 200  # this session stays unlocked
    r = device2.get("/api/me")
    assert r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED"
    fresh = peer(app, "192.168.1.30")
    assert select(fresh, owner["id"], pin).json()["code"] == "PIN_INVALID"
    assert select(fresh, owner["id"], new).status_code == 200


def test_change_pin_wrong_current_counts_toward_lockout(world: Any) -> None:
    c, _, pin = world
    new = factories.random_pin(6)
    for _ in range(4):
        assert c.put("/api/me/pin", json={"current_pin": wrong_pin(pin), "new_pin": new}).status_code == 401
    r = c.put("/api/me/pin", json={"current_pin": wrong_pin(pin), "new_pin": new})
    assert r.status_code == 429 and r.json()["code"] == "PIN_LOCKED"
    assert c.put("/api/me/pin", json={"current_pin": pin, "new_pin": new}).status_code == 429


def test_change_pin_validation_is_not_an_attempt(world: Any, app: FastAPI) -> None:
    c, _, pin = world
    for _ in range(6):
        assert c.put("/api/me/pin", json={"current_pin": pin, "new_pin": "12"}).status_code == 422
    assert (
        c.put("/api/me/pin", json={"current_pin": pin, "new_pin": factories.random_pin(6)}).status_code == 204
    )


def test_member_cannot_change_pin(
    client: TestClient, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, member)
    r = client.put(
        "/api/me/pin", json={"current_pin": factories.random_pin(8), "new_pin": factories.random_pin(8)}
    )
    assert r.status_code == 403


# ---- the PIN never leaks ------------------------------------------------------------------------
def all_text_cells(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    cells = []
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        for col in conn.execute(f'PRAGMA table_info("{table}")').fetchall():
            if str(col[2]).upper() != "TEXT":
                continue
            for (v,) in conn.execute(f'SELECT "{col[1]}" FROM "{table}"').fetchall():  # noqa: S608
                if isinstance(v, str):
                    cells.append((table, col[1], v))
    return cells


def test_pin_never_leaks(
    client: TestClient, app: FastAPI, conn: sqlite3.Connection, caplog: pytest.LogCaptureFixture, now: FakeNow
) -> None:
    caplog.set_level(logging.DEBUG)
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "oneshelf"):
        logging.getLogger(name).setLevel(logging.DEBUG)
    pin, new, w1, w2, w3 = (factories.random_pin(8) for _ in range(5))
    bodies: list[str] = []
    r = client.post("/api/setup", json={"name": "O", "avatar": "O", "color": "forest", "pin": pin})
    bodies.append(r.text)
    owner_id = r.json()["profile"]["id"]
    other = peer(app, "192.168.1.40")
    for w in (w1, w2, w3):
        bodies.append(select(other, owner_id, w).text)
    bodies.append(client.put("/api/me/pin", json={"current_pin": pin, "new_pin": new}).text)
    bodies.append(client.put("/api/me/pin", json={"current_pin": pin, "new_pin": "12x"}).text)
    bodies.append(client.get("/api/profiles").text)
    bodies.append(client.get("/api/me").text)
    secrets_used = [pin, new, w1, w2, w3]
    for s in secrets_used:
        assert all(s not in b for b in bodies)
        assert all(s not in rec.getMessage() and s not in str(rec.args) for rec in caplog.records)
    for s in (pin, new):
        for table, col, v in all_text_cells(conn):
            if (table, col) == ("profiles", "pin_hash"):
                assert s != v and s not in v.split("$")[0:4]
                continue
            assert s != v, (table, col)
            with contextlib.suppress(ValueError):
                assert json.loads(v) != s, (table, col)
    profiles = json.loads(client.get("/api/profiles").text)["items"]
    assert all({"pin", "pin_hash"}.isdisjoint(p) for p in profiles) and profiles[0]["has_pin"] is True
    me = client.get("/api/me").json()
    assert "pin" not in me and "pin_hash" not in me and me["has_pin"] is True


def test_request_models_mask_the_pin() -> None:
    pin = factories.random_pin(8)
    for model in (
        SetupRequest(name="O", avatar="O", color="forest", pin=SecretStr(pin)),
        PinChange(current_pin=SecretStr(pin), new_pin=SecretStr(pin)),
        SessionSelect(profile_id="x", pin=SecretStr(pin)),
    ):
        assert pin not in repr(model) and pin not in str(model)
        assert "**********" in repr(model)


def test_no_pin_is_ever_configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert not [f.name for f in dataclasses.fields(Config) if "pin" in f.name.lower()]
    env = {"ONESHELF_DATA_DIR": str(tmp_path), "ONESHELF_OWNER_PIN": "424242", "ONESHELF_PIN": "424242"}
    cfg = Config.from_env(env)
    assert "424242" not in repr(cfg) and not hasattr(cfg, "owner_pin")
    bad = re.compile(r"^((OWNER|DEFAULT|INITIAL|ADMIN)_?PIN|PIN)$")
    assert not [n for n in dir(defaults) if bad.search(n)]


def test_env_pin_does_not_create_an_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from oneshelf.app import create_app

    monkeypatch.setenv("ONESHELF_OWNER_PIN", "424242")
    monkeypatch.setenv("ONESHELF_DATA_DIR", str(tmp_path / "d"))
    app = create_app(Config.from_env())
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        assert c.get("/api/session").json()["setup_required"] is True
        assert c.get("/api/profiles").json() == {"items": []}


# ---- parallel guesses (review M1): every attempt is counted before scrypt runs -------------------
def _parallel(n: int, fn: Callable[[], Any]) -> list[Any]:
    out: list[Any] = []
    start = threading.Barrier(n)

    def run() -> None:
        start.wait()
        out.append(fn())

    threads = [threading.Thread(target=run) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _slow_counting_verify(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    real = pin_mod.verify_pin

    def slow(*a: Any, **k: Any) -> bool:
        calls.append(1)
        time.sleep(0.05)  # keep earlier guesses inside "scrypt" while later ones arrive
        return real(*a, **k)

    monkeypatch.setattr(pin_mod, "verify_pin", slow)
    return calls


def test_parallel_wrong_pins_cannot_exceed_the_client_limit(
    world: Any, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, owner, pin = world
    calls = _slow_counting_verify(monkeypatch)
    guesses = [wrong_pin(pin) for _ in range(20)]
    it = iter(guesses)
    lock = threading.Lock()

    def attempt() -> Any:
        with lock:
            g = next(it)
        return select(peer(app, "192.168.1.77"), owner["id"], g)

    rs = _parallel(20, attempt)
    codes = [r.json()["code"] for r in rs]
    assert len(calls) <= defaults.PIN_MAX_FAILURES_PER_CLIENT
    assert codes.count("PIN_INVALID") + codes.count("PIN_LOCKED") == 20
    assert all(r.status_code == 429 for r in rs if r.json()["code"] == "PIN_LOCKED")


def test_parallel_wrong_current_pins_cannot_exceed_the_client_limit(
    world: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, _, pin = world
    calls = _slow_counting_verify(monkeypatch)
    guesses = iter([wrong_pin(pin) for _ in range(20)])
    lock = threading.Lock()

    def attempt() -> Any:
        with lock:
            g = next(guesses)
        return c.put("/api/me/pin", json={"current_pin": g, "new_pin": factories.random_pin(6)})

    rs = _parallel(20, attempt)
    codes = [r.json()["code"] for r in rs]
    assert len(calls) <= defaults.PIN_MAX_FAILURES_PER_CLIENT
    assert set(codes) <= {"PIN_INVALID", "PIN_LOCKED"}
    assert "PIN_LOCKED" in codes
