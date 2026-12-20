from __future__ import annotations

import re
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.tapas import TapasAdapter, host_classes_from_defaults
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "tapas"
BASE = "https://tapas.io"
HTML = "text/html; charset=utf-8"
JSON = "application/json"
KEY = "534"


@pytest.fixture(autouse=True)
def _read_built(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tapas `read` is built but disabled (O-12); these tests exercise the built path, so enable it here only."""
    monkeypatch.setattr("oneshelf.sources.tapas._READ_BUILT", True)


def info_url(key: str = KEY) -> str:
    return f"{BASE}/series/{key}/info"


def eps_url(page: int, key: str = KEY) -> str:
    return f"{BASE}/series/{key}/episodes?page={page}&sort=OLDEST&max_limit=20"


def make(level: str = "link", routes: dict[tuple[str, str], FakeResponse] | None = None):
    a = TapasAdapter()
    a.configure({"access": level})
    http = FakeSourceHttp(routes or {}, classes=a.host_classes)
    a.bind_stack(type("S", (), {"http": http, "close": lambda self: None})())  # type: ignore[arg-type]
    return a, http


def fx(name: str, media: str = JSON) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=media)


def catalog_routes(first: str = "episodes.json") -> dict[tuple[str, str], FakeResponse]:
    return {("GET", eps_url(1)): fx(first), ("GET", eps_url(2)): fx("episodes-empty.json")}


# ---- identity / access ------------------------------------------------------------------------
def test_info_and_classes():
    a = TapasAdapter()
    assert a.info.id == "tapas" and a.info.kinds == ("comic",)
    assert a.info.access_levels == ("link", "catalog", "read")
    assert a.info.capabilities == {"work", "catalog"}
    assert {c.name for c in a.host_classes} == {"site", "images"}
    assert host_classes_from_defaults() == a.host_classes


@pytest.mark.parametrize(
    ("level", "caps", "progressive"),
    [("link", {"work", "catalog"}, False), ("catalog", {"work", "catalog"}, True),
     ("read", {"work", "catalog", "pages"}, True)],
)  # fmt: skip
def test_capabilities_follow_access_level(level, caps, progressive):
    a = TapasAdapter()
    a.configure({"access": level})
    assert a.info.capabilities == caps
    assert "search" not in a.info.capabilities
    assert a.info.progressive_catalog is progressive


def test_bad_access_and_unknown_setting_rejected():
    a = TapasAdapter()
    with pytest.raises(ValueError):
        a.configure({"access": "x"})
    with pytest.raises(ValueError):
        a.configure({"access": "link", "other": 1})


def test_search_and_latest_are_capability_errors():
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.search("x", 1, languages=("en",))
    assert e.value.code == "capability"
    with pytest.raises(SourceError) as e2:
        a.latest(1)
    assert e2.value.code == "capability"
    assert http.calls == []


# ---- resolve_url ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://tapas.io/series/534", "534"),
        ("https://tapas.io/series/534/info", "534"),
        ("https://tapas.io/series/Groovy-Kinda/episodes", "Groovy-Kinda"),
        ("https://tapas.io/series/Groovy-Kinda", "Groovy-Kinda"),
        ("https://tapas.io/series/Groovy-Kinda/?x=1", "Groovy-Kinda"),
        ("  https://tapas.io/series/534  ", "534"),
        ("https://tapas.io/episode/3477", None),
        ("https://tapas.io/mature/series/foo", None),
        ("https://tapas.io/mature", None),
        ("https://tapas.io/search?t=COMICS&q=x", None),
        ("http://tapas.io/series/534", None),
        ("https://evil.example/series/534", None),
        ("https://tapas.io:8443/series/534", None),
        ("https://tapas.io/series/", None),
        ("https://tapas.io/series/../x", None),
        ("not a url", None),
    ],
)  # fmt: skip
def test_resolve_url_cases(url, key):
    assert TapasAdapter().resolve_url(url) == key


# ---- work -------------------------------------------------------------------------------------
def test_work_mapping():
    a, http = make(routes={("GET", info_url()): fx("series-info.html", HTML)})
    w = a.get_work(KEY)
    assert w.title == "Groovy, Kinda"
    assert w.content_type == "comic" and w.reading_direction == "vertical"
    assert w.cover_url and w.cover_url.startswith("https://us-a.tapas.io/")
    assert w.description and w.description.startswith("Follow the misadventures")
    assert w.source_url == f"{BASE}/series/{KEY}"
    assert w.languages == ("en",)
    assert [c.url for c in http.calls] == [info_url()]
    assert http.calls[0].host_classes == ("site",)


def test_work_without_title_is_parse_error():
    a, _ = make(routes={("GET", info_url()): FakeResponse(body=b"<html></html>", media_type=HTML)})
    with pytest.raises(SourceError) as e:
        a.get_work(KEY)
    assert e.value.code == "parse_error"


def test_invalid_key_is_not_found_without_call():
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.get_work("a/b")
    assert e.value.code == "not_found" and http.calls == []


# ---- catalogue --------------------------------------------------------------------------------
def test_link_level_makes_no_catalog_request():
    a, http = make("link")
    r = a.list_units(KEY, "en")
    assert http.calls == []
    assert r.complete and len(r.units) == 1
    u = r.units[0]
    assert u.availability == "external" and u.external_url == f"{BASE}/series/{KEY}"
    assert u.unit_type == "one_shot"


def test_catalog_level_lists_episodes_in_order():
    a, http = make("catalog", catalog_routes())
    seen: list[int] = []
    r = a.list_units(
        KEY, "en", ticket=Ticket(Priority.INTERACTIVE), progress=lambda b: seen.append(len(b)) or True
    )
    assert r.complete and len(r.units) == 4
    first = r.units[0]
    assert first.source_key == "3477" and first.number == "1" and first.title == "NEW UNDERWEAR"
    assert first.availability == "external" and first.external_url == f"{BASE}/episode/3477"
    assert [u.source_key for u in r.units][:2] == ["3477", "3478"]
    assert seen == [4]
    assert [c.url for c in http.calls] == [eps_url(1), eps_url(2)]
    for c in http.calls:
        assert c.method == "GET" and c.host_classes == ("site",)
        assert c.headers["Accept"] == "application/json"
        assert c.headers["X-Requested-With"] == "XMLHttpRequest"
        assert c.headers["Referer"] == f"{BASE}/series/{KEY}"


def test_catalog_pages_beyond_interactive_run_in_background(monkeypatch):
    monkeypatch.setattr(defaults, "CATALOG_INTERACTIVE_PAGES", 1)
    body = (FIX / "episodes.json").read_text()
    page2 = re.sub(r"(data-id=\\\")(\d+)", lambda m: f"{m.group(1)}9{m.group(2)}", body)
    routes = {
        ("GET", eps_url(1)): fx("episodes.json"),
        ("GET", eps_url(2)): FakeResponse(body=page2.encode(), media_type=JSON),
        ("GET", eps_url(3)): fx("episodes-empty.json"),
    }
    a, http = make("catalog", routes)
    r = a.list_units(KEY, "en", ticket=Ticket(Priority.INTERACTIVE))
    assert len(r.units) == 8 and r.complete
    assert [c.priority for c in http.calls] == [
        Priority.INTERACTIVE,
        Priority.BACKGROUND,
        Priority.BACKGROUND,
    ]


def test_progress_false_stops_early():
    a, http = make("catalog", catalog_routes())
    r = a.list_units(KEY, "en", progress=lambda b: False)
    assert r.stopped_early and not r.complete and len(http.calls) == 1


def test_later_page_failure_keeps_partial_incomplete():
    a, http = make("catalog", {("GET", eps_url(1)): fx("episodes.json")})
    http.fail(eps_url(2), "timeout")
    r = a.list_units(KEY, "en")
    assert len(r.units) == 4 and not r.complete


def test_first_page_failure_raises():
    a, http = make("catalog")
    http.fail(eps_url(1), SourceError("rate_limited", "x"))
    with pytest.raises(SourceError) as e:
        a.list_units(KEY, "en")
    assert e.value.code == "rate_limited"


def test_robots_closing_the_episode_list_falls_back_to_the_link_unit():
    a, http = make("read")
    http.fail(eps_url(1), SourceError("robots_disallowed", "x"))
    r = a.list_units(KEY, "en")
    assert r.complete and [u.availability for u in r.units] == ["external"]
    assert r.units[0].external_url == f"{BASE}/series/{KEY}"


def test_wait_or_pay_episode_is_external_and_never_fetched():
    routes = {**catalog_routes("episodes-locked.json")}
    a, http = make("read", routes)
    r = a.list_units(KEY, "en")
    by = {u.source_key: u for u in r.units}
    assert by["3477"].availability == "available"
    for locked in ("3478", "3479", "3480"):  # wait-or-pay, wait-until-free, charging
        assert by[locked].availability == "external"
        assert by[locked].external_url == f"{BASE}/episode/{locked}"
    calls_before = len(http.calls)
    for locked in ("3478", "3479", "3480"):
        with pytest.raises(SourceError) as e:
            a.page_descriptor(locked, ticket=Ticket(Priority.VIEW))
        assert e.value.code == "capability"
    assert len(http.calls) == calls_before
    assert all("/episode/" not in c.url for c in http.calls)


def test_catalog_level_marks_every_episode_external():
    a, _ = make("catalog", catalog_routes("episodes-locked.json"))
    assert {u.availability for u in a.list_units(KEY, "en").units} == {"external"}


# ---- pages (read) -----------------------------------------------------------------------------
def ep_url(i: str = "3477") -> str:
    return f"{BASE}/episode/{i}"


def test_pages_refused_below_read():
    for level in ("link", "catalog"):
        a, http = make(level)
        with pytest.raises(SourceError) as e:
            a.page_descriptor("3477", ticket=Ticket(Priority.VIEW))
        assert e.value.code == "capability" and http.calls == []


def test_descriptor_from_episode():
    a, http = make("read", {("GET", ep_url()): fx("episode.html", HTML)})
    d = a.page_descriptor("3477", ticket=Ticket(Priority.VIEW))
    assert len(d.items) >= 6 and d.quality == "orig" and d.unit_key == "3477"
    assert all(i.startswith("/c/") and "?" not in i for i in d.items)  # stable paths, no signed token
    d2 = a.page_descriptor("3477", ticket=Ticket(Priority.VIEW))
    assert d.version == d2.version and len(d.version) == 12
    assert http.calls[0].host_classes == ("site",)


def test_descriptor_without_images_is_unavailable():
    a, _ = make(
        "read", {("GET", ep_url()): FakeResponse(body=b"<html><body></body></html>", media_type=HTML)}
    )
    with pytest.raises(SourceError) as e:
        a.page_descriptor("3477", ticket=Ticket(Priority.VIEW))
    assert e.value.code == "unavailable"


def _png() -> FakeResponse:
    return FakeResponse(body=b"\x89PNG....", media_type="image/png")


def test_fetch_page_sends_episode_referer_on_images_class(monkeypatch):
    a, http = make("read", {("GET", ep_url()): fx("episode.html", HTML)})
    monkeypatch.setattr(a, "_now_epoch", lambda: 1789930000.0)  # before the fixture token's exp
    d = a.page_descriptor("3477", ticket=Ticket(Priority.VIEW))
    signed = re.search(r'data-src="([^"]+)"', (FIX / "episode.html").read_text())
    assert signed
    url = signed.group(1).replace("&amp;", "&")
    http.add("GET", url, _png())
    img = a.fetch_page("3477", d, 0, ticket=Ticket(Priority.VIEW))
    assert img.media_type == "image/png"
    c = http.calls[-1]
    assert c.url == url and c.host_classes == ("images",)
    assert c.headers == {"Referer": ep_url()}
    assert len(http.calls) == 2  # descriptor + image: no second episode fetch while the token is fresh


def test_fetch_page_refetches_episode_when_token_expired(monkeypatch):
    a, http = make("read", {("GET", ep_url()): fx("episode.html", HTML)})
    monkeypatch.setattr(a, "_now_epoch", lambda: 1789930000.0)
    d = a.page_descriptor("3477", ticket=Ticket(Priority.VIEW))
    monkeypatch.setattr(a, "_now_epoch", lambda: 1789999999.0)  # after exp
    http.routes = {k: v for k, v in http.routes.items()}
    signed = [
        m.replace("&amp;", "&") for m in re.findall(r'data-src="([^"]+)"', (FIX / "episode.html").read_text())
    ]
    http.add("GET", signed[0], _png())
    a.fetch_page("3477", d, 0, ticket=Ticket(Priority.VIEW))
    assert [c.url for c in http.calls].count(ep_url()) == 2


def test_fetch_page_range_and_off_host():
    a, _ = make("read")
    d = PageDescriptor("3477", "v", "orig", ("/c/ab/x.png",), "2026-01-01T00:00:00Z")
    with pytest.raises(SourceError) as e:
        a.fetch_page("3477", d, 5, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "not_found"
    bad = PageDescriptor("3477", "v", "orig", ("https://evil.example/x.png",), "2026-01-01T00:00:00Z")
    with pytest.raises(SourceError) as e2:
        a.fetch_page("3477", bad, 0, ticket=Ticket(Priority.VIEW))
    assert e2.value.code == "forbidden_host"


def test_off_host_image_is_forbidden_for_that_index_only():
    html = (
        '<img class="content__img" data-src="https://us-a.tapas.io/c/aa/1.png?__token__=exp=1~acl=/c/aa/1.png*~hmac=z">'
        '<img class="content__img" data-src="https://evil.example/c/bb/2.png">'
    )
    a, _ = make("read", {("GET", ep_url("9")): FakeResponse(body=html.encode(), media_type=HTML)})
    d = a.page_descriptor("9", ticket=Ticket(Priority.VIEW))
    assert len(d.items) == 2
    with pytest.raises(SourceError) as e:
        a.fetch_page("9", d, 1, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "forbidden_host"


def test_fetch_cover_checks_host():
    a, http = make("link", {("GET", "https://us-a.tapas.io/sa/x.jpg"): _png()})
    assert a.fetch_cover("https://us-a.tapas.io/sa/x.jpg", ticket=Ticket(Priority.INTERACTIVE)).data
    assert http.calls[0].host_classes == ("images",)
    with pytest.raises(SourceError) as e:
        a.fetch_cover("https://evil.example/x.jpg", ticket=Ticket(Priority.INTERACTIVE))
    assert e.value.code == "forbidden_host"


def test_no_book_files_and_status():
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.book_file("1")
    assert e.value.code == "capability"
    assert a.status() == ("ok", None)
    assert TapasAdapter().status()[0] == "unavailable"


def test_no_adapter_sets_user_agent_or_cookie():
    src = (Path(__file__).resolve().parents[3] / "oneshelf" / "sources" / "tapas.py").read_text().lower()
    for bad in ("user-agent", "cookie", "sec-", "impersonate", "httpx", "curl_cffi"):
        assert bad not in src


# ---- bounded memory (phase-2 LATER 3) ----------------------------------------------------------
def test_remembered_sets_are_bounded():
    from oneshelf.sources import tapas

    a, _ = make("read")
    for i in range(tapas._MAX_REMEMBERED * 2):
        a._remember_locked(str(10_000 + i))
        a._remember_signed(str(10_000 + i), {"/c/x.jpg": "https://x/y"})
    assert len(a._locked) <= tapas._MAX_REMEMBERED and len(a._signed) <= tapas._MAX_REMEMBERED
    newest = str(10_000 + tapas._MAX_REMEMBERED * 2 - 1)
    assert newest in a._locked and newest in a._signed  # the newest are kept, the oldest dropped
    assert "10000" not in a._locked and "10000" not in a._signed


def test_a_locked_episode_stays_unfetchable_while_remembered():
    a, http = make("read", {**catalog_routes("episodes-locked.json")})
    a.list_units(KEY, "en")
    with pytest.raises(SourceError):
        a.page_descriptor("3478", ticket=Ticket(Priority.VIEW))
    assert not any("/episode/" in c.url for c in http.calls)
