"""Shared-transport and adapter faults found while reading every source adapter (2026-12-23)."""

from __future__ import annotations

import gzip
import importlib
from pathlib import Path
from typing import Any

import httpx
import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, HostClass, Priority, SourceError, Ticket
from oneshelf.sources.governor import Governor
from oneshelf.sources.http import build_http
from tests.unit.sources._http_helpers import FakeClock, Rig, robots_ok, routes
from tests.unit.sources.test_http_resume import BODY, CHUNK, ETAG, Server
from tests.unit.sources.test_http_resume import Rig as ResumeRig

T = Ticket(Priority.INTERACTIVE)
HOST = "https://api.mangadex.org"


# ---- connections --------------------------------------------------------------------------------
def test_reading_robots_first_does_not_cap_a_host_at_two_connections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    classes = (HostClass("all", ("a.test",), rate_per_s=10.0, burst=10, concurrency=6),)
    stack = build_http("t", Config(data_dir=tmp_path), ("a.test",), classes)
    try:
        monkeypatch.setattr(stack.policy, "check_resolved", lambda host: None)
        monkeypatch.setattr(stack.robots, "_get", lambda client, url: robots_ok())
        stack.robots.check(
            httpx.URL("https://a.test/x"), T
        )  # robots.txt is always the first request to a host
        client = stack.pool.client_for("a.test", max_connections=6)
        assert client._transport._pool._max_connections == 6  # type: ignore[attr-defined]
    finally:
        stack.close()


# ---- answers that break httpx itself ------------------------------------------------------------
def test_a_corrupt_compressed_body_is_a_source_error(tmp_path: Path) -> None:
    def broken(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"this is not gzip")
        )

    r = Rig(tmp_path, routes({"/x": broken}))
    with pytest.raises(SourceError) as e:
        r.http.get_text(f"{HOST}/x", priority=T, accept="*/*")
    assert e.value.code == "unavailable"
    assert r.http.last_transport_error() is None  # the site answered: it is not down


def test_an_invalid_url_is_a_source_error(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({}))
    for call in (
        lambda: r.http.get_text("https://a.test:port/x", priority=T, accept="*/*"),
        lambda: r.http.get_bytes("https://a.test:port/x", priority=T, max_bytes=10),
        lambda: r.http.download("https://a.test:port/x", tmp_path / "f", priority=T, max_bytes=10),
    ):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "parse_error"


def test_an_invalid_redirect_target_is_a_source_error(tmp_path: Path) -> None:
    r = Rig(tmp_path, routes({"/x": httpx.Response(302, headers={"Location": "https://a.test:port/y"})}))
    with pytest.raises(SourceError) as e:
        r.http.get_text(f"{HOST}/x", priority=T, accept="*/*")
    assert e.value.code == "unavailable"


# ---- encoded downloads --------------------------------------------------------------------------
class _Gzipped(Server):
    """Compresses the whole file on the wire; Content-Length and ranges then count compressed bytes."""

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return super().__call__(req)
        self.requests.append(req)
        wire = gzip.compress(BODY)
        return httpx.Response(
            200,
            headers={"content-encoding": "gzip", "content-length": str(len(wire)), "ETag": ETAG},
            stream=httpx.ByteStream(wire),
        )


def test_a_compressed_download_is_never_resumed_by_decoded_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = ResumeRig(tmp_path, _Gzipped(), monkeypatch)
    totals: list[int | None] = []

    def stop(written: int, total: int | None) -> None:
        totals.append(total)

    ticket = Ticket(Priority.BACKGROUND, preemptible=True, should_abort=lambda: len(totals) >= 3)
    with pytest.raises(SourceError) as e:
        rig.http.download(
            "https://files.test/big.epub", rig.dest, priority=ticket, max_bytes=10**7, on_progress=stop
        )
    assert e.value.code == "preempted"
    assert set(totals) == {None}  # the compressed length says nothing about the file's size
    assert not rig.dest.exists() and not rig.sidecar.exists()  # a partial that no Range could continue


