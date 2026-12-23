"""گنجور · Ganjoor: classical Persian poetry and prose, as EPUB files built here (CC BY-NC-SA 4.0).

Plain HTTP through the injected ``HttpClientLike``, using the public REST API on api.ganjoor.net. A work is a
category: one of the books of ``/book-catalog``, or a poet's whole collection (the poet's root category). The API
has no usable title search, so the two lists are kept in memory for ``GANJOOR_LIST_TTL_S`` and searched locally.

A unit is one category's own poems, so a work with sections has one unit (one EPUB) per section, listed from the
poet's category tree in one request. A category listing carries only the verse sections of a poem, so where a
listing shows that a poem holds prose, the category's poems are read in full: in bulk through the poem search, and
one by one for the few it does not return. See ``docs/source-ledger/ganjoor.md``.
"""

from __future__ import annotations

import re
import threading
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.core.text import normalize_key
from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    HttpClientLike,
    Listing,
    PageDescriptor,
    Priority,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

SITE = "https://ganjoor.net"
ORIGIN = "https://api.ganjoor.net"
_API = f"{ORIGIN}/api/ganjoor"
_HOST = "api.ganjoor.net"
_SITE_HOST = "ganjoor.net"
_POETS_URL = f"{_API}/poets"
_BOOKS_URL = f"{_API}/book-catalog"
_POEM_QUERY = (
    "catInfo=false&catPoems=false&rhymes=false&recitations=false&images=false&songs=false"
    "&comments=false&verseDetails=false&navigation=false&relatedpoems=false"
)
_RECHECK_S = 600.0
_KEY = re.compile(r"^c(\d{1,9})\Z")
_PATH = re.compile(r"^(?:/[a-z0-9_-]{1,100}){1,8}\Z")
_FILE_URL = re.compile(rf"^{re.escape(_API)}/cat/(\d{{1,9}})\?poems=true&mainSections=true\Z")
_COVER_PATH = re.compile(r"^/api/ganjoor/poet/image/[a-z0-9_-]{1,100}\.(?:gif|png)\Z")
_SPLIT_CHARS = 60_000
_HEMISTICH = "\u2003\u2003"  # as the Wikisource verse lines are set
_CREDIT = "گنجور (Ganjoor)"
_LICENCE = "CC BY-NC-SA 4.0"
_DATASET = "https://github.com/ganjoor/ganjoor-data"  # its README asks for this link with the credit

Block = tuple[str, str]  # ("v", verse line) or ("p", prose paragraph)


