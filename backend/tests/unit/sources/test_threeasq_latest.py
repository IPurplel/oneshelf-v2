"""3asq `latest` (E43): `/manga/?m_orderby=latest`, `/manga/page/{p}/?m_orderby=latest` (robots V-6)."""

from __future__ import annotations

import pytest

from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.threeasq import ThreeAsqAdapter
from tests.unit.sources.test_threeasq import BASE, fx, html, make

URL1 = f"{BASE}/manga/?m_orderby=latest"


def url(page: int) -> str:
    return URL1 if page == 1 else f"{BASE}/manga/page/{page}/?m_orderby=latest"


def test_latest_is_a_declared_capability() -> None:
    assert "latest" in ThreeAsqAdapter().info.capabilities


def test_page_1_url_class_and_interactive_priority() -> None:
    a, http = make({("GET", URL1): fx("latest.html")})
    a.latest(1)
    assert [c.url for c in http.calls] == [URL1]
    assert http.calls[0].host_classes == ("site",)
    assert http.calls[0].priority == Priority.INTERACTIVE


def test_later_pages_use_the_paged_path_and_a_ticket_is_honoured() -> None:
    a, http = make({("GET", url(3)): fx("latest.html")})
    a.latest(3, ticket=Ticket(Priority.PREFETCH))
    assert [c.url for c in http.calls] == [url(3)]
    assert http.calls[0].priority == Priority.PREFETCH


def test_cards_map_like_search_listings() -> None:
    a, _ = make({("GET", URL1): fx("latest.html")})
    res = a.latest(1)
    assert len(res.items) == 4
    first = res.items[0]
    assert first.source_key == "wistoria-wand-and-sword"
    assert first.title == "WISTORIA: WAND AND SWORD"  # the badge link to x.com is not the title
    assert first.languages == ("ar",)
    assert first.source_url == f"{BASE}/manga/wistoria-wand-and-sword/"
    assert first.cover_url and first.cover_url.startswith(f"{BASE}/wp-content/uploads/2026/06/")
    assert first.content_rating is None
    keys = [i.source_key for i in res.items]
    assert len(set(keys)) == 4 and "kengan-omega" in keys


def test_a_series_without_a_cover_is_kept_with_no_cover_url() -> None:
    a, _ = make({("GET", URL1): fx("latest.html")})
    last = a.latest(1).items[-1]
    assert last.cover_url is None and last.title and last.source_key


@pytest.mark.parametrize(("page", "expected"), [(1, 2), (9, 10), (10, None)])
def test_next_page_from_the_next_link_capped_at_the_latest_page_bound(
    page: int, expected: int | None
) -> None:
    body = (
        '<div class="page-item-detail"><div class="item-summary"><div class="post-title"><h3>'
        '<a href="https://3asq.online/manga/a/">A</a></h3></div></div></div>'
        '<div class="wp-pagenavi"><a class="nextpostslink" href="x">»</a></div>'
    )
    a, _ = make({("GET", url(page)): html(body)})
    assert a.latest(page).next_page == expected


def test_no_cards_is_an_empty_page_and_a_failure_propagates() -> None:
    a, _ = make({("GET", URL1): html("<html><body>لا شيء</body></html>")})
    res = a.latest(1)
    assert res.items == () and res.next_page is None
    b, http = make()
    http.fail(URL1, SourceError("robots_disallowed", "robots"))
    with pytest.raises(SourceError) as e:
        b.latest(1)
    assert e.value.code == "robots_disallowed"
