"""Egress policy (ARCHITECTURE 7.2 step 1): https only, allowlisted hosts, public DNS answers only.

[API-SEC-005, API-SEC-008]. The DNS verdict is cached per host for ``DNS_CHECK_TTL_S`` so a pooled request costs
no lookup [PERF-NET-008]; failures are never cached.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

import httpx

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError
from oneshelf.sources.failover import NetworkFailure


def host_matches(patterns: Sequence[str], host: str) -> bool:
    """Exact host or ``*.suffix`` (the apex of a wildcard does not match)."""
    host = host.lower().rstrip(".")
    for p in patterns:
        p = p.lower()
        if p.startswith("*."):
            if host.endswith(p[1:]) and len(host) > len(p) - 1:
                return True
        elif host == p:
            return True
    return False


class EgressPolicy:
    def __init__(
        self,
        allowed_hosts: Sequence[str],
        *,
        resolver: Callable[..., Any] = socket.getaddrinfo,
        clock: Callable[[], float] = time.monotonic,
        dns_ttl_s: float = defaults.DNS_CHECK_TTL_S,
    ) -> None:
        self.allowed_hosts = tuple(allowed_hosts)
        self._resolver = resolver
        self._clock = clock
        self._ttl = dns_ttl_s
        self._ok_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def host_allowed(self, host: str) -> bool:
        return host_matches(self.allowed_hosts, host)

    def check_url(self, url: str) -> httpx.URL:
        try:
            u = httpx.URL(url)
        except (httpx.InvalidURL, ValueError) as e:
            raise SourceError("forbidden_host", "malformed URL") from e
        if u.scheme != "https":
            raise SourceError("forbidden_host", "https required")
        if u.userinfo:
            raise SourceError("forbidden_host", "userinfo in URL")
        host = u.host
        if not host:
            raise SourceError("forbidden_host", "no host")
        if u.port not in (None, 443):
            raise SourceError("forbidden_host", "only the default https port is allowed")
        try:
            ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            pass
        else:
            raise SourceError("forbidden_host", "IP literal")
        if not self.host_allowed(host):
            raise SourceError("forbidden_host", f"host not allowed: {host}")
        return u

    def check_resolved(self, host: str) -> None:
        now = self._clock()
        with self._lock:
            if self._ok_until.get(host, -1.0) > now:
                return
        try:
            infos = self._resolver(host, 443, type=socket.SOCK_STREAM)
        except OSError as e:
            raise NetworkFailure("unavailable", "DNS lookup failed") from e
        if not infos:
            raise NetworkFailure("unavailable", "DNS lookup returned nothing")
        for info in infos:
            addr = ipaddress.ip_address(info[4][0].split("%")[0])
            if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
                addr = addr.ipv4_mapped
            if not addr.is_global:
                raise SourceError("forbidden_host", "host resolves to a non-public address")
        with self._lock:
            self._ok_until[host] = now + self._ttl
