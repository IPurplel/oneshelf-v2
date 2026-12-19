from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from oneshelf.api import deps
from oneshelf.core import clock
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.session_repo import SessionStore
from oneshelf.settings import defaults
from tests import factories

PROBE = APIRouter()


@PROBE.get("/api/_t/profile")
def t_profile(p: ProfileRow = Depends(deps.require_profile)) -> dict[str, Any]:
    return {"profile_id": p.id}


@PROBE.get("/api/_t/owner")
def t_owner(p: ProfileRow = Depends(deps.require_owner)) -> dict[str, Any]:
    return {"owner_id": p.id}


@PROBE.get("/api/_t/current")
def t_current(p: ProfileRow | None = Depends(deps.current_profile)) -> dict[str, Any]:
    return {"profile_id": p.id if p else None}


@PROBE.post("/api/_t/post")
def t_post() -> dict[str, bool]:
    return {"ok": True}


@pytest.fixture
def probe_app(app: FastAPI, client: TestClient) -> FastAPI:  # client first: the app has started
    app.include_router(PROBE)
    return app


def peer(app: FastAPI, ip: str) -> TestClient:
    """A client with another peer address; no lifespan (state comes from the started `client` fixture)."""
    return TestClient(app, base_url="http://127.0.0.1", client=(ip, 40000))


# ---- network guards -------------------------------------------------------------------------
@pytest.mark.parametrize("ip", ["8.8.8.8", "100.64.1.2", "2001:db8::1"])
def test_peer_outside_trusted_networks_rejected(probe_app: FastAPI, ip: str) -> None:
    r = peer(probe_app, ip).get("/api/health")
    assert r.status_code == 403 and r.json()["code"] == "NETWORK_NOT_TRUSTED"


@pytest.mark.parametrize(
    "ip", ["127.0.0.1", "10.1.2.3", "172.20.0.5", "192.168.1.9", "::1", "fd00::5", "fe80::1"]
)
def test_trusted_peers_allowed(probe_app: FastAPI, ip: str) -> None:
    assert peer(probe_app, ip).get("/api/health").status_code == 200


def test_ipv4_mapped_ipv6_peer_is_judged_as_ipv4(probe_app: FastAPI) -> None:
    assert peer(probe_app, "::ffff:192.168.1.9").get("/api/health").status_code == 200
    assert peer(probe_app, "::ffff:8.8.8.8").get("/api/health").status_code == 403


def test_x_forwarded_for_is_ignored(probe_app: FastAPI) -> None:
    r = peer(probe_app, "8.8.8.8").get("/api/health", headers={"X-Forwarded-For": "127.0.0.1"})
    assert r.status_code == 403


