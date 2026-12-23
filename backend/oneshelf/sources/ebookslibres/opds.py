"""One OPDS (Atom) page of ``/opds/``: its books and the further catalogue pages it links to.

The XML is untrusted: parsed with defusedxml, DTDs refused. Only ``https://www.ebooksgratuits.com/opds/*.php``
links are ever returned for following.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from defusedxml import ElementTree as SafeET  # type: ignore[import-untyped]  # no stubs; same as epub.py

from oneshelf.sources.base import SourceError

ORIGIN = "https://www.ebooksgratuits.com"
HOST = "www.ebooksgratuits.com"
BOOK_ID = re.compile(r"^[1-9][0-9]{0,8}\Z")
_ATOM = "{http://www.w3.org/2005/Atom}"
_LANGUAGE = "{http://purl.org/dc/terms/}language"
_ACQUISITION = "http://opds-spec.org/acquisition"
_PAGE_PATH = re.compile(r"^/opds/[A-Za-z0-9_-]{1,60}\.php$")
# the site's mark for texts that are not free (private use only); never offered
_CONTEMPORARY = re.compile(r"auteurs?[\s_-]*contemporains?", re.IGNORECASE)
_TAGS = re.compile(r"<[^>]*>")


@dataclass(frozen=True)
class Book:
    id: str
    title: str
    author: str  # as listed
    description: str
    language: str
    hidden: bool  # marked "auteur contemporain"


@dataclass(frozen=True)
class Page:
    books: tuple[Book, ...]
    links: tuple[tuple[str, bool], ...]  # (catalogue page, its books are contemporary authors')


def _on_site(href: str, base: str) -> str | None:
    """``href`` as an https URL on the site (old entries say ``http``), or None."""
    try:
        parts = urlsplit(urljoin(base, href.strip()))
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or port is not None or parts.username is not None:
        return None
    if (parts.hostname or "").lower() != HOST or ".." in parts.path:
        return None
    return parts._replace(scheme="https", netloc=HOST, fragment="").geturl()


def _catalogue_link(href: str, base: str) -> str | None:
    url = _on_site(href, base)
    if url is None or "{" in url:
        return None
    parts = urlsplit(url)
    if not _PAGE_PATH.match(parts.path) or parse_qs(parts.query).get("mode") == ["search"]:
        return None
    return url


def _plain(text: str) -> str:
    return " ".join(html.unescape(_TAGS.sub(" ", text)).split())


def _epub_id(links: list[Any], base: str) -> str | None:
    for link in links:
        if not link.get("rel", "").startswith(_ACQUISITION):
            continue
        url = _on_site(link.get("href", ""), base)
        if url is None:
            continue
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        pid = query.get("id", [""])[0]
        if parts.path == "/newsendbook.php" and query.get("format") == ["epub"] and BOOK_ID.match(pid):
            return pid
    return None


def parse(text: str, url: str) -> Page:
    try:
        root = SafeET.fromstring(text, forbid_dtd=True)
    except (SafeET.ParseError, ValueError) as e:  # defusedxml's errors subclass ValueError
        raise SourceError("parse_error", "not an OPDS feed") from e
    if root.tag != f"{_ATOM}feed":
        raise SourceError("parse_error", "not an OPDS feed")
    books: list[Book] = []
    links: list[tuple[str, bool]] = []
    for link in root.findall(f"{_ATOM}link"):
        if link.get("rel") == "next" and (nxt := _catalogue_link(link.get("href", ""), url)):
            links.append((nxt, False))
    for entry in root.findall(f"{_ATOM}entry"):
        entry_links = entry.findall(f"{_ATOM}link")
        title = _plain(entry.findtext(f"{_ATOM}title") or "")
        words = [*entry.itertext()]
        words += [c.get(a, "") for c in entry.findall(f"{_ATOM}category") for a in ("term", "label")]
        contemporary = bool(_CONTEMPORARY.search(" ".join(words)))
        if not any(x.get("rel", "").startswith(_ACQUISITION) for x in entry_links):
            # a navigation entry; a book's own "same author" link (rel=related) is not followed
            for x in entry_links:
                if "atom" in x.get("type", "") and (target := _catalogue_link(x.get("href", ""), url)):
                    links.append((target, contemporary))
            continue
        pid = _epub_id(entry_links, url)
        if pid is None or not title:
            continue
        authors = [_plain(a.findtext(f"{_ATOM}name") or "") for a in entry.findall(f"{_ATOM}author")]
        books.append(
            Book(
                id=pid,
                title=title,
                author="; ".join(a for a in authors if a),
                description=_plain(entry.findtext(f"{_ATOM}content") or ""),
                language=(entry.findtext(_LANGUAGE) or "fr").strip().lower().split("-")[0] or "fr",
                hidden=contemporary,
            )
        )
    return Page(tuple(books), tuple(links))
