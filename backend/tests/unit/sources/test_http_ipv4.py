"""IPv6 that never answers (a host whose AAAA is dead): detect it fast, remember it, use IPv4 (offline)."""

from __future__ import annotations

import logging
import socket
from pathlib import Path
from typing import Any

import httpx
import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources import ipfallback
from oneshelf.sources.base import HostClass, Priority, SourceError
from oneshelf.sources.http import ClientPool, HttpStack, build_http

I = Priority.INTERACTIVE  # noqa: E741
HOST = "dual.test"
URL = f"https://{HOST}/x"
V6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::1", 443, 0, 0))
V4 = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 443))


class Net:
    """Stands in for the wire: what each address family does, and every request that reached it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *infos: Any) -> None:
        self.infos = list(infos)
        self.fail: dict[str, type[httpx.TransportError]] = {}
        self.sent: list[tuple[str, str, float]] = []  # (family, path, connect timeout)
        self.lookups = 0
        self.now = 1000.0
        net = self

        def getaddrinfo(*a: object, **kw: object) -> list[Any]:
            net.lookups += 1
            return net.infos

        def handle(transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
            local = transport._pool._local_address  # type: ignore[attr-defined]
            family = {None: "any", "::": "v6", "0.0.0.0": "v4"}[local]  # noqa: S104
            net.sent.append((family, request.url.path, request.extensions["timeout"]["connect"]))
            if family in net.fail:
                raise net.fail[family](f"{family} failed", request=request)
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow:\n")
            return httpx.Response(200, text=family)

        monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
        monkeypatch.setattr(ipfallback, "_clock", lambda: net.now)


def stack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> HttpStack:
    classes = (HostClass("all", (HOST,), rate_per_s=1000.0, burst=1000, concurrency=2),)
    s = build_http("t", Config(data_dir=tmp_path), (HOST,), classes)
    monkeypatch.setattr(s.policy, "check_resolved", lambda host: None)
    s.http._sleep = lambda s: None
    return s


def get(s: HttpStack) -> str:
    return s.http.get_text(URL, priority=I, accept="*/*")


def test_ipv6_timeout_falls_back_to_ipv4_and_is_remembered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    net = Net(monkeypatch, V6, V4)
    net.fail["v6"] = httpx.ConnectTimeout
    s = stack(tmp_path, monkeypatch)
    with caplog.at_level(logging.INFO, logger=ipfallback.__name__):
        assert get(s) == "v4"
        assert get(s) == "v4"
        s.http.download(URL, tmp_path / "f", priority=I, max_bytes=100)
    normal = defaults.HTTP_CONNECT_TIMEOUT_S
    assert net.sent[0] == ("v6", "/robots.txt", defaults.HTTP_IPV6_CONNECT_TIMEOUT_S)
    assert net.sent[1:] == [("v4", p, normal) for p in ("/robots.txt", "/x", "/x", "/x")]
    assert net.lookups == 1
    assert (tmp_path / "f").read_text() == "v4"
    hours = defaults.HTTP_IPV4_PREFER_S // 3600
    assert [r.getMessage() for r in caplog.records] == [
        f"{HOST}: IPv6 did not connect; using IPv4 for {hours} h"
    ]
    s.close()


@pytest.mark.parametrize("infos", [(V4,), (V6,), (V4, V6)])
def test_single_family_or_ipv4_first_keeps_the_normal_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, infos: tuple[Any, ...]
) -> None:
    net = Net(monkeypatch, *infos)
    s = stack(tmp_path, monkeypatch)
    assert get(s) == "any"
    assert {(f, t) for f, _, t in net.sent} == {("any", defaults.HTTP_CONNECT_TIMEOUT_S)}
    assert net.lookups == 1


def test_healthy_ipv6_gets_the_normal_timeout_afterwards_and_can_still_fall_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    net = Net(monkeypatch, V6, V4)
    s = stack(tmp_path, monkeypatch)
    assert get(s) == "v6"
    assert [t for _, _, t in net.sent] == [
        defaults.HTTP_IPV6_CONNECT_TIMEOUT_S,
        defaults.HTTP_CONNECT_TIMEOUT_S,
    ]
    net.fail["v6"] = httpx.ConnectError
    assert get(s) == "v4"
    assert net.lookups == 1


def test_both_families_failing_raises_the_same_error_and_remembers_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    net = Net(monkeypatch, V6, V4)
    s = stack(tmp_path, monkeypatch)
    get(s)  # robots.txt is read while the host still answers
    net.fail = {"v6": httpx.ConnectTimeout, "v4": httpx.ConnectTimeout}
    with pytest.raises(SourceError) as e:
        get(s)
    assert (e.value.code, e.value.detail) == ("unavailable", "transport failure: timeout")
    assert s.http.last_transport_error() == "timeout"
    net.fail = {}
    assert get(s) == "v6"
    assert net.lookups == 1


def test_the_remembered_choice_expires(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    net = Net(monkeypatch, V6, V4)
    net.fail["v6"] = httpx.ConnectTimeout
    s = stack(tmp_path, monkeypatch)
    assert get(s) == "v4"
    net.fail = {}
    net.now += defaults.HTTP_IPV4_PREFER_S - 1
    assert get(s) == "v4"
    net.now += 2
    assert get(s) == "v6"
    assert net.lookups == 2


def test_an_environment_proxy_is_left_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.test:3128")
    pool = ClientPool(Config(data_dir=tmp_path, http_trust_env=True))
    client = pool.client_for(HOST, max_connections=1)
    assert not isinstance(client._transport, ipfallback.DualStackTransport)
    assert client._mounts  # httpx still routes through the proxy
    pool.close()
