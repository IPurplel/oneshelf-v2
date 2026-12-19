from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.webtoon import WebtoonAdapter, host_classes_from_defaults
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "webtoon"
WWW = "https://www.webtoons.com"
API = "https://m.webtoons.com/api/v1/webtoon/95/episodes?pageSize=30&cursor="
HTML = "text/html; charset=UTF-8"
LIST_URL = f"{WWW}/en/fantasy/tower-of-god/list?title_no=95"
FALLBACK_URL = f"{WWW}/en/episodeList?titleNo=95"


def fx(name: str, media: str = "application/json") -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=media)


def make(access: str = "link", routes: dict[tuple[str, str], FakeResponse] | None = None):
    a = WebtoonAdapter()
    http = FakeSourceHttp(routes or {}, classes=a.host_classes)
    a.bind_http(http)
    a.configure({"access": access})
    return a, http


def api_routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", API + "0"): fx("episodes.json"),
        ("GET", API + "30"): fx("episodes-2.json"),
        ("GET", API + "60"): fx("episodes-3.json"),
        ("GET", API + "90"): fx("episodes-empty.json"),
    }


@pytest.mark.parametrize(
    "url",
    [
        LIST_URL,
        "https://m.webtoons.com/en/fantasy/tower-of-god/list?title_no=95",
        f"{WWW}/en/fantasy/tower-of-god/season-1-ep-2/viewer?title_no=95&episode_no=3",
        f"{WWW}/en/fantasy/tower-of-god/list?title_no=95&utm=x",
    ],
)
def test_resolve_url_same_key(url: str) -> None:
    assert WebtoonAdapter().resolve_url(url) == "en:95"


@pytest.mark.parametrize(
    "url",
    [
        f"{WWW}/en/search?keyword=tower",
        "https://example.com/en/fantasy/x/list?title_no=95",
        "http://www.webtoons.com/en/fantasy/x/list?title_no=95",
        f"{WWW}/xx/fantasy/x/list?title_no=95",
        f"{WWW}/en/fantasy/x/list",
        f"{WWW}/en/fantasy/x/list?title_no=abc",
        "not a url",
    ],
)
def test_resolve_url_rejects(url: str) -> None:
    assert WebtoonAdapter().resolve_url(url) is None


def test_info_and_host_classes() -> None:
    a = WebtoonAdapter()
    assert a.info.id == "webtoon"
    assert a.info.access_levels == ("link", "catalog")
    assert host_classes_from_defaults() == a.host_classes
    assert {c.name for c in a.host_classes} == {"site", "api", "m-site", "images"}


def test_capabilities_follow_access_level() -> None:
    a = WebtoonAdapter()
    for level in ("link", "catalog", "read"):
        a.configure({"access": level})
        assert "search" not in a.info.capabilities
    a.configure({"access": "read"})  # not built (O-11): behaves like catalog, no pages advertised
    assert "pages" not in a.info.capabilities
    a.configure({"access": "link"})
    assert a.info.progressive_catalog is False
    a.configure({"access": "catalog"})
    assert a.info.progressive_catalog is True
    with pytest.raises(ValueError):
        a.configure({"access": "x"})
    with pytest.raises(ValueError):
        a.configure({"other": 1})


def test_search_is_never_offered() -> None:
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.search("tower", 1, languages=["en"])
    assert e.value.code == "capability"
    with pytest.raises(SourceError) as e2:
        a.latest(1)
    assert e2.value.code == "capability"
    assert http.calls == []


def test_work_mapping_uses_pasted_path_and_no_page_param() -> None:
    a, http = make(routes={("GET", LIST_URL): fx("list.html", HTML)})
    assert a.resolve_url(LIST_URL) == "en:95"
    w = a.get_work("en:95")
    assert w.title == "Tower of God"
    assert w.cover_url and w.cover_url.startswith("https://swebtoon-phinf.pstatic.net/")
    assert w.content_type == "comic"
    assert w.reading_direction == "vertical"
    assert w.languages == ("en",)
    assert w.source_url == LIST_URL
    assert [c.url for c in http.calls] == [LIST_URL]
    assert "page=" not in http.calls[0].url
    assert http.calls[0].host_classes == ("site",)


def test_work_without_pasted_url_uses_episode_list_form() -> None:
    a, http = make(routes={("GET", FALLBACK_URL): fx("list.html", HTML)})
    w = a.get_work("en:95")
    assert w.source_url == FALLBACK_URL
    assert "page=" not in http.calls[0].url


def test_work_age_gate_is_unavailable() -> None:
    gate = FakeResponse(body=b"<html><body><div class='age_gate'>login</div></body></html>", media_type=HTML)
    a, _ = make(routes={("GET", FALLBACK_URL): gate})
    with pytest.raises(SourceError) as e:
        a.get_work("en:95")
    assert e.value.code == "unavailable"


@pytest.mark.parametrize("key", ["95", "xx:95", "en:abc", "en:95:1", "en:../x"])
def test_invalid_keys_are_not_found(key: str) -> None:
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.get_work(key)
    assert e.value.code == "not_found"
    assert http.calls == []


def test_link_level_makes_no_catalog_request() -> None:
    a, http = make("link")
    a.resolve_url(LIST_URL)
    r = a.list_units("en:95", "en")
    assert http.calls == []
    assert r.complete is True
    [u] = r.units
    assert u.source_key == "series"
    assert u.unit_type == "one_shot"
    assert u.availability == "external"
    assert u.external_url == LIST_URL


