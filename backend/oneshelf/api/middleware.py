"""Network guards (ARCHITECTURE 4.3): TrustedNetwork, HostGuard, OriginCheck. Pure ASGI; peer address comes from
the ASGI ``client`` only; X-Forwarded-For is ignored in phase 1."""

from __future__ import annotations

import gzip
import ipaddress
from collections.abc import Sequence
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

from oneshelf.core.errors import problem_response

_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def peer_ip(scope: Scope) -> IPv4Address | IPv6Address | None:
    client = scope.get("client")
    if not client:
        return None
    try:
        ip = ipaddress.ip_address(client[0])
    except ValueError:
        return None
    if isinstance(ip, IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _header(scope: Scope, name: bytes) -> str | None:
    for k, v in scope.get("headers", ()):
        if k == name:
            return str(v.decode("latin-1"))
    return None


class _Guard:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        response = self.check(scope)
        if response is not None:
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def check(self, scope: Scope) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError


class TrustedNetwork(_Guard):
    def __init__(self, app: ASGIApp, networks: Sequence[IPv4Network | IPv6Network]) -> None:
        super().__init__(app)
        self.networks = tuple(networks)

    def check(self, scope: Scope) -> Any:
        ip = peer_ip(scope)
        if ip is not None and any(ip in n for n in self.networks if n.version == ip.version):
            return None
        return problem_response(403, "NETWORK_NOT_TRUSTED", "this address is not allowed to use the server")


class HostGuard(_Guard):
    """Host must be an IP literal, localhost, or listed in allowed_hosts (DNS rebinding defence)."""

    def __init__(self, app: ASGIApp, allowed_hosts: Sequence[str] = ()) -> None:
        super().__init__(app)
        self.allowed = frozenset(h.lower() for h in allowed_hosts)

    def check(self, scope: Scope) -> Any:
        host = _header(scope, b"host")
        if host is not None and self._ok(host.strip().lower()):
            return None
        return problem_response(421, "HOST_NOT_ALLOWED", "this host name is not allowed")

    def _ok(self, host: str) -> bool:
        if host.startswith("["):  # [v6]:port
            name = host[1 : host.find("]")] if "]" in host else ""
        else:
            name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        if not name:
            return False
        if name == "localhost" or name in self.allowed or host in self.allowed:
            return True
        try:
            ipaddress.ip_address(name)
        except ValueError:
            return False
        return True


class OriginCheck(_Guard):
    """POST/PUT/PATCH/DELETE need an Origin equal to the request origin, or Sec-Fetch-Site: same-origin.
    Requests carrying neither are accepted only from loopback (CLI, tests)."""

    def check(self, scope: Scope) -> Any:
        if scope["method"] not in _UNSAFE:
            return None
        origin = _header(scope, b"origin")
        host = _header(scope, b"host")
        if origin is not None:
            if host is not None and origin.lower() == f"{scope.get('scheme', 'http')}://{host}".lower():
                return None
            return problem_response(403, "ORIGIN_REJECTED", "cross-origin request refused")
        if (_header(scope, b"sec-fetch-site") or "").lower() == "same-origin":
            return None
        ip = peer_ip(scope)
        if ip is not None and ip.is_loopback:
            return None
        return problem_response(403, "ORIGIN_REJECTED", "cross-origin request refused")


_GZIP_MIN_BYTES = 4096
_GZIP_LEVEL = 3  # about a fifth of the size for under a millisecond


class CompressJson:
    """gzip for complete JSON answers of 4 KiB and more (a long chapter list is 80-90 % smaller on the Wi-Fi).
    Pictures are already compressed and streamed answers (events, multi-source search) must not be held back:
    anything that is not one whole JSON body passes through untouched."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or "gzip" not in (_header(scope, b"accept-encoding") or "").lower():
            await self.app(scope, receive, send)
            return
        start: dict[str, Any] | None = None

        async def compressing(message: Any) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                headers = message.get("headers", [])
                plain_json = any(
                    k.lower() == b"content-type" and v.startswith(b"application/json") for k, v in headers
                ) and not any(k.lower() == b"content-encoding" for k, _ in headers)
                if plain_json:
                    start = message  # held until the body shows whether it is worth it
                    return
            elif start is not None and message["type"] == "http.response.body":
                head, start = start, None
                body = message.get("body", b"")
                if not message.get("more_body", False) and len(body) >= _GZIP_MIN_BYTES:
                    body = gzip.compress(body, _GZIP_LEVEL, mtime=0)
                    head["headers"] = [
                        (k, v) for k, v in head["headers"] if k.lower() != b"content-length"
                    ] + [
                        (b"content-length", str(len(body)).encode()),
                        (b"content-encoding", b"gzip"),
                        (b"vary", b"accept-encoding"),
                    ]
                    message = {**message, "body": body}
                await send(head)
            await send(message)

        await self.app(scope, receive, compressing)
