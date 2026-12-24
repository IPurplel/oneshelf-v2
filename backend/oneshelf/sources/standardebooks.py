"""Standard Ebooks: public-domain English editions via the public website (owner decision O-14).

Plain HTTP through the injected ``HttpClientLike`` (egress policy, robots gate and governor sit below it); the
way a visitor's browser uses the site: search page and ebook page. The site's EPUB link answers anonymous
clients with a donation page (feeds are a paid benefit), so the book comes from the CC0 source repository that
Standard Ebooks publishes on GitHub, repacked as an EPUB. No OPDS feed, no credential, no cookie, no token (P-10). Markup assumptions are listed in
``docs/source-ledger/standardebooks.md`` (fixtures are synthetic until V-5 is captured on the home server).
"""

from __future__ import annotations

import os
import re
import tempfile
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, quote, unquote, urlsplit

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

ORIGIN = "https://standardebooks.org"
_HOST = "standardebooks.org"
_HTML = "text/html"
_MAX_SEARCH_PAGE = 100
_RECHECK_S = 600.0
_SEG = r"[a-z0-9][a-z0-9_-]{0,120}"  # "_" joins several authors or translators
_EPUB_PATH = re.compile(rf"^/ebooks/{_SEG}(?:/{_SEG}){{1,2}}/downloads/[a-z0-9][a-z0-9._-]{{0,200}}\.epub$")
_KEY = re.compile(rf"^{_SEG}(?:/(?!(?:downloads|text|feeds)$){_SEG}){{1,2}}$")
_RESERVED_FIRST = frozenset({"downloads", "text", "feeds", "collections", "tags", "subjects", "contribute"})
_EPUB_MAGIC = b"PK\x03\x04"
_SOURCE_HOST = "codeload.github.com"
_SOURCE_PATH = re.compile(r"^/standardebooks/([a-z0-9][a-z0-9-]*_[a-z0-9_-]{1,400})/zip/refs/heads/master$")
_SOURCE_MAX_ENTRIES = 5_000


def _source_url(key: str) -> str:
    """GitHub archive of the book's source repository, named after its URL path with ``/`` as ``_``."""
    return f"https://{_SOURCE_HOST}/standardebooks/{key.replace('/', '_')}/zip/refs/heads/master"


def _repack_source(archive: Path, dest: Path, max_bytes: int) -> None:
    """Write ``src/`` of a repository archive to ``dest`` as an EPUB (``mimetype`` first, stored). Bounded:
    entry count and unpacked size; a path leaving ``src/`` or a missing ``mimetype`` is refused."""
    try:
        with zipfile.ZipFile(archive) as z:
            infos = z.infolist()
            if len(infos) > _SOURCE_MAX_ENTRIES:
                raise SourceError("unavailable", "source archive has too many entries")
            files: list[tuple[zipfile.ZipInfo, str]] = []
            total = 0
            for info in infos:
                parts = info.filename.split("/", 1)
                if len(parts) < 2 or not parts[1].startswith("src/") or info.is_dir():
                    continue
                name = parts[1][len("src/") :]
                if not name or name.startswith("/") or ".." in name.split("/") or "\\" in name:
                    raise SourceError("unavailable", "source archive has an unsafe path")
                total += info.file_size
                if total > max_bytes:
                    raise SourceError("too_large", "source archive unpacks past the size cap")
                files.append((info, name))
            names = {n for _, n in files}
            if "mimetype" not in names or "META-INF/container.xml" not in names:
                raise SourceError("unavailable", "source archive holds no EPUB")
            with zipfile.ZipFile(dest, "w") as out:
                out.writestr(
                    zipfile.ZipInfo("mimetype"), z.read(next(i for i, n in files if n == "mimetype"))
                )
                for info, name in files:
                    if name != "mimetype":
                        out.writestr(name, z.read(info), compress_type=zipfile.ZIP_DEFLATED)
    except zipfile.BadZipFile as e:
        raise SourceError("unavailable", "the download was not a source archive") from e


