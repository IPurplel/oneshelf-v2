"""Preemptible, resumable downloads (plan 4.4; Review Focus 5): a BACKGROUND book download yields its slot to a
waiting reader request between chunks, keeps the partial file and resumes with Range / If-Range."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from oneshelf.config import Config
from oneshelf.settings import defaults
from oneshelf.sources.base import HostClass, Priority, SourceError, Ticket
from oneshelf.sources.governor import Governor
from oneshelf.sources.http import ClientPool, SourceHttp
from oneshelf.sources.policy import EgressPolicy
from oneshelf.sources.robots import RobotsGate
from tests.unit.sources._http_helpers import public_resolver

CHUNK = 1024
CHUNKS = 40
BODY = bytes(range(256)) * (CHUNK * CHUNKS // 256)
URL = "https://files.test/big.epub"
ETAG = '"v1"'


class Server:
    """A MockTransport origin: serves BODY, honours Range/If-Range unless told not to."""

    def __init__(
        self, *, etag: str | None = ETAG, last_modified: str | None = None, honour_range: bool = True
    ) -> None:
        self.etag, self.last_modified, self.honour_range = etag, last_modified, honour_range
        self.date = "Wed, 21 Oct 2026 07:30:00 GMT"
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\nDisallow:\n", headers={"content-type": "text/plain"}
            )
        self.requests.append(req)
        headers = {"content-type": "application/epub+zip"}
        if self.etag:
            headers["ETag"] = self.etag
        if self.last_modified:
            headers["Last-Modified"] = self.last_modified
            headers["Date"] = self.date
        rng = req.headers.get("Range")
        if rng and self.honour_range and req.headers.get("If-Range") in (self.etag, self.last_modified):
            start = int(rng.removeprefix("bytes=").rstrip("-"))
            headers["Content-Range"] = f"bytes {start}-{len(BODY) - 1}/{len(BODY)}"
            return httpx.Response(206, content=BODY[start:], headers=headers)
        return httpx.Response(200, content=BODY, headers=headers)

    def downloads(self) -> list[httpx.Request]:
        return self.requests


class Rig:
    def __init__(self, tmp_path: Path, server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(defaults, "DOWNLOAD_CHUNK_BYTES", CHUNK)
        hosts = ("files.test",)
        self.governor = Governor((HostClass("files", hosts, rate_per_s=1000.0, burst=1000, concurrency=1),))
        pool = ClientPool(Config(data_dir=tmp_path), transport=httpx.MockTransport(server))
        policy = EgressPolicy(hosts, resolver=public_resolver)
        robots = RobotsGate(pool, ua_token="OneShelf", ttl_s=86400, governor=self.governor, policy=policy)
        self.http = SourceHttp(source_id="t", pool=pool, policy=policy, robots=robots, governor=self.governor)
        self.dest = tmp_path / "book.part"
        self.sidecar = tmp_path / "book.part.validator"
        self.server = server
        self.view_got_slot = threading.Event()
        self._threads: list[threading.Thread] = []

    def view_request_arrives_after(self, n_chunks: int) -> Callable[[int, int | None], None]:
        """An on_progress hook: once ``n_chunks`` are written, a VIEW request starts waiting for the slot."""

        def hook(written: int, total: int | None) -> None:
            if written >= n_chunks * CHUNK and not self._threads:

                def run() -> None:
                    with self.governor.slot(httpx.URL(URL), Ticket(Priority.VIEW)):
                        self.view_got_slot.set()

                t = threading.Thread(target=run, daemon=True)
                self._threads.append(t)
                t.start()
                deadline = time.monotonic() + 2
                while (
                    not any(s.waiters for s in self.governor.snapshot().values())
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.002)

        return hook

    def join(self) -> None:
        for t in self._threads:
            t.join(2)


def bg(preemptible: bool = True) -> Ticket:
    return Ticket(Priority.BACKGROUND, preemptible=preemptible)


def test_preemptible_download_yields_and_resumes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Rig(tmp_path, Server(), monkeypatch)
    with pytest.raises(SourceError) as e:
        rig.http.download(
            URL, rig.dest, priority=bg(), max_bytes=10**7, on_progress=rig.view_request_arrives_after(10)
        )
    assert e.value.code == "preempted"
    assert rig.dest.stat().st_size == 10 * CHUNK  # yielded right after chunk 10, partial kept
    assert rig.sidecar.read_text().strip() == ETAG
    rig.join()
    assert rig.view_got_slot.is_set()  # the reader's request got the slot

    n = rig.http.download(URL, rig.dest, priority=bg(), max_bytes=10**7)  # resume
    second = rig.server.downloads()[-1]
    assert second.headers["Range"] == f"bytes={10 * CHUNK}-" and second.headers["If-Range"] == ETAG
    assert n == len(BODY) and rig.dest.read_bytes() == BODY
    assert not rig.sidecar.exists()  # the sidecar goes away once the file is complete


def test_a_200_answer_to_a_range_request_restarts_from_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, Server(honour_range=False), monkeypatch)
    rig.dest.write_bytes(BODY[: 5 * CHUNK])
    rig.sidecar.write_text(ETAG)
    assert rig.http.download(URL, rig.dest, priority=bg(), max_bytes=10**7) == len(BODY)
    assert rig.server.downloads()[0].headers["Range"] == f"bytes={5 * CHUNK}-"
    assert rig.dest.read_bytes() == BODY  # not BODY appended to the partial


def test_a_changed_validator_restarts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Rig(tmp_path, Server(etag='"v2"'), monkeypatch)  # the file changed since the partial was written
    rig.dest.write_bytes(b"old-bytes" * 100)
    rig.sidecar.write_text(ETAG)
    assert rig.http.download(URL, rig.dest, priority=bg(), max_bytes=10**7) == len(BODY)
    assert rig.dest.read_bytes() == BODY


def test_no_validator_means_restart_and_no_range_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, Server(etag=None), monkeypatch)
    with pytest.raises(SourceError) as e:
        rig.http.download(
            URL, rig.dest, priority=bg(), max_bytes=10**7, on_progress=rig.view_request_arrives_after(10)
        )
    assert e.value.code == "preempted"
    rig.join()
    assert not rig.sidecar.exists()  # nothing to resume against
    assert rig.http.download(URL, rig.dest, priority=bg(), max_bytes=10**7) == len(BODY)
    assert "Range" not in rig.server.downloads()[-1].headers
    assert rig.dest.read_bytes() == BODY


def test_last_modified_is_a_validator_when_there_is_no_etag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lm = "Wed, 21 Oct 2026 07:28:00 GMT"
    rig = Rig(tmp_path, Server(etag=None, last_modified=lm), monkeypatch)
    with pytest.raises(SourceError):
        rig.http.download(
            URL, rig.dest, priority=bg(), max_bytes=10**7, on_progress=rig.view_request_arrives_after(4)
        )
    rig.join()
    assert rig.sidecar.read_text().strip() == lm
    assert rig.http.download(URL, rig.dest, priority=bg(), max_bytes=10**7) == len(BODY)
    assert rig.server.downloads()[-1].headers["If-Range"] == lm


def test_a_weak_etag_is_not_a_validator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Rig(tmp_path, Server(etag='W/"weak"'), monkeypatch)
    with pytest.raises(SourceError):
        rig.http.download(
            URL, rig.dest, priority=bg(), max_bytes=10**7, on_progress=rig.view_request_arrives_after(4)
        )
    rig.join()
    assert not rig.sidecar.exists()


def test_a_non_preemptible_ticket_never_yields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Rig(tmp_path, Server(), monkeypatch)
    n = rig.http.download(
        URL, rig.dest, priority=bg(False), max_bytes=10**7, on_progress=rig.view_request_arrives_after(10)
    )
    assert n == len(BODY) and rig.dest.read_bytes() == BODY
    assert not rig.sidecar.exists()
    rig.join()
    assert rig.view_got_slot.is_set()  # it got the slot after the download finished


def test_a_non_preemptible_download_ignores_an_existing_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, Server(), monkeypatch)
    rig.dest.write_bytes(b"x" * 50)
    rig.sidecar.write_text(ETAG)
    assert rig.http.download(URL, rig.dest, priority=Priority.VIEW, max_bytes=10**7) == len(BODY)
    assert "Range" not in rig.server.downloads()[-1].headers


def test_a_failed_download_removes_the_partial_for_permanent_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, Server(), monkeypatch)
    with pytest.raises(SourceError) as e:
        rig.http.download(URL, rig.dest, priority=bg(), max_bytes=5 * CHUNK)
    assert e.value.code == "too_large"
    assert not rig.dest.exists() and not rig.sidecar.exists()


def test_the_size_cap_counts_the_resumed_prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Rig(tmp_path, Server(), monkeypatch)
    rig.dest.write_bytes(BODY[: 30 * CHUNK])
    rig.sidecar.write_text(ETAG)
    with pytest.raises(SourceError) as e:
        rig.http.download(URL, rig.dest, priority=bg(), max_bytes=35 * CHUNK)
    assert e.value.code == "too_large"


def test_a_progress_callback_reports_resumed_totals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Rig(tmp_path, Server(), monkeypatch)
    rig.dest.write_bytes(BODY[: 10 * CHUNK])
    rig.sidecar.write_text(ETAG)
    seen: list[tuple[int, int | None]] = []
    rig.http.download(
        URL, rig.dest, priority=bg(), max_bytes=10**7, on_progress=lambda a, b: seen.append((a, b))
    )
    assert seen[0][0] == 11 * CHUNK and seen[-1] == (len(BODY), len(BODY))


def test_preempted_on_the_last_chunk_completes_without_416_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Server416(Server):
        def __call__(self, req: httpx.Request) -> httpx.Response:
            rng = req.headers.get("Range")
            if rng and req.url.path != "/robots.txt":
                start = int(rng.removeprefix("bytes=").rstrip("-"))
                if start >= len(BODY):
                    self.requests.append(req)
                    return httpx.Response(416, headers={"Content-Range": f"bytes */{len(BODY)}"})
            return super().__call__(req)

    rig = Rig(tmp_path, Server416(), monkeypatch)
    n = rig.http.download(
        URL, rig.dest, priority=bg(), max_bytes=10**7, on_progress=rig.view_request_arrives_after(CHUNKS)
    )
    rig.join()
    assert n == len(BODY) and rig.dest.read_bytes() == BODY  # the body was complete: no yield


def test_416_on_a_resume_of_a_complete_file_accepts_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Server416(Server):
        def __call__(self, req: httpx.Request) -> httpx.Response:
            rng = req.headers.get("Range")
            if rng and req.url.path != "/robots.txt":
                self.requests.append(req)
                return httpx.Response(416, headers={"Content-Range": f"bytes */{len(BODY)}"})
            return super().__call__(req)

    rig = Rig(tmp_path, Server416(), monkeypatch)
    rig.dest.write_bytes(BODY)  # an earlier attempt left the whole file and its validator
    rig.sidecar.write_text(ETAG)
    n = rig.http.download(URL, rig.dest, priority=bg(), max_bytes=10**7)
    assert n == len(BODY) and rig.dest.read_bytes() == BODY and not rig.sidecar.exists()


def test_416_with_a_mismatched_size_restarts_without_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Server416(Server):
        def __call__(self, req: httpx.Request) -> httpx.Response:
            if req.headers.get("Range") and req.url.path != "/robots.txt":
                self.requests.append(req)
                return httpx.Response(416, headers={"Content-Range": f"bytes */{len(BODY)}"})
            return super().__call__(req)

    rig = Rig(tmp_path, Server416(), monkeypatch)
    rig.dest.write_bytes(BODY[:100] + b"junk-past-the-end" * 400)  # bigger than the real file
    rig.sidecar.write_text(ETAG)
    n = rig.http.download(URL, rig.dest, priority=bg(), max_bytes=10**7)
    assert n == len(BODY) and rig.dest.read_bytes() == BODY


def test_an_aborted_ticket_stops_the_download_at_the_next_chunk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, Server(), monkeypatch)
    seen: list[int] = []
    t = Ticket(Priority.BACKGROUND, preemptible=True, should_abort=lambda: len(seen) >= 5)
    with pytest.raises(SourceError) as e:
        rig.http.download(
            URL, rig.dest, priority=t, max_bytes=10**7, on_progress=lambda w, _t: seen.append(w)
        )
    assert e.value.code == "preempted" and len(seen) == 5
    assert rig.dest.stat().st_size == 5 * CHUNK and rig.sidecar.exists()  # kept for a later resume


def test_a_last_modified_within_a_second_of_date_is_not_a_validator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    srv = Server(etag=None, last_modified="Wed, 21 Oct 2026 07:30:00 GMT")  # same second as Date: weak
    rig = Rig(tmp_path, srv, monkeypatch)
    with pytest.raises(SourceError):
        rig.http.download(
            URL, rig.dest, priority=bg(), max_bytes=10**7, on_progress=rig.view_request_arrives_after(4)
        )
    rig.join()
    assert not rig.sidecar.exists()


def test_a_request_after_shutdown_closed_the_client_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # home server 2026-12-24: /api/latest raised "Cannot send a request, as the client has been closed"
    rig = Rig(tmp_path, Server(), monkeypatch)
    rig.http.get_bytes(URL, priority=Priority.VIEW, max_bytes=10**6)  # robots fetched, client pooled
    for c in list(rig.http._pool._clients.values()):
        c.close()  # what shutdown does while a request is still on its way
    with pytest.raises(SourceError) as e:
        rig.http.get_bytes(URL, priority=Priority.VIEW, max_bytes=10**6)
    assert e.value.code == "unavailable"
    assert rig.http.last_transport_error() is None  # shutting down is not the site being down


class DroppingServer(Server):
    """The first ``drops`` answers break off after ``after`` chunks, as a long transfer from a slow site does."""

    def __init__(self, *, drops: int, after: int, etag: str | None = ETAG) -> None:
        super().__init__(etag=etag)
        self.drops, self.after = drops, after

    def __call__(self, req: httpx.Request) -> httpx.Response:
        full = super().__call__(req)
        if req.url.path == "/robots.txt" or len(self.requests) > self.drops:
            return full
        part = full.content[: self.after * CHUNK]

        def broken() -> Iterator[bytes]:
            yield part
            raise httpx.ReadError("connection reset")

        return httpx.Response(full.status_code, content=broken(), headers=full.headers)


def test_a_reader_download_carries_on_after_a_dropped_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, DroppingServer(drops=2, after=10), monkeypatch)
    assert rig.http.download(URL, rig.dest, priority=Priority.VIEW, max_bytes=10**7) == len(BODY)
    ranges = [r.headers.get("Range") for r in rig.server.downloads()]
    assert ranges == [None, f"bytes={10 * CHUNK}-", f"bytes={20 * CHUNK}-"]
    assert rig.dest.read_bytes() == BODY
    assert not rig.sidecar.exists()


def test_a_reader_download_without_a_validator_starts_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, DroppingServer(drops=1, after=10, etag=None), monkeypatch)
    assert rig.http.download(URL, rig.dest, priority=Priority.VIEW, max_bytes=10**7) == len(BODY)
    assert [r.headers.get("Range") for r in rig.server.downloads()] == [None, None]
    assert rig.dest.read_bytes() == BODY


def test_a_reader_download_that_fails_for_good_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, DroppingServer(drops=99, after=2), monkeypatch)
    with pytest.raises(SourceError) as e:
        rig.http.download(URL, rig.dest, priority=Priority.VIEW, max_bytes=10**7)
    assert e.value.code == "unavailable"
    assert not rig.dest.exists() and not rig.sidecar.exists()
