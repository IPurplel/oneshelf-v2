"""S-12 (a)(b): a running download never delays the reader.

(a) a pages download on a class of concurrency 2 against a fake source of latency L: a VIEW page completes in
    at most L + 50 ms (the S-4 method).
(b) a preemptible book download on a concurrency-1 class yields; a VIEW request queued behind it starts within
    ``TARGET_PREEMPT_MS`` (500 ms) and the download resumes afterwards with ``Range``.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.reader.fetcher import UnitRef
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, HostClass, Priority, Ticket
from oneshelf.sources.fake import FakeAdapter, _epub
from oneshelf.sources.governor import Governor
from oneshelf.sources.http import ClientPool, SourceHttp
from oneshelf.sources.policy import EgressPolicy
from oneshelf.sources.robots import RobotsGate
from tests import factories
from tests.unit.files._dl_rig import Rig
from tests.unit.sources._http_helpers import public_resolver

L = 0.2  # the fake source's latency (seconds)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "db" / "oneshelf.db"
    migrate(path, tmp_path / "snaps")
    c = connect(path)
    yield c
    c.close()


def test_s12a_a_view_page_is_not_delayed_by_a_running_download(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    adapter = FakeAdapter(latency_s=L)  # class of concurrency 2
    rig = Rig(tmp_path, db, adapter)
    try:
        _, _, units = factories.seed_fake(db, "fake-long")
        job = rig.job_for(units[0].id)
        other = UnitRef(units[1].id, "fake", "fl-2", "orig")
        desc = rig.fetcher.descriptor(other, Priority.VIEW)
        rig.fetcher.page(other, desc, 1, Priority.VIEW, timeout_s=5)  # warm the decode/write path
        rig.engine.start()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any(c[0] == "fetch_page" for c in adapter.calls):
            time.sleep(0.005)
        assert any(c[0] == "fetch_page" for c in adapter.calls), "the download did not start"
        t0 = time.perf_counter()
        rig.fetcher.page(other, desc, 0, Priority.VIEW, timeout_s=5)
        view_ms = (time.perf_counter() - t0) * 1000
        still_running = rig.job(job.id).state == "running"
        print(f"\nS-12a: VIEW page with a download running: {view_ms:.0f} ms (L = {L * 1000:.0f} ms)")
        assert still_running, "the download finished before the VIEW request: the test proved nothing"
        assert view_ms <= L * 1000 + 50
    finally:
        rig.engine.stop()
        rig.fetcher.close()


# ---- (b) -------------------------------------------------------------------------------------------------
URL = "https://files.test/big.epub"
VIEW_URL = "https://files.test/view"
ETAG = '"v1"'
CHUNK = 32
BODY = _epub("A Fake Book", "en", False, 3)


class _Slow(httpx.SyncByteStream):
    sent = (
        0  # chunks the origin has handed out, across responses (the file on disk is buffered, so not a gauge)
    )

    def __init__(self, data: bytes) -> None:
        self._data = data

    def __iter__(self) -> Iterator[bytes]:
        for i in range(0, len(self._data), CHUNK):
            time.sleep(0.02)  # a slow source: the download takes long enough for a reader to arrive
            _Slow.sent += 1
            yield self._data[i : i + CHUNK]


class Origin:
    def __init__(self) -> None:
        self.ranges: list[str | None] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\nDisallow:\n", headers={"content-type": "text/plain"}
            )
        if req.url.path == "/view":
            return httpx.Response(200, content=b"x", headers={"content-type": "text/plain"})
        self.ranges.append(req.headers.get("Range"))
        headers = {"content-type": "application/epub+zip", "ETag": ETAG}
        rng = req.headers.get("Range")
        if rng and req.headers.get("If-Range") == ETAG:
            start = int(rng.removeprefix("bytes=").rstrip("-"))
            headers["Content-Range"] = f"bytes {start}-{len(BODY) - 1}/{len(BODY)}"
            return httpx.Response(206, stream=_Slow(BODY[start:]), headers=headers)
        return httpx.Response(200, stream=_Slow(BODY), headers=headers)


class RealHttpBook(FakeAdapter):
    """FakeAdapter whose book download goes through a real SourceHttp (governor, robots, resume) on a mock origin."""

    def __init__(self, http: SourceHttp) -> None:
        super().__init__()
        self._http = http

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(URL, "epub", len(BODY))

    def fetch_book(self, ref, dest, *, max_bytes, ticket):  # type: ignore[no-untyped-def]
        return self._http.download(ref.url, dest, priority=ticket, max_bytes=max_bytes)


def test_s12b_a_view_request_starts_within_the_bound_while_a_book_downloads(
    tmp_path: Path, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "DOWNLOAD_CHUNK_BYTES", CHUNK)
    monkeypatch.setattr(_Slow, "sent", 0)
    hosts = ("files.test",)
    governor = Governor((HostClass("files", hosts, rate_per_s=1000.0, burst=1000, concurrency=1),))
    origin = Origin()
    pool = ClientPool(Config(data_dir=tmp_path), transport=httpx.MockTransport(origin))
    policy = EgressPolicy(hosts, resolver=public_resolver)
    robots = RobotsGate(pool, ua_token="OneShelf", ttl_s=86400, governor=governor, policy=policy)
    http = SourceHttp(source_id="t", pool=pool, policy=policy, robots=robots, governor=governor)
    rig = Rig(tmp_path, db, RealHttpBook(http))
    try:
        _, _, units = factories.seed_fake(db, "fake-book")
        job = rig.job_for(units[0].id)
        runner = threading.Thread(target=rig.engine.step, daemon=True)
        runner.start()
        part = rig.store.root / defaults.CONTENT_STAGING_DIR / job.id / "book.part"
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and _Slow.sent < 5:
            time.sleep(0.002)
        assert 5 <= _Slow.sent < len(BODY) // CHUNK, "the download was not in flight"

        t_queued = time.perf_counter()
        with governor.slot(httpx.URL(VIEW_URL), Ticket(Priority.VIEW)):
            started_ms = (time.perf_counter() - t_queued) * 1000
        runner.join(5)
        print(f"\nS-12b: VIEW request started {started_ms:.0f} ms after it queued behind a book download")
        assert started_ms <= defaults.TARGET_PREEMPT_MS
        row = rig.job(job.id)
        assert (row.state, row.wait_reason, row.attempts) == ("waiting", "preempted", 0)
        assert part.exists() and 0 < part.stat().st_size < len(
            BODY
        )  # the partial file stays for the Range resume

        rig.advance(defaults.DOWNLOAD_PREEMPT_BACKOFF_S + 1, monkeypatch)
        assert rig.engine.step() is True
        assert rig.job(job.id).state == "done"
        assert origin.ranges[0] is None and origin.ranges[1] is not None  # resumed with Range, not restarted
        entry = rig.index.get(units[0].id)
        assert entry is not None and rig.store.path_of(entry).read_bytes() == BODY
    finally:
        rig.engine.stop()
        rig.fetcher.close()