@dataclass(frozen=True, slots=True)
class _Row:
    key: str
    title: str
    poet: str
    path: str
    cover: str | None
    title_key: str
    search_key: str


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _list(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _fold(s: str) -> str:
    """Search key: Arabic and Persian letter forms are one letter, and the zero-width non-joiner is ignored."""
    return normalize_key(s.replace("ي", "ی").replace("ى", "ی").replace("ك", "ک").replace("\u200c", ""))


def _page_url(path: str) -> str:
    return SITE + path if _PATH.match(path) else f"{SITE}/"


def _cover(value: Any) -> str | None:
    path = _str(value)
    return ORIGIN + path if _COVER_PATH.match(path) else None


def _row(cat: int, title: str, poet: str, path: str, cover: str | None) -> _Row:
    title_key = _fold(title)
    return _Row(
        f"c{cat}",
        title,
        poet,
        path,
        cover,
        title_key,
        f"{title_key} {_fold(poet)} {path.replace('/', ' ')}",
    )


def _rows(poets: Any, books: Any) -> tuple[_Row, ...]:
    """The collections of the poets (first), then the books."""
    rows: list[_Row] = []
    covers: dict[int, str | None] = {}
    for p in _list(poets):
        poet_id, cat, nick = _int(p.get("id")), _int(p.get("rootCatId")), _str(p.get("nickname"))
        if poet_id is None or cat is None or not nick or p.get("published") is False:
            continue
        covers[poet_id] = _cover(p.get("imageUrl"))
        rows.append(_row(cat, f"آثار {nick}", nick, _str(p.get("fullUrl")), covers[poet_id]))
    for b in _list(books):
        cat, name = _int(b.get("id")), _str(b.get("name"))
        if cat is None or not name:
            continue
        cover = covers.get(_int(b.get("poetId")) or 0)
        rows.append(_row(cat, name, _str(b.get("poetName")), _str(b.get("fullUrl")), cover))
    return tuple(rows)


def _listing(r: _Row) -> Listing:
    return Listing(
        source_key=r.key,
        title=r.title,
        creator=r.poet or None,
        content_type="book",
        original_language="fa",
        languages=("fa",),
        cover_url=r.cover,
        source_url=_page_url(r.path),
    )


def _cat_id(key: str) -> int:
    m = _KEY.fullmatch(key) if isinstance(key, str) else None
    if m is None:
        raise SourceError("not_found", "not a Ganjoor book")
    return int(m.group(1))


def _meta_url(cat: int) -> str:
    return f"{_API}/cat/{cat}?poems=false"


def _full_url(cat: int) -> str:
    return f"{_API}/cat/{cat}?poems=true&mainSections=true"


def _poem_url(poem: int) -> str:
    return f"{_API}/poem/{poem}?{_POEM_QUERY}"


def _tree_url(poet: int) -> str:
    return f"{_API}/search-category-tree/{poet}"


def _bulk_url(poet: int, cat: int, page: int) -> str:
    """The poem search for the letter alef inside a category: it answers whole poems, many at a time."""
    size = defaults.GANJOOR_BULK_PAGE_SIZE
    return f"{_API}/poems/search?term=%D8%A7&poetId={poet}&catId={cat}&PageNumber={page}&PageSize={size}"


def _sections(tree: Any, root: int, hidden: set[int]) -> list[tuple[int, str]]:
    """The categories with poems of their own under ``root`` (itself included), depth first: id and the titles from
    below the root down to it. ``hidden`` categories are left out with all they hold."""
    nodes = {i: n for n in _list(tree) if (i := _int(n.get("id"))) is not None}
    children: dict[int, list[int]] = {}
    for i, node in nodes.items():
        parent = _int(node.get("parentId"))
        if parent is not None:
            children.setdefault(parent, []).append(i)
    out: list[tuple[int, str]] = []
    stack: list[tuple[int, tuple[str, ...]]] = [(root, ())] if root in nodes else []
    seen: set[int] = set()
    while stack:
        i, path = stack.pop()
        if i in seen:
            continue
        seen.add(i)
        if nodes[i].get("hasDirectPoems") is True:
            out.append((i, " » ".join(path) or _str(nodes[i].get("title"))))
        stack.extend(
            (c, (*path, _str(nodes[c].get("title"))))
            for c in reversed(children.get(i, []))
            if c not in hidden
        )
    return out


# ---- text ------------------------------------------------------------------------------------
def _blocks(markup: Any) -> list[Block]:
    """A poem's ``htmlText`` as blocks: ``div.n`` is prose, every other ``div`` is verse (``div.b`` holds the two
    hemistichs of a couplet). The markup is parsed as data; only its text is kept."""
    if not isinstance(markup, str) or not markup:
        return []
    doc = h.parse(markup)
    for node in doc.css("script, style"):
        node.decompose()
    out: list[Block] = []
    for div in doc.css("body > div") or []:
        classes = (div.attributes.get("class") or "").split()
        lines = [t for p in div.css("p") if (t := h.text(p))] or [t for t in (h.text(div),) if t]
        if "n" in classes:
            out.extend(("p", line) for line in lines)
        elif "b" in classes and lines:
            out.append(("v", _HEMISTICH.join(lines)))
        else:
            out.extend(("v", line) for line in lines)
    if not out and doc.body is not None:
        out = [("p", t) for p in doc.css("p") if (t := h.text(p))]
    return out


def _letters(s: str) -> str:
    return "".join(c for c in _fold(s) if c.isalnum())


def _holds_prose(poem: Mapping[str, Any], sections: list[list[Block]]) -> bool:
    """A listing's excerpt is the poem's first line. When the verse sections do not start with it, the poem has
    text (prose) that the listing leaves out."""
    if not sections:
        return True
    start = _letters(_str(poem.get("excerpt")))[:20]
    return not _letters(" ".join(t for _, t in sections[0])).startswith(start)


# ---- EPUB ------------------------------------------------------------------------------------
_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
_CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html {_NS} lang="fa" xml:lang="fa" dir="rtl"><head><meta charset="utf-8"/>'
        f'<title>{escape(title)}</title></head><body dir="rtl">{body}</body></html>'
    )