def test_a_plain_download_of_a_compressed_body_reports_no_false_total(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = ResumeRig(tmp_path, _Gzipped(), monkeypatch)
    totals: list[int | None] = []
    n = rig.http.download(
        "https://files.test/big.epub",
        rig.dest,
        priority=T,
        max_bytes=10**7,
        on_progress=lambda w, t: totals.append(t),
    )
    assert n == len(BODY) == CHUNK * 40 and set(totals) == {None}


# ---- robots.txt ---------------------------------------------------------------------------------
@pytest.mark.parametrize("answer", ["503", "down"])
def test_a_failed_robots_refresh_keeps_the_rules_already_read(tmp_path: Path, answer: str) -> None:
    # RFC 9309 2.4: a cached copy may be used past 24 h when the file is unreachable
    state = {"up": True}

    def robots(req: httpx.Request) -> httpx.Response:
        if state["up"]:
            return robots_ok("User-agent: *\nDisallow: /private/\n")
        if answer == "503":
            return httpx.Response(503)
        raise httpx.ConnectError("no route", request=req)

    r = Rig(tmp_path, routes({"/robots.txt": robots}))
    ok, private = httpx.URL(f"{HOST}/x"), httpx.URL(f"{HOST}/private/x")
    r.robots.check(ok, T)
    state["up"] = False
    r.clock.t += defaults.ROBOTS_TTL_S + 1
    r.robots.check(ok, T)
    with pytest.raises(SourceError) as e:
        r.robots.check(private, T)
    assert e.value.code == "robots_disallowed"
    asked = len(r.requests)
    r.robots.check(ok, T)
    assert len(r.requests) == asked  # not asked again at once ...
    r.clock.t += defaults.ROBOTS_UNREACHABLE_RETRY_S + 1
    r.robots.check(ok, T)
    assert len(r.requests) == asked + 1  # ... but soon


@pytest.mark.parametrize("media", ["", "application/octet-stream", "text/html"])
def test_a_robots_file_with_a_wrong_media_type_is_still_obeyed(tmp_path: Path, media: str) -> None:
    body = b"# rules\r\nUser-Agent : *\r\nDisallow: /private/\r\n"
    headers = {"content-type": media} if media else {}
    r = Rig(tmp_path, routes({"/robots.txt": httpx.Response(200, content=body, headers=headers)}))
    with pytest.raises(SourceError) as e:
        r.robots.check(httpx.URL(f"{HOST}/private/x"), T)
    assert e.value.code == "robots_disallowed"
    r.robots.check(httpx.URL(f"{HOST}/x"), T)


def test_an_html_page_that_quotes_a_robots_file_is_not_one(tmp_path: Path) -> None:
    body = "<!doctype html><html><body><pre>\nUser-agent: *\nDisallow: /\n</pre></body></html>"
    page = httpx.Response(200, text=body, headers={"content-type": "text/html"})
    Rig(tmp_path, routes({"/robots.txt": page})).robots.check(httpx.URL(f"{HOST}/x"), T)


# ---- cooldown -----------------------------------------------------------------------------------
def test_a_reader_is_told_at_once_about_a_cooldown_longer_than_the_wait() -> None:
    clock = FakeClock()
    g = Governor(
        (HostClass("all", ("a.test",), rate_per_s=10.0, burst=10, concurrency=2),),
        clock=clock,
        sleep=clock.sleep,
    )
    url = httpx.URL("https://a.test/x")
    g.cool_down(url, 600)
    with pytest.raises(SourceError) as e, g.slot(url, Ticket(Priority.VIEW)):
        pass
    assert e.value.code == "rate_limited" and e.value.retry_after == pytest.approx(600)
    assert clock.sleeps == []
    clock.t += 595
    with g.slot(url, Ticket(Priority.VIEW)):  # a short rest is still waited out
        pass
    assert sum(clock.sleeps) == pytest.approx(5)


# ---- partial files ------------------------------------------------------------------------------
def _ready(name: str, tmp_path: Path) -> tuple[Any, Any, FileRef]:
    m = importlib.import_module(f"tests.unit.sources.test_{name}")
    if name in ("safahat", "noorbook"):
        return m._ready(tmp_path) if name == "safahat" else m._ready()  # type: ignore[no-any-return]
    if name == "openiti":
        ad, http = m.built(tmp_path)
        return ad, http, FileRef(m.MAJLIS_URL, "epub")
    if name == "ebookslibres":
        ad, http = m.built(tmp_path)
        return ad, http, FileRef(m.EPUB, "epub")
    if name == "fadedpage":
        ad, http = m.make(tmp_path)
        return ad, http, FileRef(m.EPUB, "epub")
    if name == "aco":
        a, http = m.make({**m.id_routes()})
        return a, http, FileRef(m.LO, "pdf")
    if name == "archive":
        a, http = m.make({})
        return a, http, FileRef(m.PDF_URL, "pdf")
    if name == "dadd":
        a, http = m.make({})
        return a, http, FileRef(m.pdf_url(1, 2, "arabic"), "pdf")
    if name == "islamhouse":
        a, http = m.make({})
        return a, http, FileRef(m.PDF, "pdf")
    a, http = m.make()
    return a, http, FileRef(m.PDF, "pdf") if name == "openstax" else FileRef(m.EPUB, "epub")


@pytest.mark.parametrize(
    "name",
    [
        "aco",
        "archive",
        "dadd",
        "ebookslibres",
        "fadedpage",
        "islamhouse",
        "letsread",
        "noorbook",
        "openiti",
        "openstax",
        "safahat",
        "wolnelektury",
    ],
)
def test_a_dropped_download_keeps_its_partial_file_for_the_next_try(name: str, tmp_path: Path) -> None:
    # http.download leaves a partial file only when Range can continue it; an adapter must not throw it away
    a, http, ref = _ready(name, tmp_path)
    written: list[Path] = []

    def dropped(url: str, dest: Path, **kw: object) -> int:
        dest.write_bytes(b"half")
        written.append(dest)
        raise SourceError("unavailable", "transport failure: connect")

    http.download = dropped
    ticket = Ticket(Priority.BACKGROUND, preemptible=True)
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, tmp_path / "book.part", max_bytes=10**7, ticket=ticket)
    assert e.value.code == "unavailable"
    assert [p.read_bytes() for p in written] == [b"half"]