def test_catalog_level_lists_episodes_in_order() -> None:
    a, http = make("catalog", api_routes())
    batches: list[int] = []
    r = a.list_units("en:95", "en", progress=lambda b: batches.append(len(b)) or True)
    assert r.complete is True
    assert r.units[0].source_key == "1"
    assert r.units[0].number == "0"
    assert r.units[0].volume == "1"
    assert r.units[0].title == "[Season 1] Ep. 0"
    assert r.units[0].published_at == "2014-07-01T01:00:00.000Z"
    assert (
        r.units[0].external_url
        == f"{WWW}/en/fantasy/tower-of-god/season-1-ep-0/viewer?title_no=95&episode_no=1"
    )
    assert [u.source_key for u in r.units] == ["1", "2", "3", "4", "645", "646", "647", "648"]
    assert {u.availability for u in r.units} == {"external"}
    assert batches == [5, 2, 1]  # once per non-empty page
    assert [c.url for c in http.calls] == [API + c for c in ("0", "30", "60", "90")]
    assert all(c.host_classes == ("api",) for c in http.calls)
    assert all(c.headers.get("Accept") == "application/json" for c in http.calls)
    prios = [c.priority for c in http.calls]
    assert prios[:2] == [Priority.INTERACTIVE] * 2
    assert prios[2:] == [Priority.BACKGROUND] * 2


def test_catalog_stops_when_cursor_absent() -> None:
    routes = {
        ("GET", API + "0"): FakeResponse.json(
            {
                "result": {
                    "episodeList": [
                        {
                            "episodeNo": 1,
                            "episodeTitle": "Ep. 1",
                            "viewerLink": "/en/a/b/c/viewer?title_no=95&episode_no=1",
                            "exposureDateMillis": 0,
                        }
                    ]
                }
            }
        )
    }
    a, http = make("catalog", routes)
    r = a.list_units("en:95", "en")
    assert r.complete is True and len(http.calls) == 1


def test_catalog_progress_can_stop_early() -> None:
    a, http = make("catalog", api_routes())
    r = a.list_units("en:95", "en", progress=lambda b: False)
    assert r.stopped_early is True and r.complete is False
    assert len(http.calls) == 1


def test_catalog_later_page_failure_is_incomplete() -> None:
    routes = api_routes()
    del routes[("GET", API + "30")]
    a, http = make("catalog", routes)
    http.fail(API + "30", SourceError("unavailable", "x"))
    r = a.list_units("en:95", "en")
    assert r.complete is False and len(r.units) == 5


def test_catalog_robots_disallow_falls_back_to_link_unit() -> None:
    a, http = make("catalog", {})
    a.resolve_url(LIST_URL)
    http.fail(API + "0", SourceError("robots_disallowed", "/api/"))
    r = a.list_units("en:95", "en")
    [u] = r.units
    assert u.source_key == "series" and u.availability == "external" and u.external_url == LIST_URL
    assert r.complete is True


def test_locked_episode_is_external_and_never_fetched() -> None:
    a, http = make("read", api_routes())
    r = a.list_units("en:95", "en")
    locked = next(u for u in r.units if u.source_key == "647")
    assert locked.availability == "external"
    n = len(http.calls)
    with pytest.raises(SourceError) as e:
        a.page_descriptor("en:95:647", ticket=Ticket(Priority.VIEW))
    assert e.value.code == "capability"
    assert len(http.calls) == n


def test_read_is_not_built_yet() -> None:
    a, http = make("read", api_routes())
    r = a.list_units("en:95", "en")
    assert {u.availability for u in r.units} == {"external"}
    desc = PageDescriptor("en:95:1", "v", "orig", ("x",), "t")
    with pytest.raises(SourceError) as e:
        a.fetch_page("en:95:1", desc, 0, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "capability"
    assert http.calls == [] or all("/api/" in c.url for c in http.calls)


def test_fetch_cover_only_on_allowed_hosts() -> None:
    url = "https://swebtoon-phinf.pstatic.net/a/95.jpg?type=crop540_540"
    a, http = make(routes={("GET", url): FakeResponse(body=b"\xff\xd8\xff", media_type="image/jpeg")})
    img = a.fetch_cover(url, ticket=Ticket(Priority.INTERACTIVE))
    assert img.data == b"\xff\xd8\xff"
    assert http.calls[0].host_classes == ("images",)
    assert http.calls[0].headers == {"Referer": f"{WWW}/"}
    with pytest.raises(SourceError) as e:
        a.fetch_cover("https://evil.example/x.jpg", ticket=Ticket(Priority.INTERACTIVE))
    assert e.value.code == "forbidden_host"


def test_no_adapter_sets_user_agent_or_cookie() -> None:
    a, http = make("catalog", {**api_routes(), ("GET", LIST_URL): fx("list.html", HTML)})
    a.resolve_url(LIST_URL)
    a.get_work("en:95")
    a.list_units("en:95", "en")
    for c in http.calls:
        assert not {k.lower() for k in c.headers} & {"user-agent", "cookie"}


def test_unbound_is_unavailable() -> None:
    a = WebtoonAdapter()
    assert a.status()[0] == "unavailable"
    with pytest.raises(SourceError):
        a.get_work("en:95")
    assert defaults.WEBTOON_LANGS
