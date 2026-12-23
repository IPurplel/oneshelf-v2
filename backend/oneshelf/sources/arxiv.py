"""arXiv: papers as PDF (metadata CC0). docs/source-ledger/arxiv.md, plan P2-4.

Two modes, chosen by ``defaults.ARXIV_REDUCED`` (owner decision O-15, set by the lead after check V-4):

* full: the Atom API on ``export.arxiv.org`` (``api`` class: one request per 3 s, one connection) answers
  search, work and catalogue;
  ``latest`` is the papers submitted in the last ``ARXIV_LATEST_DAYS`` days, newest first;
* reduced (``export.arxiv.org`` robots disallows ``/api``): no ``search`` and no ``latest``; a pasted link or id is answered from
  the ``arxiv.org/abs`` page's ``citation_*`` meta tags (``site`` class, Crawl-delay 15).

The PDF always comes from ``arxiv.org/pdf/{id}`` (``site`` class) and goes through the server-side PDF renderer.
A paper is one work: the version suffix is dropped everywhere (``1109.2262v3`` -> ``1109.2262``).
"""

from __future__ import annotations

import datetime
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit

from defusedxml import ElementTree  # type: ignore[import-untyped]  # no stubs; same as Gutenberg

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import (
    Capability,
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

ORIGIN = "https://arxiv.org"
API = "https://export.arxiv.org/api/query"
_PAGE = defaults.ARXIV_SEARCH_PAGE
_CACHE_TTL_S = 600.0  # the API manual: results change once a day, clients should cache
_CACHE_MAX = 64

_ID = r"(?:\d{4}\.\d{4,5}|[a-z][a-z\-]*(?:\.[A-Za-z]{2})?/\d{7})"
_VER = r"(?:v\d+)?"
_ID_RE = re.compile(rf"({_ID}){_VER}")
_PREFIX_RE = re.compile(r"^arxiv:\s*", re.IGNORECASE)
_PATH_RE = re.compile(rf"/(abs|pdf)/({_ID}){_VER}(?:\.pdf)?")
_PDF_PATH_RE = re.compile(rf"/pdf/({_ID}){_VER}(?:\.pdf)?")
_URL_HOSTS = frozenset({"arxiv.org", "www.arxiv.org", "export.arxiv.org"})
_ABS_PREFIX = "/abs/"
_ATOM = "{http://www.w3.org/2005/Atom}"
_OS = "{http://a9.com/-/spec/opensearch/1.1/}"
_WS = re.compile(r"\s+")


def _clean(s: str | None) -> str:
    return _WS.sub(" ", s or "").strip()


def _key(raw: str) -> str | None:
    """The paper id without its version, or None when ``raw`` is not an arXiv id."""
    m = _ID_RE.fullmatch(raw.strip())
    return m.group(1) if m else None


def _key_from_url(url: str) -> str | None:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or (parts.hostname or "") not in _URL_HOSTS:
        return None
    m = _PATH_RE.fullmatch(parts.path)
    return m.group(2) if m else None


def _ref(query: str) -> str | None:
    """An id, ``arXiv:id`` or arxiv.org link typed into the search box."""
    q = query.strip()
    return _key(_PREFIX_RE.sub("", q)) or _key_from_url(q)


@dataclass(frozen=True)
class _Paper:
    key: str
    title: str
    creator: str | None
    summary: str | None
    published: str | None


def _listing(p: _Paper) -> Listing:
    return Listing(
        source_key=p.key,
        title=p.title,
        description=p.summary,
        creator=p.creator,
        content_type="paper",
        original_language="en",
        languages=("en",),
        cover_url=None,
        source_url=f"{ORIGIN}/abs/{p.key}",
        content_rating=None,
    )


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.ARXIV_HOSTS, defaults.ARXIV_CLASSES)