def _render(blocks: list[Block]) -> str:
    out: list[str] = []
    in_verse = False
    for kind, text in blocks:
        if (kind == "v") != in_verse:
            out.append('<div class="verse">' if kind == "v" else "</div>")
            in_verse = not in_verse
        out.append(f"<p>{escape(text)}</p>")
    if in_verse:
        out.append("</div>")
    return "".join(out)


def _files(
    title: str, poems: list[tuple[str, list[Block]]], credit: str
) -> tuple[list[str], list[tuple[str, str]]]:
    """The poems in order, split between poems into several files when they grow large."""
    files: list[str] = []
    nav: list[tuple[str, str]] = [("s0001.xhtml", title)]
    buf = [f"<h1>{escape(title)}</h1>"]
    chars = 0

    def flush() -> None:
        nonlocal chars
        if buf:
            files.append("".join(buf))
            buf.clear()
        chars = 0

    for head, (poem_title, blocks) in enumerate(poems, 1):
        if chars >= _SPLIT_CHARS:
            flush()
        nav.append((f"s{len(files) + 1:04d}.xhtml#h{head}", poem_title))
        buf.append(f'<h2 id="h{head}">{escape(poem_title)}</h2>')
        buf.append(_render(blocks))
        chars += sum(len(t) for _, t in blocks) + len(poem_title)
    buf.append(f"<p>{escape(credit)}</p>")
    flush()
    return files, nav


def _write_epub(
    dest: Path,
    poems: list[tuple[str, list[Block]]],
    *,
    title: str,
    author: str,
    identifier: str,
    source_url: str,
) -> None:
    credit = f"{_CREDIT}، {_LICENCE}. {source_url} {_DATASET}"
    files, nav = _files(title, poems, credit)
    names = [f"s{i:04d}.xhtml" for i in range(1, len(files) + 1)]
    items = "".join(f'<li><a href="{escape(href)}">{escape(t)}</a></li>' for href, t in nav)
    manifest = "".join(
        f'<item id="s{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names, 1)
    )
    spine = "".join(f'<itemref idref="s{i}"/>' for i in range(1, len(names) + 1))
    creator = f"<dc:creator>{escape(author)}</dc:creator>" if author else ""
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" '
        'dir="rtl" xml:lang="fa"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:ganjoor:{escape(identifier)}</dc:identifier>'
        f"<dc:title>{escape(title)}</dc:title>{creator}<dc:language>fa</dc:language>"
        f"<dc:source>{escape(source_url)}</dc:source><dc:rights>{_LICENCE} ({_CREDIT})</dc:rights>"
        f'<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}</manifest><spine page-progression-direction="rtl">{spine}</spine></package>'
    )
    toc = _xhtml(title, f'<nav epub:type="toc" id="toc"><h1>{escape(title)}</h1><ol>{items}</ol></nav>')
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        entries = [
            ("META-INF/container.xml", _CONTAINER),
            ("OEBPS/content.opf", opf),
            ("OEBPS/nav.xhtml", toc),
        ]
        entries += [(f"OEBPS/{n}", _xhtml(title, body)) for n, body in zip(names, files, strict=True)]
        for name, data in entries:
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)


class GanjoorAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.GANJOOR_HOSTS, defaults.GANJOOR_CLASSES
        )
        self.info = SourceInfo(
            id="ganjoor",
            name="گنجور · Ganjoor",
            kinds=("book",),
            languages=("fa",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{SITE}/",
            attribution="Ganjoor — CC BY-NC-SA 4.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["ganjoor"],
            rating_scheme=None,
            book_format="epub",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._lock = threading.Lock()  # one list download at a time
        self._cache: tuple[_Row, ...] | None = None
        self._next_load = 0.0
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Ganjoor has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "Ganjoor has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Ganjoor unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    def _json(self, url: str, ticket: Ticket | Priority) -> Any:
        return self._call(lambda c: c.get_json(url, priority=ticket))

    # ---- the lists -------------------------------------------------------------------------
    def _works(self) -> tuple[_Row, ...]:
        """The cached lists, reloaded when older than the TTL. A failed reload keeps the old ones."""
        rows = self._cache
        if rows is not None and self._clock() < self._next_load:
            return rows
        with self._lock:
            if self._cache is not None and self._clock() < self._next_load:
                return self._cache
            try:
                poets = self._json(_POETS_URL, Priority.INTERACTIVE)
                books = self._json(_BOOKS_URL, Priority.INTERACTIVE)
                loaded = _rows(poets, books)
                if not loaded:
                    raise SourceError("parse_error", "the lists hold no books")
            except SourceError:
                if self._cache is None:
                    raise
                self._next_load = self._clock() + _RECHECK_S
                return self._cache
            self._cache = loaded
            self._next_load = self._clock() + defaults.GANJOOR_LIST_TTL_S
            return loaded

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if languages and "fa" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        q = query.strip()
        words = _fold(q).split()
        if not words:
            return SearchResult((), None)
        page = max(1, page)
        if q.startswith("https://"):
            key = self.resolve_url(q)
            found = [r for r in self._works() if r.key == key][:1]
        else:
            found = [r for r in self._works() if all(w in r.search_key for w in words)]
            phrase = " ".join(words)
            found.sort(key=lambda r: not r.title_key.startswith(phrase))  # stable: list order otherwise
        size = defaults.GANJOOR_SEARCH_PAGE_SIZE
        end = page * size
        return SearchResult(
            tuple(_listing(r) for r in found[end - size : end]), page + 1 if len(found) > end else None
        )

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or port is not None or (parts.hostname or "").lower() != _SITE_HOST:
            return None
        path = parts.path.rstrip("/")
        if parts.query or not _PATH.match(path):
            return None
        try:
            return next((r.key for r in self._works() if r.path == path), None)
        except SourceError:
            return None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    # ---- work / unit / file ----------------------------------------------------------------
    def _category(self, url: str, ticket: Ticket | Priority) -> tuple[dict[str, Any], dict[str, Any]]:
        data = self._json(url, ticket)
        cat = data.get("cat") if isinstance(data, dict) else None
        if not isinstance(cat, dict) or not _str(cat.get("title")):
            raise SourceError("parse_error", "not a Ganjoor category")
        poet = data.get("poet")
        return cat, poet if isinstance(poet, dict) else {}

    @staticmethod
    def _title(cat: Mapping[str, Any], poet: Mapping[str, Any]) -> str:
        if _str(cat.get("bookName")):
            return _str(cat["bookName"])
        if _int(cat.get("id")) == _int(poet.get("rootCatId")):
            return f"آثار {_str(poet.get('nickname')) or _str(cat.get('title'))}"
        return _str(cat.get("title"))

    def get_work(self, source_key: str) -> WorkMeta:
        cat, poet = self._category(_meta_url(_cat_id(source_key)), Priority.INTERACTIVE)
        description = _str(cat.get("description"))
        if not description and _int(cat.get("id")) == _int(poet.get("rootCatId")):
            description = _str(poet.get("description"))
        return WorkMeta(
            source_key=source_key,
            title=self._title(cat, poet),
            creator=_str(poet.get("nickname")) or None,
            description=description or None,
            content_type="book",
            original_language="fa",
            languages=("fa",),
            cover_url=_cover(poet.get("imageUrl")),
            source_url=_page_url(_str(cat.get("fullUrl"))),
            reading_direction="rtl",
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        root, asked = _cat_id(source_key), ticket or Priority.INTERACTIVE
        cat, poet = self._category(_meta_url(root), asked)
        title = self._title(cat, poet)
        children = _list(cat.get("children"))
        hidden = {i for c in children if c.get("published") is False and (i := _int(c.get("id"))) is not None}
        sections = [(root, title)]
        if len(children) > len(hidden):
            poet_id = _int(poet.get("id"))
            if poet_id is None:
                raise SourceError("parse_error", "not a Ganjoor category")
            sections = _sections(self._json(_tree_url(poet_id), asked), root, hidden)
            if not sections:
                raise SourceError("parse_error", "the tree holds no sections of this work")
        units = tuple(
            UnitMeta(
                source_key=f"c{i}",
                title=name or title,
                unit_type="other" if len(sections) > 1 else "one_shot",
                availability="available",
            )
            for i, name in sections
        )
        if progress is not None:
            progress(units)
        return CatalogResult(units, complete=True)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        # No request: the URL names the unit's category.
        return FileRef(url=_full_url(_cat_id(unit_key)), format="epub")

    # ---- building the book -----------------------------------------------------------------
    def _poem(self, poem_id: int, ticket: Ticket) -> list[Block]:
        data = self._json(_poem_url(poem_id), ticket)
        if not isinstance(data, dict):
            raise SourceError("parse_error", "not a Ganjoor poem")
        return _blocks(data.get("htmlText"))

    def _collect(
        self, cat_id: int, ticket: Ticket
    ) -> tuple[list[tuple[str, list[Block]]], dict[str, Any], dict[str, Any]]:
        """The category's own poems in order, with its record and its poet's."""
        requests = fetched = 0

        def check() -> None:
            """Before each request."""
            nonlocal requests
            if ticket.aborted:
                raise SourceError("preempted", "the download was stopped")
            requests += 1
            # someone is waiting on the screen (the priority can be raised while the book is being read)
            if ticket.priority < Priority.BACKGROUND and requests > defaults.GANJOOR_OPEN_MAX_REQUESTS:
                raise SourceError("too_large", "the book is too large to open at once")

        check()
        cat, poet = self._category(_full_url(cat_id), ticket)
        listed = [
            (p, [_blocks(s.get("htmlText")) for s in _list(p.get("mainSections"))])
            for p in _list(cat.get("poems"))
        ]
        prose = any(_holds_prose(p, sections) for p, sections in listed)
        wanted = {
            i
            for p, sections in listed
            if (prose or len(sections) > 1) and (i := _int(p.get("id"))) is not None
        }
        full: dict[int, list[Block]] = {}
        poet_id = _int(poet.get("id"))
        if poet_id is not None and len(wanted) >= defaults.GANJOOR_BULK_MIN_POEMS:
            size = defaults.GANJOOR_BULK_PAGE_SIZE
            for page in range(1, len(listed) // size + 2):
                check()
                found = _list(self._json(_bulk_url(poet_id, cat_id, page), ticket))
                for poem in found:
                    if (i := _int(poem.get("id"))) in wanted and (blocks := _blocks(poem.get("htmlText"))):
                        full[i] = blocks
                if len(found) < size or len(full) == len(wanted):
                    break

        poems: list[tuple[str, list[Block]]] = []
        chars = 0
        for poem, sections in listed:
            poem_id = _int(poem.get("id"))
            if poem_id not in wanted:
                blocks = [b for s in sections for b in s]
            elif poem_id in full:
                blocks = full[poem_id]
            else:
                if fetched >= defaults.GANJOOR_BOOK_MAX_POEM_FETCHES:
                    raise SourceError("too_large", "the book has too many poems to read one by one")
                fetched += 1
                check()
                blocks = self._poem(poem_id, ticket)
            if not blocks:
                continue
            chars += sum(len(t) for _, t in blocks)
            if chars > defaults.GANJOOR_BOOK_MAX_TEXT_CHARS:
                raise SourceError("too_large", "the book exceeds the size cap")
            poems.append((_str(poem.get("title")) or _str(cat["title"]), blocks))
        return poems, cat, poet

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Ganjoor books are read as EPUB")
        m = _FILE_URL.match(ref.url)
        if m is None:
            raise SourceError("forbidden_host", "not a Ganjoor category")
        poems, cat, poet = self._collect(int(m.group(1)), ticket)
        if not poems:
            raise SourceError("not_found", "this Ganjoor book is empty")
        try:
            _write_epub(
                dest,
                poems,
                title=self._title(cat, poet),
                author=_str(poet.get("nickname")),
                identifier=f"c{m.group(1)}",
                source_url=_page_url(_str(cat.get("fullUrl"))),
            )
            size = dest.stat().st_size
            if size > min(max_bytes, defaults.BOOK_MAX_BYTES):
                raise SourceError("too_large", "the book exceeds the size cap")
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        if self.book_progress is not None:
            self.book_progress(size, size)
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", (_HOST,))
        if clean is None or not _COVER_PATH.match(urlsplit(clean).path) or urlsplit(clean).query:
            raise SourceError("forbidden_host", "not a Ganjoor poet image")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Ganjoor is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Ganjoor is read as an EPUB, not as page images")
