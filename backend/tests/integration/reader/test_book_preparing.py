from __future__ import annotations

import time
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from oneshelf.reader.pdf_types import FAKE_PDF_ASPECTS, FakePdfRenderer, PdfError
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, SourceError, Ticket
from oneshelf.sources.fake import FakeAdapter
from tests.integration.reader.conftest import Seeded


def until_ready(client: TestClient, url: str, timeout: float = 10.0) -> tuple[int, dict]:  # type: ignore[type-arg]
    end = time.monotonic() + timeout
    while True:
        r = client.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            return r.status_code, r.json()
        time.sleep(0.02)


def count(fake: FakeAdapter, method: str) -> int:
    return [c[0] for c in fake.calls].count(method)


def test_epub_answers_202_while_downloading_then_the_manifest(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    uid = seed("fake-book").units[0].id
    fake.hold_download()
    url = f"/api/reader/units/{uid}/book"
    first = signed_in.get(url)
    assert first.status_code == 202 and first.json()["status"] == "preparing"
    assert fake.download_held.wait(5)
    mid = signed_in.get(url)
    assert mid.status_code == 202 and mid.json()["received_bytes"] > 0
    for _ in range(4):
        assert signed_in.get(url).status_code == 202
    assert count(fake, "fetch_book") == 1  # one download for all those calls
    fake.release_download()
    status, body = until_ready(signed_in, url)
    assert status == 200 and body["unit_id"] == uid and len(body["spine"]) == 3
    assert body["direction"] == "ltr" and body["toc"][0]["label"] == "Part 1"
    assert count(fake, "fetch_book") == 1


def test_epub_spine_resources_and_neighbour_prefetch(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    uid = seed("fake-book").units[0].id
    status, man = until_ready(signed_in, f"/api/reader/units/{uid}/book")
    assert status == 200
    r = signed_in.get(man["spine"][0]["url"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert (
        r.headers["x-frame-options"] == "SAMEORIGIN"
        and "sandbox allow-same-origin" in r.headers["content-security-policy"]
    )
    csp = r.headers["content-security-policy"]
    assert "font-src 'self'" in csp and "img-src 'self'" in csp and "default-src 'none'" in csp
    assert "script-src" not in csp and "connect-src" not in csp  # fonts only: still no script, no network
    assert 'src="/api/reader/units/' in r.text and "<script" not in r.text
    img = signed_in.get(r.text.split('src="')[1].split('"')[0])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert signed_in.get(f"/api/reader/units/{uid}/book/res/OEBPS/chapter1.xhtml").status_code == 404
    assert signed_in.get(f"/api/reader/units/{uid}/book/spine/9").status_code == 404
    assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    assert signed_in.get(man["spine"][1]["url"]).headers["x-oneshelf-cache"] == "ram"  # sanitised at PREFETCH


def test_rtl_epub_context_and_manifest(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    s = seed("fake-kitab", "ar")
    ctx = signed_in.get(f"/api/reader/units/{s.units[0].id}").json()
    assert ctx["kind"] == "epub" and ctx["page_source"] is None
    status, man = until_ready(signed_in, f"/api/reader/units/{s.units[0].id}/book")
    assert status == 200 and man["direction"] == "rtl" and man["language"] == "ar"
    assert 'dir="rtl"' in signed_in.get(man["spine"][0]["url"]).text


def test_pdf_pages_202_then_page_list_with_aspects(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, pdf_renderer: FakePdfRenderer
) -> None:
    uid = seed("fake-pdf", "ar").units[0].id
    fake.hold_download()
    url = f"/api/reader/units/{uid}/pages"
    first = signed_in.get(url)
    assert first.status_code == 202 and first.json()["status"] == "preparing"
    assert fake.download_held.wait(5)
    mid = signed_in.get(url).json()
    assert mid["received_bytes"] > 0 and mid["total_bytes"] and mid["received_bytes"] < mid["total_bytes"]
    assert count(fake, "fetch_book") == 1
    fake.release_download()
    status, body = until_ready(signed_in, url)
    assert (
        status == 200 and body["count"] == 12 and body["version"].endswith(f".pdf{defaults.PDF_RENDER_WIDTH}")
    )
    assert [p["aspect"] for p in body["pages"]] == list(FAKE_PDF_ASPECTS)
    assert count(fake, "fetch_book") == 1


def test_pdf_context_direction_and_page_bytes_through_the_normal_cache(
    signed_in: TestClient, seed: Callable[..., Seeded], pdf_renderer: FakePdfRenderer
) -> None:
    s = seed("fake-pdf", "ar")
    ctx = signed_in.get(f"/api/reader/units/{s.units[0].id}").json()
    assert ctx["kind"] == "pages" and ctx["page_source"] == "pdf" and ctx["reading_direction"] == "rtl"
    uid = s.units[0].id
    status, _ = until_ready(signed_in, f"/api/reader/units/{uid}/pages")
    assert status == 200
    r = signed_in.get(f"/api/reader/units/{uid}/pages/0")
    assert (
        r.status_code == 200
        and r.headers["content-type"] == "image/jpeg"
        and r.content[:3] == b"\xff\xd8\xff"
    )
    assert signed_in.get(f"/api/reader/units/{uid}/pages/0").headers["x-oneshelf-cache"] == "ram"
    assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    renders = {c[2] for c in pdf_renderer.calls if c[0] == "render"}
    assert (
        max(renders) < defaults.PDF_AHEAD_PAGES and 0 in renders
    )  # the planner never renders the whole book
    assert all(c[3] == defaults.PDF_RENDER_WIDTH for c in pdf_renderer.calls if c[0] == "render")


def test_english_pdf_reads_ltr(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    s = seed("fake-pdf", "en")
    assert signed_in.get(f"/api/reader/units/{s.units[0].id}").json()["reading_direction"] == "ltr"


def test_encrypted_pdf_is_book_invalid(
    signed_in: TestClient, seed: Callable[..., Seeded], pdf_renderer: FakePdfRenderer
) -> None:
    uid = seed("fake-pdf", "ar").units[0].id
    url = f"/api/reader/units/{uid}/pages"
    assert until_ready(signed_in, url)[0] in (200, 202)  # downloads, then renders info below
    assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]  # no render may take the failure
    signed_in.app.state.caches.descriptors.evict(f"desc:{uid}:pdf")  # type: ignore[attr-defined]
    pdf_renderer.fail_next(PdfError("encrypted"))
    r = signed_in.get(url)
    assert r.status_code == 502 and r.json()["code"] == "BOOK_INVALID"


@pytest.mark.parametrize("code", ["timeout", "crashed"])
def test_a_transient_pdf_worker_failure_is_unavailable_not_a_broken_book(
    signed_in: TestClient,
    seed: Callable[..., Seeded],
    pdf_renderer: FakePdfRenderer,
    code: str,
) -> None:
    """Review S1: timeout/crashed are retryable (503 SOURCE_UNAVAILABLE + Retry-After), not BOOK_INVALID."""
    uid = seed("fake-pdf", "ar").units[0].id
    url = f"/api/reader/units/{uid}/pages"
    assert until_ready(signed_in, url)[0] in (200, 202)
    assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    signed_in.app.state.caches.descriptors.evict(f"desc:{uid}:pdf")  # type: ignore[attr-defined]
    pdf_renderer.fail_next(PdfError(code))  # type: ignore[arg-type]
    r = signed_in.get(url)
    assert r.status_code == 503 and r.json()["code"] == "SOURCE_UNAVAILABLE"
    assert "retry-after" in r.headers


def test_a_failed_download_reports_once_then_retries(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    from oneshelf.sources.base import SourceError

    uid = seed("fake-book").units[0].id
    url = f"/api/reader/units/{uid}/book"
    fake.fail_next("fetch_book", SourceError("unavailable", "down"))
    assert signed_in.get(url).status_code == 202
    assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    failed = signed_in.get(url)
    assert failed.status_code == 503 and failed.json()["code"] == "SOURCE_UNAVAILABLE"
    status, _ = until_ready(signed_in, url)  # the next call retries and succeeds
    assert status == 200


def test_a_non_epub_download_is_book_invalid(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: object
) -> None:
    import pytest

    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(fake, "_book_bytes", lambda ref: b"PK\x03\x04 not really a zip")
        uid = seed("fake-book").units[0].id
        url = f"/api/reader/units/{uid}/book"
        signed_in.get(url)
        assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
        r = signed_in.get(url)
        assert r.status_code == 502 and r.json()["code"] == "BOOK_INVALID"
    finally:
        mp.undo()


def test_pages_of_a_book_unit_and_book_of_a_manga_unit_are_not_readable(
    signed_in: TestClient, seed: Callable[..., Seeded]
) -> None:
    b = seed("fake-book").units[0].id
    m = seed("fake-manga").unit("fm-1").id
    assert signed_in.get(f"/api/reader/units/{b}/pages").json()["code"] == "UNIT_NOT_READABLE"
    assert signed_in.get(f"/api/reader/units/{m}/book").json()["code"] == "UNIT_NOT_READABLE"


def test_cold_open_asks_the_source_for_the_book_file_once(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    """Review M3: E29 (classify) + the download job + E32/E33 share one book_file() call."""
    uid = seed("fake-book").units[0].id
    assert signed_in.get(f"/api/reader/units/{uid}").status_code == 200
    status, man = until_ready(signed_in, f"/api/reader/units/{uid}/book")
    assert status == 200
    signed_in.get(man["spine"][0]["url"])
    assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    assert count(fake, "book_file") == 1


def test_context_never_asks_the_source_on_the_request_thread_for_a_declared_format(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A source that declares ``book_format`` is classified without a network call on the request thread."""
    import dataclasses
    import threading

    uid = seed("fake-book").units[0].id
    monkeypatch.setattr(fake, "info", dataclasses.replace(fake.info, book_format="epub"))
    threads: list[str] = []
    real = fake.book_file

    def spy(unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        threads.append(threading.current_thread().name)
        return real(unit_key, ticket=ticket)

    monkeypatch.setattr(fake, "book_file", spy)
    r = signed_in.get(f"/api/reader/units/{uid}")
    assert r.status_code == 200 and r.json()["kind"] == "epub"
    assert signed_in.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]
    assert threads and all(n.startswith("reader-fetch-") for n in threads)  # only the download job asked


def test_context_with_a_failing_book_file_is_unavailable_not_an_error(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    from oneshelf.sources.base import SourceError

    uid = seed("fake-book").units[0].id
    fake.fail_next("book_file", SourceError("unavailable", "down", retry_after=3))
    r = signed_in.get(f"/api/reader/units/{uid}")
    assert r.status_code == 200 and r.json()["kind"] == "unavailable"


def test_a_book_file_dropped_from_the_cache_is_fetched_before_the_manifest_is_shown(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    """The small manifest outlives the big file: the reader opened, then every chapter was an error."""
    uid = seed("fake-book").units[0].id
    url = f"/api/reader/units/{uid}/book"
    assert until_ready(signed_in, url)[0] == 200
    fetcher = signed_in.app.state.fetcher  # type: ignore[attr-defined]
    assert fetcher.wait_idle(10)
    fetcher.caches.books.evict(f"book:{uid}")
    assert signed_in.get(url).status_code == 202
    status, man = until_ready(signed_in, url)
    assert status == 200 and count(fake, "fetch_book") == 2
    assert signed_in.get(man["spine"][2]["url"]).status_code == 200


def test_a_known_manifest_still_opens_when_the_file_cannot_be_fetched_again(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    uid = seed("fake-book").units[0].id
    url = f"/api/reader/units/{uid}/book"
    assert until_ready(signed_in, url)[0] == 200
    fetcher = signed_in.app.state.fetcher  # type: ignore[attr-defined]
    assert fetcher.wait_idle(10)
    fetcher.caches.books.evict(f"book:{uid}")
    fake.fail_next("fetch_book", SourceError("not_found", "gone"))
    assert until_ready(signed_in, url)[0] == 200  # what is cached stays readable


def test_a_section_opens_when_the_file_was_dropped_while_reading(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    uid = seed("fake-book").units[0].id
    status, man = until_ready(signed_in, f"/api/reader/units/{uid}/book")
    assert status == 200
    fetcher = signed_in.app.state.fetcher  # type: ignore[attr-defined]
    assert fetcher.wait_idle(10)
    fetcher.caches.books.evict(f"book:{uid}")
    r = signed_in.get(man["spine"][2]["url"])
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    fetcher.caches.books.evict(f"book:{uid}")
    img = signed_in.get(f"/api/reader/units/{uid}/book/res/OEBPS/images/pic.png")
    assert img.status_code == 200
