"""FakeSourceHttp: implements HttpClientLike from recorded fixtures; no network, records calls (CONTRACT FILE).

Routes are keyed by (METHOD, exact URL incl. query). An unmatched request raises AssertionError naming the URL,
so a test can never silently hit the network. ``classes`` lets ``FakeCall.host_classes`` show which governor
classes a real SourceHttp would have charged. Header rules mirror SourceHttp (P-10).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from oneshelf.sources.base import FetchResult, HostClass, Priority, SourceError, Ticket
from oneshelf.sources.governor import Governor

ALLOWED_HEADERS = frozenset({"accept", "accept-language", "referer", "x-requested-with"})


def check_headers(headers: Mapping[str, str]) -> None:
    """Allowlist: Accept, Accept-Language, Referer, X-Requested-With. User-Agent, Cookie, Sec-* and client
    hints are never settable by an adapter (P-10); anything else is rejected as well."""
    for name in headers:
        if name.lower() not in ALLOWED_HEADERS:
            raise ValueError(f"header {name!r} is not allowed on source requests")


@dataclass(frozen=True)
class FakeResponse:
    body: bytes = b""
    path: Path | None = None
    status: int = 200
    media_type: str = "application/json"
    headers: Mapping[str, str] = field(default_factory=dict)

    def content(self) -> bytes:
        return self.path.read_bytes() if self.path is not None else self.body

    @classmethod
    def from_file(cls, path: Path, media_type: str = "application/json", status: int = 200) -> FakeResponse:
        return cls(path=path, media_type=media_type, status=status)

    @classmethod
    def json(cls, value: Any, status: int = 200) -> FakeResponse:
        return cls(body=json.dumps(value).encode(), status=status)


@dataclass(frozen=True)
class FakeCall:
    method: str
    url: str
    data: Mapping[str, str] | Any | None
    headers: Mapping[str, str]
    priority: Priority
    host_classes: tuple[str, ...]
    ticket: Ticket | None = None  # the Ticket object an adapter passed (None when it passed a bare Priority)


class FakeSourceHttp:
    def __init__(
        self,
        routes: Mapping[tuple[str, str], FakeResponse] | None = None,
        *,
        classes: Sequence[HostClass] = (),
    ) -> None:
        self.routes: dict[tuple[str, str], FakeResponse] = dict(routes or {})
        self._governor = Governor(classes)
        self.calls: list[FakeCall] = []
        self._failures: dict[str, SourceError | str] = {}
        self._transport_error: str | None = None
        self.warmed: list[str] = []

    # ---- setup -----------------------------------------------------------------------------
    def add(self, method: str, url: str, response: FakeResponse) -> None:
        self.routes[(method.upper(), url)] = response

    def fail(self, url: str, error: SourceError | str) -> None:
        """Every method on ``url`` fails. "tls" (or "connect"/"timeout"/"refused") sets last_transport_error() and raises
        SourceError("unavailable"), like a real transport failure."""
        self._failures[url] = error

    # ---- internals -------------------------------------------------------------------------
    def _record(
        self, method: str, url: str, data: Any, headers: Mapping[str, str], priority: Priority | Ticket
    ) -> None:
        check_headers(headers)
        prio = priority.priority if isinstance(priority, Ticket) else Priority(priority)
        classes = tuple(self._governor.classes_for(httpx.URL(url)))
        ticket = priority if isinstance(priority, Ticket) else None
        self.calls.append(FakeCall(method, url, data, dict(headers), prio, classes, ticket))

    def _lookup(self, method: str, url: str) -> FakeResponse:
        failure = self._failures.get(url)
        if failure is not None:
            if isinstance(failure, str):
                self._transport_error = failure
                raise SourceError("unavailable", f"transport failure: {failure}")
            raise failure
        resp = self.routes.get((method, url))
        if resp is None:
            raise AssertionError(f"FakeSourceHttp: no route for {method} {url}")
        self._transport_error = None
        if resp.status == 404 or resp.status == 410:
            raise SourceError("not_found", url)
        if resp.status == 429:
            retry = resp.headers.get("Retry-After")
            raise SourceError("rate_limited", url, retry_after=float(retry) if retry else None)
        if resp.status >= 400:
            raise SourceError("unavailable", f"HTTP {resp.status}")
        return resp

    # ---- HttpClientLike --------------------------------------------------------------------
    def get_json(self, url: str, *, priority: Priority | Ticket) -> Any:
        self._record("GET", url, None, {}, priority)
        try:
            return json.loads(self._lookup("GET", url).content())
        except ValueError as e:
            raise SourceError("parse_error", "invalid JSON") from e

    def get_text(
        self,
        url: str,
        *,
        priority: Priority | Ticket,
        accept: str,
        headers: Mapping[str, str] = {},  # noqa: B006
    ) -> str:
        self._record("GET", url, None, {"Accept": accept, **headers}, priority)
        return self._lookup("GET", url).content().decode("utf-8", errors="replace")

    def get_bytes(
        self,
        url: str,
        *,
        priority: Priority | Ticket,
        max_bytes: int,
        headers: Mapping[str, str] = {},  # noqa: B006
    ) -> FetchResult:
        self._record("GET", url, None, headers, priority)
        resp = self._lookup("GET", url)
        data = resp.content()
        if len(data) > max_bytes:
            raise SourceError("too_large", url)
        return FetchResult(data, resp.media_type, "HTTP/1.1", 0.0, resp.headers.get("X-Cache"))

    def post_form(
        self,
        url: str,
        data: Mapping[str, str],
        *,
        priority: Priority | Ticket,
        accept: str,
        headers: Mapping[str, str] = {},  # noqa: B006
        idempotent: bool = False,
    ) -> str:
        self._record("POST", url, dict(data), {"Accept": accept, **headers}, priority)
        return self._lookup("POST", url).content().decode("utf-8", errors="replace")

    def post_json(self, url: str, body: Any, *, priority: Priority | Ticket) -> None:
        self._record("POST", url, body, {}, priority)
        self._lookup("POST", url)

    def download(
        self,
        url: str,
        dest: Path,
        *,
        priority: Priority | Ticket,
        max_bytes: int,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> int:
        self._record("GET", url, None, {}, priority)
        data = self._lookup("GET", url).content()
        if len(data) > max_bytes:
            raise SourceError("too_large", url)
        half = len(data) // 2
        dest.write_bytes(data[:half])
        if on_progress is not None:
            on_progress(half, len(data))
        dest.write_bytes(data)
        if on_progress is not None:
            on_progress(len(data), len(data))
        return len(data)

    def last_transport_error(self) -> str | None:
        return self._transport_error

    def warm_robots(self, url: str) -> None:
        self.warmed.append(url)