def _check_key(key: str) -> str:
    if (
        not isinstance(key, str)
        or len(key) > 400
        or not _KEY.match(key)
        or key.split("/", 1)[0] in _RESERVED_FIRST
    ):
        raise SourceError("not_found", "not a Standard Ebooks book key")
    return key


def _page_url(key: str) -> str:
    return f"{ORIGIN}/ebooks/{key}"


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.STANDARDEBOOKS_HOSTS, defaults.STANDARDEBOOKS_CLASSES)


class StandardEbooksAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self.info = SourceInfo(
            id="standardebooks",
            name="Standard Ebooks",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Standard Ebooks — CC0 public-domain editions",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["standardebooks"],
            rating_scheme=None,
            book_format="epub",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Standard Ebooks has no settings")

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
            raise SourceError("unavailable", "Standard Ebooks has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Standard Ebooks unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect", "refused"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    def _page(self, url: str, ticket: Ticket | Priority) -> Any:
        return h.parse(self._call(lambda c: c.get_text(url, priority=ticket, accept=_HTML)))

    # ---- search ----------------------------------------------------------------------------
    @staticmethod
    def _key_from_href(href: str | None) -> str | None:
        if not href:
            return None
        parts = urlsplit(href)
        path = unquote(parts.path).rstrip("/")
        if not path.startswith("/ebooks/"):
            return None
        key = path[len("/ebooks/") :]
        try:
            return _check_key(key)
        except SourceError:
            return None

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        q = query.strip()
        if not q:
            return SearchResult((), None)
        page = max(1, page)
        url = (
            f"{ORIGIN}/ebooks?query={quote(q, safe='')}&page={page}"
            f"&per-page={defaults.STANDARDEBOOKS_SEARCH_PER_PAGE}"
        )
        doc = self._page(url, Priority.INTERACTIVE)
        return SearchResult(self._cards(doc, url), self._next_page(doc, url, page))

    def _cards(self, doc: Any, url: str) -> tuple[Listing, ...]:
        """The book cards of an ``/ebooks`` list page (search results or the sorted listing)."""
        items: list[Listing] = []
        seen: set[str] = set()
        for li in doc.css("ol.ebooks-list > li, main li[typeof='schema:Book']"):
            key = None
            for a in li.css("a[href]"):
                key = self._key_from_href(a.attributes.get("href"))
                if key:
                    break
            if not key or key in seen:
                continue
            title = h.text(li.css_first("p:not(.author) [property='schema:name']")) or h.text(
                li.css_first("p:not(.author) a")
            )
            if not title:
                continue
            seen.add(key)
            items.append(
                Listing(
                    source_key=key,
                    title=title,
                    creator=h.text(li.css_first("p.author [property='schema:name']")) or None,
                    content_type="book",
                    original_language="en",
                    languages=("en",),
                    cover_url=h.attr_url(li.css_first("img"), "src", url, (_HOST,)),
                    source_url=_page_url(key),
                )
            )
        return tuple(items)

    @staticmethod
    def _next_page(doc: Any, base: str, page: int) -> int | None:
        if page >= _MAX_SEARCH_PAGE:
            return None
        for link in doc.css("a[rel='next']"):
            href = h.attr_url(link, "href", base, (_HOST,))
            if href and parse_qs(urlsplit(href).query).get("page") == [str(page + 1)]:
                return page + 1
        return None

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        return self._key_from_href(parts.path)

    # ---- work ------------------------------------------------------------------------------
    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The site's own ebooks list sorted newest first, read with the search-page parser. The site offers
        12/24/48 per page, so a page is the search size (24), not ``LATEST_ROW_LIMIT``."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        url = f"{ORIGIN}/ebooks?sort=newest&page={page}&per-page={defaults.STANDARDEBOOKS_SEARCH_PER_PAGE}"
        doc = self._page(url, ticket or Priority.INTERACTIVE)
        nxt = self._next_page(doc, url, page) if page < defaults.LATEST_MAX_PAGE else None
        return SearchResult(self._cards(doc, url), nxt)

    def get_work(self, source_key: str) -> WorkMeta:
        key = _check_key(source_key)
        url = _page_url(key)
        doc = self._page(url, Priority.INTERACTIVE)
        title = h.text(doc.css_first("h1")) or (h.og(doc, "og:title") or "")
        if not title:
            raise SourceError("parse_error", "Standard Ebooks page has no title")
        creator = h.text(doc.css_first("p.author [property='schema:name']")) or None
        paras = [h.text(p) for p in doc.css("#description p")]
        description = " ".join(p for p in paras if p)
        if not description:
            meta = doc.css_first("meta[name='description']")
            description = ((meta.attributes.get("content") if meta else None) or "").strip()
        cover = h.attr_url(doc.css_first("[property='schema:image']"), "src", url, (_HOST,)) or h.clean_url(
            h.og(doc, "og:image") or "", url, (_HOST,)
        )
        return WorkMeta(
            source_key=key,
            title=title,
            creator=creator,
            description=description or None,
            content_type="book",
            original_language="en",
            languages=("en",),
            cover_url=cover,
            source_url=url,
        )

    # ---- catalogue / file ------------------------------------------------------------------
    @staticmethod
    def _epub_link(doc: Any, base: str, key: str) -> str | None:
        """The compatible EPUB: a download link of this book ending ``.epub`` that is neither the advanced
        edition nor a kepub; one whose text says "compatible" wins."""
        prefix = f"/ebooks/{key}/downloads/"
        found: list[tuple[bool, str]] = []
        for a in doc.css("a[href]"):
            href = h.attr_url(a, "href", base, (_HOST,))
            if not href:
                continue
            path = unquote(urlsplit(href).path).lower()
            if not path.startswith(prefix) or not path.endswith(".epub"):
                continue
            if path.endswith("_advanced.epub") or path.endswith(".kepub.epub"):
                continue
            found.append(("compatible" in h.text(a).lower(), href))
        found.sort(key=lambda t: not t[0])
        return found[0][1] if found else None

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        key = _check_key(source_key)
        url = _page_url(key)
        doc = self._page(url, ticket or Priority.INTERACTIVE)
        link = self._epub_link(doc, url, key)
        unit = UnitMeta(
            source_key=key,
            title=h.text(doc.css_first("h1")) or None,
            unit_type="one_shot",
            availability="available" if link else "external",
            external_url=None if link else url,
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        key = _check_key(unit_key)
        url = _page_url(key)
        link = self._epub_link(self._page(url, ticket or Priority.INTERACTIVE), url, key)
        if link is None:  # no released EPUB: the book is not published yet
            raise SourceError("capability", "no compatible EPUB link on this book page")
        return FileRef(url=_source_url(key), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Standard Ebooks only serves EPUB")
        url = h.clean_url(ref.url, f"https://{_SOURCE_HOST}/", (_SOURCE_HOST,))
        if url is None or not _SOURCE_PATH.match(urlsplit(url).path) or urlsplit(url).query:
            raise SourceError("forbidden_host", "file is not a Standard Ebooks source archive")
        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        fd, tmp_name = tempfile.mkstemp(prefix=".se-src-", dir=dest.parent)
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            self._call(
                lambda c: c.download(url, tmp, priority=ticket, max_bytes=cap, on_progress=self.book_progress)
            )
            _repack_source(tmp, dest, cap)
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        finally:
            tmp.unlink(missing_ok=True)
        return dest.stat().st_size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", (_HOST,))
        if clean is None:
            raise SourceError("forbidden_host", "cover is not on standardebooks.org")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Standard Ebooks is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Standard Ebooks is read as an EPUB, not as page images")
