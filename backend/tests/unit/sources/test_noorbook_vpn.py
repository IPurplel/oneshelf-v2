"""The dedicated WireGuard route is private to Noor Book, even with WARP enabled."""

import socket
from unittest.mock import Mock, patch

import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError
from oneshelf.sources.http import build_http
from oneshelf.sources.noorbook import NoorBookAdapter


@pytest.mark.parametrize("warp", ["0", "1"])
def test_vpn_exclusive_to_noorbook(warp: str) -> None:
    cfg = Config.from_env(
        {
            "ONESHELF_NOORBOOK_VPN": "1",
            "ONESHELF_WARP_AUTO": warp,
            "ONESHELF_NOORBOOK_WARP": warp,
            "ONESHELF_HTTP_TRUST_ENV": "1",
        }
    )
    stack = build_http("noorbook", cfg, defaults.NOORBOOK_HOSTS, ())
    other = build_http("3asq", cfg, defaults.THREEASQ_HOSTS, ())
    try:
        assert stack.standby is None
        assert not stack.http.using_warp
        with patch("httpx.Client") as client, patch("oneshelf.sources.http._SocksTransport") as transport:
            other.pool.client_for(defaults.THREEASQ_HOSTS[0], max_connections=2)
            transport.assert_not_called()
            assert client.call_args.kwargs["trust_env"]
            if warp == "1":
                assert other.standby is not None
                other.standby.pool.client_for("cloudflare-dns.com", max_connections=2)
                assert transport.call_args.kwargs["proxy"] == "socks5h://127.0.0.1:41080"
            for host in ("cloudflare-dns.com", "www.noor-book.com", "files.noor-book.test"):
                stack.pool.client_for(host, max_connections=2)
                assert transport.call_args.kwargs["proxy"] == "socks5h://127.0.0.1:41081"
                assert not client.call_args.kwargs["trust_env"]
    finally:
        stack.close()
        other.close()


def test_no_vpn_means_no_direct_dns_or_warp_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    connect = Mock(side_effect=ConnectionRefusedError)
    monkeypatch.setattr(socket, "create_connection", connect)
    monkeypatch.setattr(socket, "getaddrinfo", Mock(side_effect=AssertionError("direct DNS")))
    cfg = Config.from_env({"ONESHELF_NOORBOOK_VPN": "1", "ONESHELF_WARP_AUTO": "1"})
    adapter = NoorBookAdapter()
    adapter.bind_stack(build_http("noorbook", cfg, defaults.NOORBOOK_HOSTS, adapter.host_classes))
    try:
        with pytest.raises(SourceError, match="unavailable"):
            adapter.search("test", 1, languages=["ar"])
        connect.assert_called_once()
        assert connect.call_args.args[0] == ("127.0.0.1", 41081)
    finally:
        adapter.close()
