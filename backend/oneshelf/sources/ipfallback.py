"""A transport for one host that gets past an AAAA record which never answers.

The OS tries a host's addresses in turn, each with the whole connect timeout, so a dead IPv6 address costs that
timeout on every new connection. For a host with both families and IPv6 first, the first connection is therefore
made over IPv6 alone with a short timeout; if it does not connect, the same request goes over IPv4 alone and, when
that works, the choice is remembered. Only connect errors are retried: the request was never sent. Binding the
local address picks the family, so the URL, TLS checks and the egress policy are those of the normal path.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from typing import Any

import httpx

from oneshelf.settings import defaults

log = logging.getLogger(__name__)

_clock = time.monotonic
_CONNECT_FAILED = (httpx.ConnectError, httpx.ConnectTimeout)
_ANY_V6, _ANY_V4 = "::", "0.0.0.0"  # noqa: S104 (source address of an outgoing socket, not a listener)


class DualStackTransport(httpx.HTTPTransport):
    """The inherited pool is the normal path; ``_bound`` holds the one-family pools, created when first needed."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._kwargs = kwargs
        self._bound: dict[str, httpx.HTTPTransport] = {}
        self._route = "any"  # "any" (normal path) | "probe" (IPv6 untested) | "v6" | "v4"
        self._until = float("-inf")
        self._lock = threading.Lock()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        route = self._route_for(host)
        if route == "any":
            return super().handle_request(request)
        if route == "v4":
            return self._via(_ANY_V4, request)
        timeouts = request.extensions.get("timeout", {})
        if route == "probe":
            short = min(timeouts.get("connect") or float("inf"), defaults.HTTP_IPV6_CONNECT_TIMEOUT_S)
            request.extensions["timeout"] = {**timeouts, "connect": short}
        try:
            response = self._via(_ANY_V6, request)
        except _CONNECT_FAILED:
            request.extensions["timeout"] = timeouts
            response = self._via(_ANY_V4, request)  # if this fails too, its error is the request's
            self._prefer_ipv4(host)
            return response
        request.extensions["timeout"] = timeouts
        with self._lock:
            if self._route == "probe":
                self._route = "v6"
        return response

    def _route_for(self, host: str) -> str:
        with self._lock:  # one lookup per window, however many requests arrive together
            if _clock() < self._until:
                return self._route
            try:
                infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            except OSError:
                return "any"  # nothing learnt; the normal path reports the failure
            families = [info[0] for info in infos]
            dual_v6_first = families[:1] == [socket.AF_INET6] and socket.AF_INET in families
            self._route = "probe" if dual_v6_first else "any"
            self._until = _clock() + defaults.HTTP_IPV4_PREFER_S
            return self._route

    def _prefer_ipv4(self, host: str) -> None:
        with self._lock:
            if self._route == "v4":
                return
            self._route = "v4"
            self._until = _clock() + defaults.HTTP_IPV4_PREFER_S
        hours = defaults.HTTP_IPV4_PREFER_S / 3600
        log.info("%s: IPv6 did not connect; using IPv4 for %g h", host, hours)

    def _via(self, local_address: str, request: httpx.Request) -> httpx.Response:
        with self._lock:
            transport = self._bound.get(local_address)
            if transport is None:
                transport = httpx.HTTPTransport(local_address=local_address, **self._kwargs)
                self._bound[local_address] = transport
        return transport.handle_request(request)

    def close(self) -> None:
        for transport in self._bound.values():
            transport.close()
        super().close()