class ArxivAdapter:
    def __init__(
        self,
        http: HttpClientLike | None = None,
        *,
        reduced: bool | None = None,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], datetime.date] | None = None,
    ) -> None:
        self.host_classes = host_classes_from_defaults()
        self._today = today or (lambda: datetime.datetime.now(datetime.UTC).date())
        self._reduced = defaults.ARXIV_REDUCED if reduced is None else reduced
        caps: set[Capability] = {"work", "catalog", "book_file"}
        if not self._reduced:
            caps |= {"search", "latest"}
        self.info = SourceInfo(
            id="arxiv",
            name="arXiv",
            kinds=("paper",),
            languages=("en",),
            capabilities=frozenset(caps),
            homepage_url=f"{ORIGIN}/",
            attribution="arXiv.org — metadata CC0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["arxiv"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._http: HttpClientLike | None = http
        self._stack: HttpStack | None = None
        self._warmed_at: float | None = None
        self._clock = clock
        self._cache: OrderedDict[str, tuple[float, _Paper]] = OrderedDict()
        self._lock = threading.Lock()

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("arXiv has no settings")

    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        return ("unavailable", err) if err in ("tls", "connect") else ("ok", None)

    # ---- cache -----------------------------------------------------------------------------
    def _cached(self, key: str) -> _Paper | None:
        with self._lock:
            hit = self._cache.get(key)
            if hit is None:
                return None
            if self._clock() - hit[0] > _CACHE_TTL_S:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return hit[1]

    def _remember(self, papers: Sequence[_Paper]) -> None:
        with self._lock:
            for p in papers:
                self._cache[p.key] = (self._clock(), p)
                self._cache.move_to_end(p.key)
            while len(self._cache) > _CACHE_MAX:
                self._cache.popitem(last=False)

    # ---- Atom API (full mode) --------------------------------------------------------------
    def _atom(self, url: str, priority: Priority | Ticket) -> tuple[list[_Paper], int]:
        text = self._client().get_text(url, priority=priority, accept="application/atom+xml")
        if len(text.encode("utf-8", errors="replace")) > defaults.HTTP_MAX_JSON_BYTES:
            raise SourceError("too_large", "Atom answer over the size cap")
        try:
            root = ElementTree.fromstring(text)
        except (ElementTree.ParseError, ValueError) as e:  # defusedxml's errors subclass ValueError
            raise SourceError("parse_error", "unreadable Atom feed") from e
        total_el = root.find(f"{_OS}totalResults")
        total = int(total_el.text) if total_el is not None and (total_el.text or "").strip().isdigit() else 0
        papers: list[_Paper] = []
        for entry in root.findall(f"{_ATOM}entry"):
            paper = self._entry(entry)
            if paper is not None:
                papers.append(paper)
        self._remember(papers)
        return papers, total

    @staticmethod
    def _entry(entry: ElementTree.Element) -> _Paper | None:
        raw_id = _clean(entry.findtext(f"{_ATOM}id"))
        # an error feed carries one entry whose id is http://arxiv.org/api/errors#...: not a paper
        pos = raw_id.find(_ABS_PREFIX)
        key = _key(raw_id[pos + len(_ABS_PREFIX) :]) if pos >= 0 else None
        title = _clean(entry.findtext(f"{_ATOM}title"))
        if key is None or not title:
            return None
        names = [_clean(a.findtext(f"{_ATOM}name")) for a in entry.findall(f"{_ATOM}author")]
        names = [n for n in names if n]
        summary = _clean(entry.findtext(f"{_ATOM}summary")) or None
        published = _clean(entry.findtext(f"{_ATOM}published")) or None
        return _Paper(key, title, ", ".join(names[:3]) or None, summary, published)

    def _by_id(self, key: str, priority: Priority | Ticket) -> _Paper:
        hit = self._cached(key)
        if hit is not None:
            return hit
        if self._reduced:
            return self._from_abs_page(key, priority)
        papers, _ = self._atom(f"{API}?id_list={key}", priority)
        for p in papers:
            if p.key == key:
                return p
        raise SourceError("not_found", "no such paper")

    # ---- abs page (reduced mode) -----------------------------------------------------------
    def _from_abs_page(self, key: str, priority: Priority | Ticket) -> _Paper:
        body = self._client().get_text(f"{ORIGIN}/abs/{key}", priority=priority, accept="text/html")
        doc = h.parse(body)
        metas: dict[str, list[str]] = {}
        for m in doc.css("meta"):
            name = m.attributes.get("name") or ""
            if name.startswith("citation_"):
                metas.setdefault(name, []).append(_clean(m.attributes.get("content")))
        title = (metas.get("citation_title") or [""])[0]
        if not title:
            raise SourceError("not_found", "no such paper")
        names = []
        for a in metas.get("citation_author", []):
            last, sep, first = a.partition(",")
            names.append(f"{first.strip()} {last.strip()}" if sep and first.strip() else a)
        names = [n for n in names if n]
        date = (metas.get("citation_date") or [""])[0].replace("/", "-") or None
        paper = _Paper(
            key,
            title,
            ", ".join(names[:3]) or None,
            (metas.get("citation_abstract") or [""])[0] or None,
            date,
        )
        self._remember([paper])
        return paper

    # ---- search / work / catalogue ---------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        if self._reduced:
            raise SourceError("capability", "arXiv search is not available (links and ids only)")
        q = query.strip()
        if not q or page < 1 or page > defaults.ARXIV_MAX_PAGE:
            return SearchResult((), None)
        key = _ref(q)
        if key is not None:
            if page > 1:
                return SearchResult((), None)
            try:
                return SearchResult((_listing(self._by_id(key, Priority.INTERACTIVE)),), None)
            except SourceError as e:
                if e.code == "not_found":
                    return SearchResult((), None)
                raise
        terms = "+AND+".join(f"all:{quote(w, safe='')}" for w in q.split())
        start = (page - 1) * _PAGE
        papers, total = self._atom(
            f"{API}?search_query={terms}&start={start}&max_results={_PAGE}", Priority.INTERACTIVE
        )
        more = start + _PAGE < total and page < defaults.ARXIV_MAX_PAGE
        return SearchResult(tuple(_listing(p) for p in papers), page + 1 if more else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """Papers submitted in the last ``ARXIV_LATEST_DAYS`` days (UTC, whole days, so the URL and the search
        cache stay stable for a day), newest first through the same Atom API as search."""
        if self._reduced:
            raise SourceError("capability", "arXiv has no latest list in reduced mode")
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        end = self._today()
        start_day = end - datetime.timedelta(days=defaults.ARXIV_LATEST_DAYS)
        window = f"submittedDate:%5B{start_day:%Y%m%d}0000+TO+{end:%Y%m%d}2359%5D"
        size = defaults.LATEST_ROW_LIMIT
        start = (page - 1) * size
        papers, total = self._atom(
            f"{API}?search_query={window}&sortBy=submittedDate&sortOrder=descending"
            f"&start={start}&max_results={size}",
            ticket or Priority.INTERACTIVE,
        )
        more = start + size < total and page < defaults.LATEST_MAX_PAGE
        return SearchResult(tuple(_listing(p) for p in papers), page + 1 if more else None)

    def resolve_url(self, url: str) -> str | None:
        return _key_from_url(url)

    def _need_key(self, source_key: str) -> str:
        key = _key(source_key)
        if key is None:
            raise SourceError("not_found", "not an arXiv id")
        return key

    def _warm_pdf_robots(self) -> None:
        """arxiv.org's robots.txt (Crawl-delay 15) is charged to the ``site`` class like any request, so the first
        PDF of a fresh process would wait a full delay behind it. Fetch it while the reader is on the paper's
        page instead (BACKGROUND, off the request path); re-warm before the cached copy can expire."""
        now = self._clock()
        if self._warmed_at is not None and now - self._warmed_at < defaults.ROBOTS_TTL_S / 2:
            return
        self._warmed_at = now
        self._client().warm_robots(f"{ORIGIN}/pdf/")

    def get_work(self, source_key: str) -> WorkMeta:
        self._warm_pdf_robots()
        p = self._by_id(self._need_key(source_key), Priority.INTERACTIVE)
        lst = _listing(p)
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        p = self._by_id(self._need_key(source_key), ticket or Priority.INTERACTIVE)
        unit = UnitMeta(
            source_key=p.key,
            title=p.title,
            unit_type="one_shot",
            published_at=p.published,
            availability="available",
        )
        return CatalogResult((unit,), True)

    # ---- the PDF ---------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(f"{ORIGIN}/pdf/{self._need_key(unit_key)}", "pdf")

    def fetch_book(
        self,
        ref: FileRef,
        dest: Path,
        *,
        max_bytes: int,
        ticket: Ticket,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> int:
        try:
            parts = urlsplit(ref.url)
            m = _PDF_PATH_RE.fullmatch(parts.path)
        except ValueError:
            m = None
            parts = urlsplit("")
        if m is None or parts.scheme not in ("http", "https") or parts.hostname != "arxiv.org" or parts.query:
            raise SourceError("forbidden_host", "not an arxiv.org PDF link")
        n = self._client().download(
            f"{ORIGIN}/pdf/{m.group(1)}", dest, priority=ticket, max_bytes=max_bytes, on_progress=on_progress
        )
        with dest.open("rb") as f:
            magic = f.read(5)
        if magic != b"%PDF-":
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "not a PDF")
        return n

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("not_found", "arXiv papers have no cover")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "arXiv has no page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "arXiv has no page images")
