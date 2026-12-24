"""365tomorrows (365tomorrows.com): a flash science-fiction story a day since August 2005, CC BY-NC-ND 3.0.

A work is one month (``source_key`` = ``yyyy-mm``), a unit is one story (``yyyy/mm/dd/slug``), read as a small
EPUB built from the story's page. "Latest" is the RSS feed; search uses the local title index of the sitemaps.
The site redirects every address with a query string, so neither its search nor its REST API is used
(docs/source-ledger/tomorrows.md).
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from defusedxml import ElementTree as SafeET  # type: ignore[import-untyped]  # no stubs; same as epub.py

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
from oneshelf.sources.tomorrows import story as st
from oneshelf.sources.tomorrows.catalog_index import CatalogIndex, fold

_SITE = "https://365tomorrows.com"
_NAME = "365tomorrows"
_MONTH = re.compile(r"(\d{4})-(\d{2})")
_MONTH_URL = re.compile(r"https://365tomorrows\.com/(\d{4})/(\d{2})/")


def _label(month: str) -> str:
    year, number = month.split("-")
    return f"{calendar.month_name[int(number)]} {year}"


def _month(source_key: str) -> str:
    found = _MONTH.fullmatch(source_key)
    this = datetime.now(UTC).strftime("%Y-%m")
    if (
        found is None
        or not 1 <= int(found.group(2)) <= 12
        or not defaults.TOMORROWS_FIRST_MONTH <= source_key <= this
    ):
        raise SourceError("not_found", "not a month of the 365tomorrows archive")
    return source_key


def _month_url(month: str) -> str:
    return f"{_SITE}/{month.replace('-', '/')}/"


def _listing(month: str, *, stories: Sequence[str] = (), lead: str = "Flash science fiction") -> Listing:
    shown = "; ".join(stories[: defaults.TOMORROWS_NAMED_STORIES])
    return Listing(
        source_key=month,
        title=f"{_NAME}: {_label(month)}",
        alt_titles=tuple(stories[: defaults.TOMORROWS_NAMED_STORIES]),
        description=f"{lead}: {shown}." if shown else f"{lead}, one story a day, {_label(month)}.",
        creator=_NAME,
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=None,
        source_url=_month_url(month),
        content_rating=None,
    )


class TomorrowsAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.TOMORROWS_HOSTS, defaults.TOMORROWS_CLASSES
        )
        self.info = SourceInfo(
            id="tomorrows",
            name=_NAME,
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{_SITE}/",
            attribution=f"365tomorrows and each story's author, {st.LICENSE_NAME}",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["tomorrows"],
            rating_scheme=None,
            progressive_catalog=True,
            book_format="epub",
        )
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._http = http
        self._stack: HttpStack | None = None
        self._index: CatalogIndex | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        path = None if self._data_dir is None else self._data_dir / "tomorrows_catalog.sqlite"
        self._index = CatalogIndex(path, http, work_dir=self._work_dir)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("365tomorrows has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "365tomorrows has no HTTP client bound")
        return self._http

    def _idx(self) -> CatalogIndex:
        if self._index is None or self._index.path is None:
            raise SourceError("unavailable", "365tomorrows has no index folder")
        return self._index

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index is not None and self._index.building

    def start_build(self) -> bool:
        return self._idx().start()

    def rebuild(self) -> bool:
        return self._idx().start(force=True)

    def wait_built(self, timeout: float) -> bool:
        return self._idx().wait(timeout)

    def index_count(self) -> int:
        return self._idx().count()

    # ---- search / latest / work ------------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        if languages and "en" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        linked = self.resolve_url(query)
        words = fold(query).split()
        if page < 1 or not (linked or words):
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        asked = linked or query.strip()
        months = idx.months()
        hits: dict[str, list[str]] = {m: [] for m in months if m == asked}
        if linked is None:
            # a month's own name ("november 2024"), then the words of story titles
            for m in months:
                if all(w in fold(_label(m)).split() for w in words):
                    hits.setdefault(m, [])
            for month, title in idx.matching(words):
                hits.setdefault(month, []).append(title)
        size = defaults.TOMORROWS_SEARCH_PAGE_SIZE
        found = list(hits.items())
        items = tuple(
            _listing(m, stories=titles, lead="Matching stories" if titles else "Flash science fiction")
            for m, titles in found[(page - 1) * size : page * size]
        )
        return SearchResult(items, page + 1 if page * size < len(found) else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The months of the feed's newest stories, from one request. The feed has one page."""
        if page != 1:
            return SearchResult((), None)
        body = self._client().get_text(
            f"{_SITE}/feed/", priority=ticket or Priority.INTERACTIVE, accept="application/rss+xml"
        )
        try:
            posts = SafeET.fromstring(body.encode()).findall("./channel/item")
        except (SafeET.ParseError, ValueError) as e:
            raise SourceError("parse_error", "the 365tomorrows feed is not readable XML") from e
        months: dict[str, list[str]] = {}
        for post in posts:
            path = st.story_path(post.findtext("link") or "")
            title = (post.findtext("title") or "").strip()
            if path is not None and title:
                year, month = path.split("/")[:2]
                months.setdefault(f"{year}-{month}", []).append(title)
        if not months:
            raise SourceError("parse_error", "no stories in the 365tomorrows feed")
        items = tuple(_listing(m, stories=t, lead="Newest stories") for m, t in months.items())
        return SearchResult(items[: defaults.LATEST_ROW_LIMIT], None)

    def resolve_url(self, url: str) -> str | None:
        url = url.strip()
        path = st.story_path(url)
        if path is not None:
            year, month = path.split("/")[:2]
            return f"{year}-{month}"
        found = _MONTH_URL.fullmatch(url)
        return None if found is None else f"{found.group(1)}-{found.group(2)}"

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(_month(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    # ---- catalogue -------------------------------------------------------------------------
    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        url = _month_url(_month(source_key))
        if language.lower().split("-")[0] != "en":
            return CatalogResult((), complete=True)
        units: dict[str, UnitMeta] = {}  # newest first, as the site lists them
        complete = stopped = False
        for number in range(1, defaults.TOMORROWS_MONTH_MAX_PAGES + 1):
            page_url = url if number == 1 else f"{url}page/{number}/"
            body = self._client().get_text(
                page_url, priority=ticket or Priority.INTERACTIVE, accept="text/html"
            )
            doc = h.parse(body)
            batch = []
            for e in st.month_entries(doc):
                if e.path in units:
                    continue
                year, month, day, _ = e.path.split("/")
                units[e.path] = UnitMeta(
                    source_key=e.path,
                    title=f"{e.title} ({e.author})" if e.author else e.title,
                    unit_type="chapter",
                    published_at=f"{year}-{month}-{day}",
                    availability="available",
                )
                batch.append(units[e.path])
            if not units:
                raise SourceError("parse_error", "no stories on the month's page")
            more = st.has_older(doc)
            if progress is not None and batch and not progress(batch) and more:
                stopped = True
                break
            if not more:
                complete = True
                break
        return CatalogResult(tuple(reversed(units.values())), complete=complete, stopped_early=stopped)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if not st.STORY_PATH.fullmatch(unit_key):
            raise SourceError("not_found", "not a 365tomorrows story")
        return FileRef(url=f"{_SITE}/{unit_key}/", format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        key = st.story_path(ref.url)
        if key is None:
            raise SourceError("forbidden_host", "not a 365tomorrows story address")
        if ref.format != "epub":
            raise SourceError("capability", "365tomorrows stories are read as EPUB")
        story = st.parse_story(self._client().get_text(ref.url, priority=ticket, accept="text/html"))
        try:
            st.write_epub(dest, story, url=ref.url, key=key)
            size = dest.stat().st_size
            if size > max_bytes:
                raise SourceError("too_large", "the story exceeds the size cap")
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)
            raise
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "365tomorrows has no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "365tomorrows stories are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "365tomorrows stories are read as EPUB, not as page images")