def test_bad_host_is_421(client: TestClient) -> None:
    r = client.get("/api/health", headers={"Host": "evil.example"})
    assert r.status_code == 421 and r.json()["code"] == "HOST_NOT_ALLOWED"


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "127.0.0.1:8420", "localhost", "localhost:8420", "192.168.1.5:8420", "[::1]:8420"]
)
def test_ip_literals_and_localhost_hosts_allowed(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


def test_allowed_hosts_setting(app: FastAPI, client: TestClient) -> None:
    from oneshelf.api.middleware import HostGuard

    assert HostGuard(lambda *a: None, allowed_hosts=("shelf.lan",))._ok("shelf.lan:8420")  # type: ignore[arg-type,return-value]
    assert not HostGuard(lambda *a: None, allowed_hosts=())._ok("shelf.lan")  # type: ignore[arg-type,return-value]


def test_foreign_origin_rejected_same_origin_passes(probe_app: FastAPI, client: TestClient) -> None:
    bad = client.post("/api/_t/post", headers={"Origin": "http://evil.example"})
    assert bad.status_code == 403 and bad.json()["code"] == "ORIGIN_REJECTED"
    assert client.post("/api/_t/post", headers={"Origin": "http://127.0.0.1"}).status_code == 200
    assert client.post("/api/_t/post", headers={"Origin": "null"}).status_code == 403


def test_sec_fetch_site_same_origin_passes_from_lan(probe_app: FastAPI) -> None:
    lan = peer(probe_app, "192.168.1.9")
    assert lan.post("/api/_t/post", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert lan.post("/api/_t/post", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_no_origin_passes_from_loopback_but_not_from_lan(probe_app: FastAPI, client: TestClient) -> None:
    assert client.post("/api/_t/post").status_code == 200
    r = peer(probe_app, "192.168.1.9").post("/api/_t/post")
    assert r.status_code == 403 and r.json()["code"] == "ORIGIN_REJECTED"


def test_safe_methods_need_no_origin(probe_app: FastAPI) -> None:
    assert peer(probe_app, "192.168.1.9").get("/api/health").status_code == 200


# ---- require_profile / require_owner ---------------------------------------------------------
def test_setup_required_on_empty_database(probe_app: FastAPI, client: TestClient) -> None:
    r = client.get("/api/_t/profile")
    assert r.status_code == 409 and r.json()["code"] == "SETUP_REQUIRED"


def test_profile_required_without_cookie(probe_app: FastAPI, client: TestClient, member: ProfileRow) -> None:
    r = client.get("/api/_t/profile")
    assert r.status_code == 401 and r.json()["code"] == "PROFILE_REQUIRED"
    client.cookies.set(deps.SESSION_COOKIE, "not-a-real-token")
    assert client.get("/api/_t/profile").json()["code"] == "PROFILE_REQUIRED"


def test_session_without_profile_is_profile_required(
    probe_app: FastAPI, client: TestClient, conn: Any, member: ProfileRow
) -> None:
    client.cookies.set(deps.SESSION_COOKIE, factories.make_session(conn, None))
    assert client.get("/api/_t/profile").json()["code"] == "PROFILE_REQUIRED"


def test_member_session_passes_profile_route_and_is_denied_owner_route(
    probe_app: FastAPI,
    client: TestClient,
    member: ProfileRow,
    owner: ProfileRow,
    as_profile: Callable[..., str],
) -> None:
    as_profile(client, member)
    assert client.get("/api/_t/profile").json() == {"profile_id": member.id}
    r = client.get("/api/_t/owner")
    assert r.status_code == 403 and r.json()["code"] == "OWNER_REQUIRED"


def test_locked_owner_session_gets_pin_required_with_profile_id(
    probe_app: FastAPI, client: TestClient, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, owner, pin_verified_at=None)
    for path in ("/api/_t/profile", "/api/_t/owner", "/api/_t/current"):
        r = client.get(path)
        assert r.status_code == 401, path
        body = r.json()
        assert body["code"] == "PIN_REQUIRED" and body["profile_id"] == owner.id


def test_unlocked_owner_session_passes(
    probe_app: FastAPI, client: TestClient, owner: ProfileRow, as_owner: Callable[[TestClient], str]
) -> None:
    as_owner(client)
    assert client.get("/api/_t/profile").json() == {"profile_id": owner.id}
    assert client.get("/api/_t/owner").json() == {"owner_id": owner.id}


def test_owner_session_locks_after_idle_window(
    probe_app: FastAPI,
    client: TestClient,
    owner: ProfileRow,
    config: Any,
    as_owner: Callable[[TestClient], str],
) -> None:
    class Now:
        t = clock.now()

        def __call__(self):  # type: ignore[no-untyped-def]
            return self.t

    now = Now()
    probe_app.state.sessions = SessionStore(config.db_path, now=now)
    as_owner(client)
    assert client.get("/api/_t/owner").status_code == 200
    now.t += timedelta(seconds=defaults.OWNER_PIN_IDLE_S - 60)
    assert client.get("/api/_t/owner").status_code == 200  # activity inside the window renews it
    now.t += timedelta(seconds=defaults.OWNER_PIN_IDLE_S + 60)
    r = client.get("/api/_t/owner")
    assert r.status_code == 401 and r.json()["code"] == "PIN_REQUIRED" and r.json()["profile_id"] == owner.id
    assert client.get("/api/_t/profile").json()["code"] == "PIN_REQUIRED"  # and it stays locked


def test_memo_answered_request_opens_no_db_connection(
    probe_app: FastAPI,
    client: TestClient,
    member: ProfileRow,
    as_profile: Callable[..., str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import oneshelf.db.connection as connection

    as_profile(client, member)
    assert client.get("/api/_t/current").json() == {"profile_id": member.id}  # loads the session (connects)
    opened: list[object] = []
    real = connection.connect
    monkeypatch.setattr(connection, "connect", lambda p: (opened.append(p), real(p))[1])
    assert client.get("/api/_t/current").json() == {"profile_id": member.id}
    assert opened == []  # SessionStore memo hit: P-7
