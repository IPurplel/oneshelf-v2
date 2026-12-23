"""Factbook values carry HTML markup and entities. They are untrusted data: only their text is kept."""

from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser

from oneshelf.core.text import normalize_key

_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_BREAKS = frozenset({"br", "p", "div", "li", "ul", "ol", "tr"})
_DROPPED = frozenset({"script", "style"})


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROPPED:
            self._skip += 1
        elif tag in _BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROPPED:
            self._skip = max(0, self._skip - 1)
        elif tag in _BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def paragraphs(value: object) -> list[str]:
    """The plain-text paragraphs of one JSON value (markup stripped, entities decoded; not escaped)."""
    if not isinstance(value, str | int | float):
        return []
    parser = _Text()
    parser.feed(str(value))
    parser.close()
    text = _BAD.sub("", "".join(parser.parts))
    return [line for line in (" ".join(x.split()) for x in text.split("\n")) if line]


def fold(text: str) -> str:
    """Search form: ``normalize_key``, and accents dropped ("Cote" finds "Côte")."""
    decomposed = unicodedata.normalize("NFD", normalize_key(text))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def plain(value: object) -> str:
    return " ".join(paragraphs(value))
