"""ClientPool + SourceHttp: the only network surface of an adapter (ARCHITECTURE 7.2, docs/plan/phase-1.md 4.4).

Every call passes, in order: egress policy -> DNS check (cached) -> robots (cached) -> governor slot -> pooled
client, with ``follow_redirects=False`` and manual redirects (every hop re-checked). Retries (network errors and
5xx, idempotent requests only) use full-jitter backoff and re-acquire a governor slot [API-REL-002, PERF-API-002].
One long-lived client per host [PERF-BACKEND-010, PERF-NET-003], HTTP/2 when the server offers it [API-PERF-006]. A host whose IPv6 address does not connect is reached over
IPv4 (``sources.ipfallback``).
"""

from __future__ import annotations

import ipaddress
import json
import random
import re
import socket
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.request import getproxies

import httpx
import socksio

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import FetchResult, Priority, SourceError, Ticket
from oneshelf.sources.failover import Failover, NetworkFailure, connection_failed, transport_class
from oneshelf.sources.governor import Governor
from oneshelf.sources.ipfallback import DualStackTransport
from oneshelf.sources.policy import EgressPolicy
from oneshelf.sources.robots import RobotsGate, RobotsRefused

_ALLOWED_HEADERS = frozenset({"accept", "accept-language", "referer", "x-requested-with"})
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_BACKOFF_BASE_S = 0.5
_BACKOFF_CAP_S = 8.0
_DEFAULT_RETRY_AFTER_S = 30.0
_MAX_RETRY_AFTER_S = 3600.0
_CHUNK = 64 * 1024
_CONTENT_RANGE = re.compile(r"bytes (\d+)-\d+/(\d+|\*)")
_CONTENT_RANGE_UNSAT = re.compile(r"bytes \*/(\d+)")


class _SocksTransport(httpx.HTTPTransport):
    """An interrupted SOCKS handshake escapes httpcore as a raw socksio error."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        try:
            return super().handle_request(request)
        except socksio.ProtocolError as exc:
            raise httpx.ProxyError("SOCKS proxy handshake failed") from exc


class ClientPool:
    """One long-lived httpx.Client per host, created lazily; thread-safe."""

    def __init__(
        self, config: Config, *, transport: httpx.BaseTransport | None = None, proxy: str | None = None
    ) -> None:
        self._proxy = proxy
        self._trust_env = config.http_trust_env and proxy is None
        self._transport = transport
        self._clients: dict[str, httpx.Client] = {}
        self._lock = threading.Lock()

    @property
    def uses_warp(self) -> bool:
        return self._proxy == defaults.NOORBOOK_WARP_PROXY

    def client_for(self, host: str, *, max_connections: int) -> httpx.Client:
        host = host.lower()
        with self._lock:
            c = self._clients.get(host)
            if c is None:
                kw: dict[str, Any] = {}
                if self._transport is not None:
                    kw["transport"] = self._transport
                else:
                    kw["http2"] = defaults.HTTP2_ENABLED
                    kw["limits"] = httpx.Limits(
                        max_connections=max_connections,
                        max_keepalive_connections=max_connections,
                        keepalive_expiry=defaults.HTTP_KEEPALIVE_EXPIRY_S,
                    )
                    kw["trust_env"] = self._trust_env
                    if self._proxy is not None:
                        kw["transport"] = _SocksTransport(proxy=self._proxy, **kw)
                    elif not (self._trust_env and set(getproxies()) - {"no"}):
                        kw = {"transport": DualStackTransport(**kw), "trust_env": self._trust_env}
                c = httpx.Client(
                    headers={"User-Agent": defaults.USER_AGENT},
                    timeout=httpx.Timeout(
                        connect=defaults.HTTP_CONNECT_TIMEOUT_S,
                        read=defaults.HTTP_READ_TIMEOUT_S,
                        write=defaults.HTTP_READ_TIMEOUT_S,
                        pool=defaults.HTTP_READ_TIMEOUT_S,
                    ),
                    follow_redirects=False,
                    cookies=None,
                    **kw,
                )
                self._clients[host] = c
            return c

    def tunnel_resolver(self, host: str, port: int, **_: object) -> list[tuple[object, ...]]:
        """getaddrinfo-compatible preflight inside the tunnel. SOCKS resolves the actual destination remotely too."""
        client = self.client_for("cloudflare-dns.com", max_connections=2)
        infos: list[tuple[object, ...]] = []
        try:
            for record, code, family in (("A", 1, socket.AF_INET), ("AAAA", 28, socket.AF_INET6)):
                response = client.get(
                    "https://cloudflare-dns.com/dns-query",
                    params={"name": host, "type": record},
                    headers={"Accept": "application/dns-json"},
                )
                response.raise_for_status()
                data = response.json()
                if data["Status"] != 0 or data.get("TC"):
                    raise ValueError("incomplete DNS response")
                for answer in data.get("Answer", []):
                    if answer["type"] == code:
                        address = str(ipaddress.ip_address(answer["data"]))
                        infos.append((family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port)))
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            raise NetworkFailure("unavailable", "Tunnel DNS lookup failed") from exc
        return infos

    def close(self) -> None:
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        for c in clients:
            c.close()


def _retry_after(resp: httpx.Response) -> float:
    raw = resp.headers.get("Retry-After")
    if raw:
        try:
            return min(max(float(raw), 0.0), _MAX_RETRY_AFTER_S)
        except ValueError:
            try:
                dt = parsedate_to_datetime(raw)
                return min(max(dt.timestamp() - time.time(), 0.0), _MAX_RETRY_AFTER_S)
            except (TypeError, ValueError):
                pass
    return _DEFAULT_RETRY_AFTER_S


def _parse_url(url: str, base: httpx.URL | None = None) -> httpx.URL:
    """The URL (a redirect target joined to ``base``); one that cannot be parsed is the site's bad data."""
    try:
        return httpx.URL(url) if base is None else base.join(url)
    except (httpx.InvalidURL, ValueError) as e:
        raise SourceError("parse_error", "invalid URL") from e


