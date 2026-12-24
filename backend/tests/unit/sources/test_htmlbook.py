"""The shared HTML-to-EPUB reading of a book page."""

from __future__ import annotations

import pytest

from oneshelf.sources import html as h
from oneshelf.sources import htmlbook


def _read(source: str) -> htmlbook.Page:
    body = h.parse(source).body
    assert body is not None
    return htmlbook.Page(tuple(htmlbook._blocks(body)))


def test_a_sentence_outside_any_paragraph_stays_in_one_piece() -> None:
    page = _read(
        "<body>adieu the <i>lively nonsense</i> of<br>wit <!-- x -->&amp; more<p>next</p>"
        "<br><i>alone</i></body>"
    )
    html = [b.html for b in page.blocks]
    assert html[0].replace("  ", " ") == "<p>adieu the <i>lively nonsense</i> of<br/>wit &amp; more</p>"
    assert html[1:] == ["<p>next</p>", "<br/>", "<p><i>alone</i></p>"]


def test_a_long_book_inside_one_wrapper_is_still_split(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(htmlbook, "_SPLIT_AT_HEADING", 20)
    page = _read(
        "<body><div><div><h2>One</h2><p>first chapter text</p><h2>Two</h2><p>second</p></div></div>"
        "<div>loose words <i>kept</i> together, however long</div></body>"
    )
    assert [b.heading for b in page.blocks] == ["One", None, "Two", None, None]
    assert page.blocks[-1].html == "<p>loose words <i>kept</i> together, however long</p>"
