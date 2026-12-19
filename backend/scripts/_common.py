"""Shared helpers for the ops scripts (smoke, bench_open, soak_rss). Stdlib + httpx only; no PIN is ever printed."""

from __future__ import annotations

import contextlib
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

import httpx


def median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    if n == 0:
        raise ValueError("no values")
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile."""
    s = sorted(values)
    if not s:
        raise ValueError("no values")
    rank = max(1, -(-len(s) * pct // 100))
    return s[int(rank) - 1]


def random_pin(digits: int | None = None) -> str:
    n = digits or 4 + secrets.randbelow(5)
    return "".join(str(secrets.randbelow(10)) for _ in range(n))


@dataclass
class Verdict:
    ok: bool = True
    reasons: list[str] = field(default_factory=list)

    def fail(self, reason: str) -> None:
        self.ok = False
        self.reasons.append(reason)


class ApiError(Exception):
    def __init__(self, status: int, code: str | None, where: str) -> None:
        super().__init__(f"{where}: HTTP {status} {code or ''}".strip())
        self.status = status
        self.code = code


class Api:
    """One 'device': a cookie jar plus an Origin header equal to the server's own origin (OriginCheck)."""

    def __init__(self, base: str, *, timeout: float = 60.0) -> None:
        self.base = base.rstrip("/")
        self.client = httpx.Client(
            base_url=self.base,
            timeout=timeout,
            headers={"Origin": self.base, "User-Agent": "oneshelf-ops-script/1"},
        )

    def close(self) -> None:
        self.client.close()

    def request(
        self, method: str, path: str, *, ok: tuple[int, ...] = (200, 201, 202, 204), **kw: Any
    ) -> httpx.Response:
        r = self.client.request(method, f"/api{path}", **kw)
        if r.status_code not in ok:
            code = None
            with contextlib.suppress(ValueError):
                code = r.json().get("code")
            raise ApiError(r.status_code, code, f"{method} {path}")
        return r

    def json(self, method: str, path: str, **kw: Any) -> Any:
        return self.request(method, path, **kw).json()

    def timed(self, path: str, **kw: Any) -> tuple[httpx.Response, float]:
        """GET to the last byte; returns (response, wall seconds)."""
        t0 = time.perf_counter()
        r = self.request("GET", path, **kw)
        _ = r.content
        return r, time.perf_counter() - t0