def _encoded(resp: httpx.Response) -> bool:
    """The body is compressed on the wire: Content-Length and byte ranges do not count the bytes we write."""
    return resp.headers.get("Content-Encoding", "").strip().lower() not in ("", "identity")


def _declared_length(resp: httpx.Response) -> int | None:
    """The size of the file being downloaded, when the server says it."""
    raw = resp.headers.get("Content-Length", "")
    return int(raw) if raw.isascii() and raw.isdigit() and not _encoded(resp) else None


@dataclass
class _Req:
    method: str
    url: httpx.URL
    headers: dict[str, str]
    content: bytes | None = None
    json_body: Any = None
    has_json: bool = False
    headers_fn: Callable[[], dict[str, str]] | None = None  # recomputed per attempt (resumable downloads)
    tracks_status: bool = True  # False for fire-and-forget telemetry: its failures never mark the source down


@dataclass(frozen=True)
class _Route:
    pool: ClientPool
    policy: EgressPolicy
    robots: RobotsGate


class SourceHttp:
    def __init__(
        self,
        *,
        source_id: str,
        pool: ClientPool,
        policy: EgressPolicy,
        robots: RobotsGate,
        governor: Governor,
        max_connections: int = 4,
        sleep: Callable[[float], None] = time.sleep,
        rng: Callable[[], float] = random.random,
        standby: _Route | None = None,
    ) -> None:
        self.source_id = source_id
        self._pool = pool
        self._policy = policy
        self._primary = _Route(pool, policy, robots)
        self._standby = standby
        self._auto = Failover(source_id) if standby else None
        self._governor = governor
        self._max_connections = max_connections
        self._sleep = sleep
        self._rng = rng
        self._transport_error: str | None = None
        self.warming: list[threading.Thread] = []  # background robots fetches (tests join them)

    # ---- helpers ---------------------------------------------------------------------------
    def _headers(self, accept: str | None, extra: Mapping[str, str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for name, value in extra.items():
            low = name.lower()
            if low not in _ALLOWED_HEADERS:
                raise ValueError(f"header {name!r} is not allowed on source requests")
            if low == "referer":
                try:
                    host = httpx.URL(value).host
                except (httpx.InvalidURL, ValueError) as e:
                    raise ValueError("invalid Referer") from e
                if not self._policy.host_allowed(host):
                    raise ValueError("Referer is not on this source's allowlist")
            out[name] = value
        if accept is not None and not any(k.lower() == "accept" for k in out):
            out["Accept"] = accept
        return out

    def last_transport_error(self) -> str | None:
        return self._transport_error

    def _route(self, warp: bool) -> _Route:
        return self._standby if warp and self._standby is not None else self._primary

    @property
    def using_warp(self) -> bool:
        return self._auto.warp if self._auto else self._pool.uses_warp

    @property
    def _robots(self) -> RobotsGate:
        """The current gate for the home-server robots diagnostics."""
        return self._route(self.using_warp).robots

    def warm_robots(self, url: str) -> None:
        """Fetch and cache the robots.txt governing ``url`` on a daemon thread at BACKGROUND priority.

        The fetch is charged to the host class exactly like any request (a Crawl-delay is never skipped); it only
        happens earlier, while the reader is still on the paper's page, so the first content request finds the
        file cached and waits for nothing but the delay itself. Failures are dropped: the real request repeats
        the check and reports the error."""

        def run() -> None:
            try:
                route = self._route(self.using_warp)
                checked = route.policy.check_url(url)
                route.robots.check(checked, Ticket(Priority.BACKGROUND))
            except Exception:  # noqa: BLE001, S110 (best effort; the request path re-checks and raises)
                pass

        t = threading.Thread(target=run, name=f"robots-warm-{self.source_id}", daemon=True)
        self.warming = [x for x in self.warming if x.is_alive()] + [t]
        t.start()

    # ---- core ------------------------------------------------------------------------------
    def _execute(
        self,
        req: _Req,
        ticket: Ticket,
        sink: Callable[[httpx.Response], Any],
        *,
        retry: bool,
    ) -> Any:
        def send(warp: bool) -> Any:
            return self._execute_on(self._route(warp), req, ticket, sink, retry=retry)

        if self._auto is not None and retry:
            return self._auto.run(send, ticket)
        # Non-idempotent POSTs follow the active route once, without probing or replay.
        return send(self.using_warp)

    def _execute_on(
        self, route: _Route, req: _Req, ticket: Ticket, sink: Callable[[httpx.Response], Any], *, retry: bool
    ) -> Any:
        attempts = defaults.HTTP_RETRY_ATTEMPTS if retry else 1
        last: SourceError | None = None
        for attempt in range(attempts):
            if attempt:
                cap = min(_BACKOFF_CAP_S, _BACKOFF_BASE_S * 2**attempt)
                self._sleep(max(0.01, self._rng() * cap))
            try:
                return self._attempt(route, req, ticket, sink)
            except _Retryable as r:
                last = r.error
        raise last if last is not None else SourceError("unavailable", "request failed")

    def _attempt(
        self, route: _Route, req: _Req, ticket: Ticket, sink: Callable[[httpx.Response], Any]
    ) -> Any:
        method, url, content = req.method, req.url, req.content
        has_json = req.has_json
        for _hop in range(defaults.HTTP_MAX_REDIRECTS + 1):
            checked = route.policy.check_url(str(url))
            route.policy.check_resolved(checked.host)
            try:
                route.robots.check(checked, ticket)
            except SourceError as e:
                if (
                    e.code == "unavailable" and req.tracks_status
                ):  # robots.txt unreachable: the site is, too (source status follows it)
                    self._transport_error = "refused" if isinstance(e, RobotsRefused) else "connect"
                raise
            client = route.pool.client_for(checked.host, max_connections=self._max_connections)
            with self._governor.slot(checked, ticket):
                try:
                    kwargs: dict[str, Any] = {"headers": req.headers_fn() if req.headers_fn else req.headers}
                    if has_json:
                        kwargs["json"] = req.json_body
                    elif content is not None:
                        kwargs["content"] = content
                    with client.stream(method, checked, **kwargs) as resp:
                        if req.tracks_status:
                            self._transport_error = None
                        status = resp.status_code
                        if status in _REDIRECTS and resp.headers.get("Location"):
                            nxt = _parse_url(resp.headers["Location"], checked)
                            if status == 303 and method != "GET":
                                method, content, has_json = "GET", None, False
                            url = nxt
                            continue
                        if status == 429:
                            wait = _retry_after(resp)
                            self._governor.cool_down(checked, wait)
                            raise SourceError("rate_limited", "upstream 429", retry_after=wait)
                        if status == 503:
                            wait = _retry_after(resp)
                            self._governor.cool_down(checked, wait)
                            raise SourceError("unavailable", "upstream 503", retry_after=wait)
                        if status in (404, 410):
                            raise SourceError("not_found", f"HTTP {status}")
                        if status >= 500:
                            raise _Retryable(SourceError("unavailable", f"HTTP {status}"))
                        if status == 416 and req.headers_fn is not None:
                            return sink(
                                resp
                            )  # a resumable download decides what an unsatisfiable range means
                        if status >= 400:
                            # Cloudflare's "are you human" page: reported as such, never answered (P-10)
                            check = resp.headers.get("cf-mitigated", "").strip().lower() == "challenge"
                            raise SourceError(
                                "unavailable", f"HTTP {status}", reason="visitor_check" if check else None
                            )
                        if status >= 300:
                            raise SourceError("parse_error", f"unexpected HTTP {status}")
                        return sink(resp)
                except httpx.DecodingError as e:  # a corrupt compressed body: the site did answer
                    raise _Retryable(SourceError("unavailable", "undecodable response body")) from e
                except RuntimeError as e:
                    if client.is_closed:  # the server is shutting down: not the site's fault, not retried
                        raise SourceError("unavailable", "shutting down") from e
                    raise
                except httpx.TransportError as e:
                    cls = transport_class(e)
                    if req.tracks_status:
                        self._transport_error = cls
                    if self._auto is not None and connection_failed(e):
                        raise NetworkFailure("unavailable", f"transport failure: {cls}") from e
                    err = SourceError("unavailable", f"transport failure: {cls}")
                    if cls == "tls":
                        raise err from e
                    raise _Retryable(err) from e
        raise SourceError("parse_error", "too many redirects")

    @staticmethod
    def _read_capped(resp: httpx.Response, max_bytes: int) -> bytes:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise SourceError("too_large", "response exceeds the size cap")
        buf = bytearray()
        for chunk in resp.iter_bytes(_CHUNK):
            buf += chunk
            if len(buf) > max_bytes:
                raise SourceError("too_large", "response exceeds the size cap")
        return bytes(buf)

    # ---- HttpClientLike --------------------------------------------------------------------
    def get_json(self, url: str, *, priority: Priority | Ticket) -> Any:
        text = self._text("GET", url, priority, "application/json", {}, None, retry=True)
        try:
            return json.loads(text)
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
        return self._text("GET", url, priority, accept, headers, None, retry=True)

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
        body = httpx.QueryParams(dict(data)).__str__().encode()
        hdrs = dict(headers)
        text = self._text("POST", url, priority, accept, hdrs, body, retry=idempotent, form=True)
        return text

    def _text(
        self,
        method: str,
        url: str,
        priority: Priority | Ticket,
        accept: str,
        headers: Mapping[str, str],
        body: bytes | None,
        *,
        retry: bool,
        form: bool = False,
    ) -> str:
        hdrs = self._headers(accept, headers)
        if form:
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        req = _Req(method, _parse_url(url), hdrs, content=body)
        raw = self._execute(
            req,
            Ticket.of(priority),
            lambda r: (self._read_capped(r, defaults.HTTP_MAX_JSON_BYTES), r.encoding),
            retry=retry,
        )
        data, enc = raw
        return data.decode(enc or "utf-8", errors="replace")

    def get_bytes(
        self,
        url: str,
        *,
        priority: Priority | Ticket,
        max_bytes: int,
        headers: Mapping[str, str] = {},  # noqa: B006
    ) -> FetchResult:
        req = _Req("GET", _parse_url(url), self._headers(None, headers))
        started = time.monotonic()

        def sink(r: httpx.Response) -> FetchResult:
            data = self._read_capped(r, max_bytes)
            media = r.headers.get("content-type", "application/octet-stream").split(";")[0].strip().lower()
            return FetchResult(
                data,
                media,
                r.http_version,
                (time.monotonic() - started) * 1000.0,
                r.headers.get("X-Cache"),
            )

        out: FetchResult = self._execute(req, Ticket.of(priority), sink, retry=True)
        return out

    def post_json(self, url: str, body: Any, *, priority: Priority | Ticket) -> None:
        req = _Req(
            "POST",
            _parse_url(url),
            self._headers("application/json", {}),
            json_body=body,
            has_json=True,
            tracks_status=False,  # only image reports POST; a report host outage is not the source's
        )
        self._execute(req, Ticket.of(priority), lambda r: self._read_capped(r, 64 * 1024), retry=False)

    def download(
        self,
        url: str,
        dest: Path,
        *,
        priority: Priority | Ticket,
        max_bytes: int,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> int:
        ticket = Ticket.of(priority)
        if ticket.preemptible:
            return self._download_resumable(url, dest, ticket, max_bytes, on_progress)
        # a reader's download starts from nothing and leaves nothing behind when it fails, but a dropped connection
        # carries on where it stopped: a 400 MB volume from a slow site takes many minutes
        sidecar = _sidecar(dest)
        dest.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        try:
            return self._download_resumable(url, dest, ticket, max_bytes, on_progress)
        except BaseException:
            dest.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            raise

    def _download_resumable(
        self,
        url: str,
        dest: Path,
        ticket: Ticket,
        max_bytes: int,
        on_progress: Callable[[int, int | None], None] | None,
    ) -> int:
        """Preemptible BACKGROUND download (plan 4.4), and the retries inside a reader's download. A partial ``dest``
        plus its ``.validator`` sidecar (a strong ETag or Last-Modified) resumes with ``Range`` + ``If-Range``; ``206``
        appends, ``200`` restarts, no validator means no ``Range`` at all. Between chunks a preemptible download yields
        to a better waiter on its host class."""
        sidecar = _sidecar(dest)
        chunk = defaults.DOWNLOAD_CHUNK_BYTES

        def resume_point() -> tuple[int, str | None]:
            if not (dest.exists() and sidecar.exists()):
                return 0, None
            validator = sidecar.read_text().strip()
            size = dest.stat().st_size
            return (size, validator) if size > 0 and validator else (0, None)

        def headers() -> dict[str, str]:
            out = self._headers(None, {})
            offset, validator = resume_point()
            if offset and validator:  # Range/If-Range are protocol headers, not adapter-settable ones
                out["Range"] = f"bytes={offset}-"
                out["If-Range"] = validator
            return out

        req = _Req("GET", _parse_url(url), self._headers(None, {}), headers_fn=headers)

        def strong_validator(r: httpx.Response) -> str | None:
            etag = r.headers.get("ETag")
            if etag and not etag.startswith("W/"):
                return etag
            return _strong_last_modified(r)

        def sink(r: httpx.Response) -> int:
            offset, _ = resume_point()
            if r.status_code == 416:
                # RFC 9110 §14.4: the Range start is at or past the end. ``bytes */N`` with N == what we hold means
                # the file is complete; anything else means the partial is useless: restart without Range.
                m416 = _CONTENT_RANGE_UNSAT.fullmatch(r.headers.get("Content-Range", ""))
                if offset and m416 is not None and int(m416.group(1)) == offset:
                    return offset
                dest.unlink(missing_ok=True)
                sidecar.unlink(missing_ok=True)
                raise _Retryable(SourceError("unavailable", "range not satisfiable; restarting"))
            # a compressed body cannot be resumed: ranges count its bytes on the wire, the file holds decoded ones
            validator = None if _encoded(r) else strong_validator(r)
            body_len = _declared_length(r)
            if r.status_code == 206 and offset:
                m = _CONTENT_RANGE.fullmatch(r.headers.get("Content-Range", ""))
                if m is None or int(m.group(1)) != offset or _encoded(r):
                    dest.unlink(missing_ok=True)
                    sidecar.unlink(missing_ok=True)
                    raise SourceError("unavailable", "server answered a different range")
                mode, base = "ab", offset
                total = int(m.group(2)) if m.group(2) != "*" else (offset + body_len if body_len else None)
            else:  # 200 (or a first download): the whole file from byte 0
                mode, base = "wb", 0
                total = body_len
            if total is not None and total > max_bytes:
                raise SourceError("too_large", "download exceeds the size cap")
            if validator:
                sidecar.write_text(validator)
            else:
                sidecar.unlink(missing_ok=True)  # nothing to resume against
            written = base
            url_checked = r.request.url
            with dest.open(mode) as f:
                for part in r.iter_bytes(chunk):
                    written += len(part)
                    if written > max_bytes:
                        raise SourceError("too_large", "download exceeds the size cap")
                    f.write(part)
                    if on_progress is not None:
                        on_progress(written, total)
                    if total is not None and written >= total:
                        continue  # the body is complete: never yield with the whole file on disk (S1)
                    if ticket.aborted:
                        raise SourceError("preempted", "stopped by the owner of the request")
                    if ticket.preemptible and self._governor.better_waiting(url_checked, ticket):
                        raise SourceError("preempted", "yielded to a better waiter")
            return written

        try:
            n: int = self._execute(req, ticket, sink, retry=True)
        except SourceError as e:
            keep = e.code in ("preempted", "unavailable", "rate_limited") and sidecar.exists()
            if not keep:
                dest.unlink(missing_ok=True)
                sidecar.unlink(missing_ok=True)
            raise
        except BaseException:
            dest.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            raise
        sidecar.unlink(missing_ok=True)
        return n


def _sidecar(dest: Path) -> Path:
    return dest.with_name(dest.name + ".validator")


def _strong_last_modified(r: httpx.Response) -> str | None:
    """``Last-Modified`` is a strong validator only when it is at least 1 s older than ``Date`` (RFC 9110 §13.1.5);
    a missing or unparsable ``Date`` means we cannot tell, so we do not resume against it."""
    lm, date = r.headers.get("Last-Modified"), r.headers.get("Date")
    if not lm or not date:
        return None
    try:
        gap = parsedate_to_datetime(date) - parsedate_to_datetime(lm)
    except (TypeError, ValueError):
        return None
    return lm if gap.total_seconds() >= 1 else None


class _Retryable(Exception):
    def __init__(self, error: SourceError) -> None:
        super().__init__(str(error))
        self.error = error


@dataclass
class HttpStack:
    """What an adapter owns for the real network: SourceHttp plus the pieces ``close()`` must release."""

    http: SourceHttp
    pool: ClientPool
    governor: Governor
    robots: RobotsGate
    policy: EgressPolicy
    standby: _Route | None = None

    def close(self) -> None:
        self.pool.close()
        if self.standby is not None:
            self.standby.pool.close()


def build_http(
    source_id: str,
    config: Config,
    allowed_hosts: tuple[str, ...],
    host_classes: tuple[Any, ...],
    *,
    transport: httpx.BaseTransport | None = None,
) -> HttpStack:
    """The standard stack for one adapter (policy -> robots -> governor -> pooled client), built from its
    ``host_classes``. Adapters call this once; ``HttpStack.close()`` releases the connections."""
    forced = (source_id == "noorbook" and config.noorbook_warp) or source_id in config.warp_sources
    vpn = source_id == "noorbook" and config.noorbook_vpn
    auto = config.warp_auto and not (vpn or forced)
    governor = Governor(host_classes)
    most = max((c.concurrency for c in host_classes), default=2)

    def route(proxy: str | None) -> _Route:
        # Independent clients, DNS checks and robots caches. Both routes charge the same rate limit.
        pool = ClientPool(config, transport=transport, proxy=proxy)
        policy = (
            EgressPolicy(allowed_hosts, resolver=pool.tunnel_resolver)
            if proxy
            else EgressPolicy(allowed_hosts)
        )
        robots = RobotsGate(
            pool,
            ua_token=defaults.ROBOTS_UA_TOKEN,
            ttl_s=defaults.ROBOTS_TTL_S,
            governor=governor,
            policy=policy,
            max_connections=most,
            failover=auto,
        )
        return _Route(pool, policy, robots)

    # A dedicated VPN has no direct or WARP fallback, even if both overlays are enabled.
    proxy = defaults.NOORBOOK_WARP_PROXY if forced else None
    primary = route(defaults.NOORBOOK_VPN_PROXY if vpn else proxy)
    standby = route(defaults.NOORBOOK_WARP_PROXY) if auto else None
    http = SourceHttp(
        source_id=source_id,
        pool=primary.pool,
        policy=primary.policy,
        robots=primary.robots,
        governor=governor,
        max_connections=most,
        standby=standby,
    )
    return HttpStack(http, primary.pool, governor, primary.robots, primary.policy, standby)
