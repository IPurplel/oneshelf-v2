from pathlib import Path

import pytest

from oneshelf.sources.base import HostClass, Priority, SourceError, Ticket
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).parent.parent / "fixtures" / "images"
CLASSES = (
    HostClass("api", ("api.test",)),
    HostClass("athome", ("api.test",), path_prefix="/at-home/"),
    HostClass("site", ("s.test",), exclude_prefixes=("/up/",)),
    HostClass("uploads", ("s.test",), path_prefix="/up/"),
)


def make() -> FakeSourceHttp:
    return FakeSourceHttp(
        {
            ("GET", "https://api.test/manga?limit=2"): FakeResponse.json({"data": [1, 2]}),
            ("GET", "https://s.test/page"): FakeResponse(
                body="<p>مرحبا</p>".encode(), media_type="text/html"
            ),
            ("GET", "https://s.test/up/a.png"): FakeResponse.from_file(FX / "valid.png", "image/png"),
            ("POST", "https://s.test/ajax"): FakeResponse(body=b"ok", media_type="text/html"),
            ("GET", "https://api.test/at-home/x"): FakeResponse.json({}),
        },
        classes=CLASSES,
    )


def test_matched_route_returns_fixture() -> None:
    h = make()
    assert h.get_json("https://api.test/manga?limit=2", priority=Priority.INTERACTIVE) == {"data": [1, 2]}
    assert h.get_text("https://s.test/page", priority=Priority.VIEW, accept="text/html") == "<p>مرحبا</p>"
    got = h.get_bytes("https://s.test/up/a.png", priority=Priority.VIEW, max_bytes=10**6)
    assert got.data == (FX / "valid.png").read_bytes() and got.media_type == "image/png"


def test_unmatched_url_raises_naming_it() -> None:
    h = make()
    with pytest.raises(AssertionError, match=r"https://api\.test/manga\?limit=3"):
        h.get_json(
            "https://api.test/manga?limit=3", priority=Priority.VIEW
        )  # query differs: exact match only
    with pytest.raises(AssertionError, match="POST"):
        h.post_form("https://s.test/other", {}, priority=Priority.VIEW, accept="text/html")


def test_calls_record_method_data_headers_priority_and_classes() -> None:
    h = make()
    h.get_json("https://api.test/at-home/x", priority=Priority.VIEW)
    h.post_form(
        "https://s.test/ajax",
        {"action": "manga_get_chapters"},
        priority=Ticket(Priority.INTERACTIVE),
        accept="text/html",
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": "https://s.test/page"},
        idempotent=True,
    )
    h.get_bytes("https://s.test/up/a.png", priority=Priority.NEAR, max_bytes=10**6)
    first, second, third = h.calls
    assert (
        first.method == "GET" and first.priority == Priority.VIEW and first.host_classes == ("api", "athome")
    )
    assert second.method == "POST" and second.data == {"action": "manga_get_chapters"}
    assert second.headers["X-Requested-With"] == "XMLHttpRequest" and second.priority == Priority.INTERACTIVE
    assert second.host_classes == ("site",) and third.host_classes == ("uploads",)


def test_fail_tls_sets_last_transport_error() -> None:
    h = make()
    assert h.last_transport_error() is None
    h.fail("https://s.test/page", "tls")
    with pytest.raises(SourceError) as e:
        h.get_text("https://s.test/page", priority=Priority.VIEW, accept="text/html")
    assert e.value.code == "unavailable" and h.last_transport_error() == "tls"
    h.get_json(
        "https://api.test/manga?limit=2", priority=Priority.VIEW
    )  # a success elsewhere clears... only on that url
    h2 = make()
    h2.fail("https://api.test/manga?limit=2", SourceError("rate_limited", retry_after=4))
    with pytest.raises(SourceError) as e2:
        h2.get_json("https://api.test/manga?limit=2", priority=Priority.VIEW)
    assert e2.value.code == "rate_limited" and e2.value.retry_after == 4


@pytest.mark.parametrize(
    "header", ["User-Agent", "user-agent", "Cookie", "Sec-Fetch-Mode", "Sec-CH-UA", "Via", "Authorization"]
)
def test_forbidden_headers_rejected_like_source_http(header: str) -> None:
    h = make()
    with pytest.raises(ValueError, match="not allowed"):
        h.get_text("https://s.test/page", priority=Priority.VIEW, accept="text/html", headers={header: "x"})
    with pytest.raises(ValueError, match="not allowed"):
        h.post_form("https://s.test/ajax", {}, priority=Priority.VIEW, accept="*/*", headers={header: "x"})
    assert h.calls == []


def test_status_codes_map_like_source_http() -> None:
    h = FakeSourceHttp(
        {
            ("GET", "https://s.test/a"): FakeResponse(status=404),
            ("GET", "https://s.test/b"): FakeResponse(status=429, headers={"Retry-After": "7"}),
            ("GET", "https://s.test/c"): FakeResponse(status=503),
        }
    )
    codes = []
    for u in "abc":
        with pytest.raises(SourceError) as e:
            h.get_json(f"https://s.test/{u}", priority=Priority.VIEW)
        codes.append((e.value.code, e.value.retry_after))
    assert codes == [("not_found", None), ("rate_limited", 7.0), ("unavailable", None)]


def test_download_reports_progress_and_respects_cap(tmp_path: Path) -> None:
    h = FakeSourceHttp(
        {
            ("GET", "https://s.test/f.pdf"): FakeResponse(
                body=b"%PDF-" + b"x" * 100, media_type="application/pdf"
            )
        }
    )
    seen: list[tuple[int, int | None]] = []
    n = h.download(
        "https://s.test/f.pdf",
        tmp_path / "f.pdf",
        priority=Priority.VIEW,
        max_bytes=1000,
        on_progress=lambda a, b: seen.append((a, b)),
    )
    assert n == 105 and (tmp_path / "f.pdf").stat().st_size == 105 and seen[-1] == (105, 105)
    with pytest.raises(SourceError) as e:
        h.download("https://s.test/f.pdf", tmp_path / "g.pdf", priority=Priority.VIEW, max_bytes=10)
    assert e.value.code == "too_large"
