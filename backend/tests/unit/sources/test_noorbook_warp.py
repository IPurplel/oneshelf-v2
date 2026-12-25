"""Offline checks for Noor Book's isolated VPN route, including the preflight DNS check."""

import socket
from unittest.mock import Mock, patch

import httpx
import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError
from oneshelf.sources.http import build_http
from oneshelf.sources.noorbook import ORIGIN, NoorBookAdapter
from tests.unit.sources._http_helpers import robots_ok

FILE_HOST = "files.noor-book.test"


@pytest.mark.parametrize(("enabled", "source"), [(True, "noorbook"), (False, "noorbook"), (True, "3asq")])
def test_only_noorbook_uses_warp(enabled: bool, source: str) -> None:
    config = Config.from_env({"ONESHELF_NOORBOOK_WARP": str(enabled), "ONESHELF_HTTP_TRUST_ENV": "1"})
    hosts = defaults.NOORBOOK_HOSTS + (FILE_HOST,) if source == "noorbook" else defaults.THREEASQ_HOSTS
    stack = build_http(source, config, hosts, ())
    with patch("httpx.Client") as client, patch("oneshelf.sources.http._SocksTransport") as transport:
        for host in hosts:
            stack.pool.client_for(host, max_connections=2)
            options = client.call_args.kwargs
            if enabled and source == "noorbook":
                assert options["transport"] is transport.return_value
                assert transport.call_args.kwargs["proxy"] == "socks5h://127.0.0.1:41080"
                assert not options["trust_env"]
            else:
                transport.assert_not_called()
                assert options["trust_env"]
    stack.close()


@pytest.mark.parametrize("refused", [True, False])
def test_down_tunnel_never_connects_directly(monkeypatch: pytest.MonkeyPatch, refused: bool) -> None:
    sock = Mock()
    sock.send.side_effect = len
    sock.recv.return_value = b""  # relay accepted the socket but the daemon is restarting
    connect = Mock(return_value=sock, side_effect=ConnectionRefusedError if refused else None)
    monkeypatch.setattr(socket, "create_connection", connect)
    config = Config.from_env({"ONESHELF_NOORBOOK_WARP": "1"})
    adapter = NoorBookAdapter()
    adapter.bind_stack(build_http("noorbook", config, defaults.NOORBOOK_HOSTS, adapter.host_classes))
    try:
        with pytest.raises(SourceError, match="unavailable"):
            adapter.search("test", 1, languages=["ar"])
        connect.assert_called_once()
        assert connect.call_args.args[0] == ("127.0.0.1", 41080)
    finally:
        adapter.close()


@pytest.mark.parametrize("private", [True, False])
def test_warp_dns_check_and_robots_still_guard_redirects(private: bool) -> None:
    requests = []

    def handle(req: httpx.Request) -> httpx.Response:
        requests.append(req.url)
        if req.url.host == "cloudflare-dns.com":
            assert req.url.params["name"] == "www.noor-book.com"
            ipv6 = req.url.params["type"] == "AAAA"
            ip = ("::1" if private else "2606:4700:4700::1111") if ipv6 else "1.1.1.1"
            return httpx.Response(
                200, json={"Status": 0, "Answer": [{"type": 28 if ipv6 else 1, "data": ip}]}
            )
        if req.url.path == "/robots.txt":
            return robots_ok()
        return httpx.Response(302, headers={"Location": "https://outside.test/book"})

    cfg = Config.from_env({"ONESHELF_NOORBOOK_WARP": "on"})
    stack = build_http(
        "noorbook",
        cfg,
        defaults.NOORBOOK_HOSTS,
        NoorBookAdapter().host_classes,
        transport=httpx.MockTransport(handle),
    )
    try:
        with pytest.raises(SourceError) as error:
            stack.http.get_text(ORIGIN + "/", priority=Priority.INTERACTIVE, accept="text/html")
        assert error.value.code == "forbidden_host"
        assert [u.path for u in requests] == ["/dns-query", "/dns-query"] + (
            [] if private else ["/robots.txt", "/"]
        )
    finally:
        stack.close()
