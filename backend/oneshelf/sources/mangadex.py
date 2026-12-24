"""MangaDex adapter (official public API, no login). ARCHITECTURE 7.3, docs/plan/phase-1.md P2a.

Host classes are exactly ``defaults.MANGADEX_CLASSES``. Pages are never hotlinked: the descriptor (hash + file
names) is persisted by the reader, the short-lived ``baseUrl`` stays in memory here for ``ATHOME_BASEURL_TTL_S``.
Facts not verifiable from the build environment (limits, report rule, robots, language-filter semantics) are
open items in ``docs/source-ledger/mangadex.md`` (O-4/O-5).
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import httpx

from oneshelf.config import Config
from oneshelf.core import clock as wall
from oneshelf.settings import defaults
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
from oneshelf.sources.http import HttpStack, build_http

API = "https://api.mangadex.org"
UPLOADS = "https://uploads.mangadex.org"
REPORT_URL = "https://api.mangadex.network/report"
ALLOWED_HOSTS = ("api.mangadex.org", "uploads.mangadex.org", "*.mangadex.network")
ALL_RATINGS = ("safe", "suggestive", "erotica", "pornographic")
SEARCH_PAGE = 20
SEARCH_MAX_PAGE = 50
_UUID_URL = re.compile(
    r"^https://(?:www\.)?mangadex\.org/title/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})(?:/.*)?$"
)
_CONTENT_TYPE = {"ja": "manga", "ko": "manhwa", "zh": "manhua", "zh-hk": "manhua"}
# Several availableTranslatedLanguage[] values: believed to mean "any of" (unverified, ledger O-4). If the docs
# say "all", set this False: no language filter is sent and results are filtered locally instead.
_SEND_MULTI_LANGUAGE_FILTER = True


_Memo = tuple[str, str, dict[str, Any], float]  # an at-home answer: (base URL, hash, files, expiry)


def _parse_error(what: str) -> SourceError:
    return SourceError("parse_error", f"unexpected MangaDex data: {what}")


def _first(d: Mapping[str, str] | None) -> str | None:
    if not d:
        return None
    return next((v for v in d.values() if v), None)


class MangaDexAdapter:
    info = SourceInfo(
        id="mangadex",
        name="MangaDex",
        kinds=("manga", "manhwa", "manhua", "comic"),
        languages=None,
        capabilities=frozenset(
            {"search", "work", "catalog", "pages"}
        ),  # no "latest": owner keeps MangaDex off Home and Discover
        homepage_url="https://mangadex.org/",
        attribution="MangaDex",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["mangadex"],
        rating_scheme="mangadex",
    )
    host_classes: tuple[HostClass, ...] = (
        HostClass("api", ("api.mangadex.org",), **defaults.MANGADEX_CLASSES["api"]),  # type: ignore[arg-type]
        HostClass(
            "athome",
            ("api.mangadex.org",),
            path_prefix="/at-home/server/",
            **defaults.MANGADEX_CLASSES["athome"],  # type: ignore[arg-type]
        ),
        HostClass("nodes", ("*.mangadex.network",), **defaults.MANGADEX_CLASSES["nodes"]),  # type: ignore[arg-type]
        HostClass("uploads", ("uploads.mangadex.org",), **defaults.MANGADEX_CLASSES["uploads"]),  # type: ignore[arg-type]
        HostClass("report", ("api.mangadex.network",), **defaults.MANGADEX_CLASSES["report"]),  # type: ignore[arg-type]
    )

    def __init__(
        self,
        config: Config | None = None,
        *,
        http: HttpClientLike | None = None,
        clock: Callable[[], float] = time.monotonic,
        report_images: bool = False,
        start_report_worker: bool = True,
    ) -> None:
        self._stack: HttpStack | None = None
        if http is None:
            if config is None:
                raise ValueError("MangaDexAdapter needs a Config or an injected http client")
            self._stack = build_http("mangadex", config, ALLOWED_HOSTS, self.host_classes)
            http = self._stack.http
        self._http: HttpClientLike = http
        self._clock = clock
        self._data_saver = False
        self._base: dict[str, _Memo] = {}
        self._holders: dict[str, Ticket] = {}  # chapter -> ticket of the call inside the chapter lock
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._report = report_images
        self._start_worker = start_report_worker
        self._reports: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=defaults.ATHOME_REPORT_QUEUE_MAX)
        self._worker: threading.Thread | None = None
        self._closed = threading.Event()

    # ---- settings --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, Any]) -> None:
        unknown = set(settings) - {"data_saver"}
        if unknown:
            raise ValueError(
                f"unknown MangaDex setting(s): {sorted(unknown)}"
            )  # incl. content_ratings (per profile)
        saver = settings.get("data_saver", False)
        if not isinstance(saver, bool):
            raise ValueError("data_saver must be a boolean")
        self._data_saver = saver

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        ratings = (
            list(content_ratings)
            if content_ratings is not None
            else list(defaults.PROFILE_CONTENT_FILTER_DEFAULT["mangadex"])
        )
        if not ratings:
            return SearchResult((), None)
        langs = [x.lower() for x in languages]
        offset = (page - 1) * SEARCH_PAGE
        parts = [
            f"title={quote(query, safe='')}",
            f"limit={SEARCH_PAGE}",
            f"offset={offset}",
            "includes[]=cover_art",
            "includes[]=author",
            *(f"contentRating[]={r}" for r in ratings),
        ]
        if _SEND_MULTI_LANGUAGE_FILTER or len(langs) == 1:
            parts += [f"availableTranslatedLanguage[]={quote(x, safe='')}" for x in langs]
        parts.append("order[relevance]=desc")
        data = self._http.get_json(f"{API}/manga?{'&'.join(parts)}", priority=Priority.INTERACTIVE)
        try:
            allowed = set(ratings)
            items = []
            for raw in data["data"]:
                listing = self._listing(raw)
                if listing.content_rating not in allowed:
                    continue
                if langs and not set(langs) & {x.lower() for x in listing.languages}:
                    continue
                items.append(listing)
            total, limit = int(data.get("total", 0)), int(data.get("limit", SEARCH_PAGE))
            nxt = page + 1 if offset + limit < total and page < SEARCH_MAX_PAGE else None
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise _parse_error("search") from e
        return SearchResult(tuple(items), nxt)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """Titles with the most recently uploaded chapters. All four ratings are requested and none dropped here:
        ``LatestService`` filters per profile after this call and caches per filter."""
        offset = (page - 1) * SEARCH_PAGE
        url = (
            f"{API}/manga?limit={SEARCH_PAGE}&offset={offset}&includes[]=cover_art&includes[]=author"
            f"&{'&'.join(f'contentRating[]={r}' for r in ALL_RATINGS)}"
            "&hasAvailableChapters=true&order[latestUploadedChapter]=desc"
        )
        data = self._http.get_json(url, priority=ticket if ticket is not None else Priority.INTERACTIVE)
        try:
            items = tuple(self._listing(raw) for raw in data["data"])
            total, limit = int(data.get("total", 0)), int(data.get("limit", SEARCH_PAGE))
            nxt = page + 1 if offset + limit < total and page < defaults.LATEST_MAX_PAGE else None
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise _parse_error("latest") from e
        return SearchResult(items, nxt)

    def get_work(self, source_key: str) -> WorkMeta:
        data = self._http.get_json(
            f"{API}/manga/{quote(source_key, safe='')}?includes[]=cover_art&includes[]=author",
            priority=Priority.INTERACTIVE,
        )
        try:
            lst = self._listing(data["data"])
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise _parse_error("work") from e
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="auto")

    def resolve_url(self, url: str) -> str | None:
        m = _UUID_URL.match(url.strip())
        return m.group(1).lower() if m else None

    @staticmethod
    def _listing(raw: Mapping[str, Any]) -> Listing:
        attrs = raw["attributes"]
        mid = str(raw["id"])
        orig = str(attrs.get("originalLanguage") or "") or None
        titles: Mapping[str, str] = attrs.get("title") or {}
        alts: list[Mapping[str, str]] = attrs.get("altTitles") or []
        title = titles.get("en")
        if not title and orig:
            title = titles.get(f"{orig}-ro") or next(
                (a[f"{orig}-ro"] for a in alts if f"{orig}-ro" in a), None
            )
        title = title or _first(titles) or next((v for a in alts for v in a.values() if v), None) or mid
        seen = {title}
        alt_titles: list[str] = []
        for v in [*titles.values(), *(v for a in alts for v in a.values())]:
            if v and v not in seen:
                seen.add(v)
                alt_titles.append(v)
        desc = attrs.get("description") or {}
        description = desc.get("en") or _first(desc)
        cover: str | None = None
        people: list[str] = []
        for rel in raw.get("relationships", []):
            rattrs = rel.get("attributes") or {}
            if rel.get("type") == "cover_art" and rattrs.get("fileName"):
                cover = f"{UPLOADS}/covers/{mid}/{rattrs['fileName']}.512.jpg"
            elif (
                rel.get("type") in ("author", "artist")
                and rattrs.get("name")
                and rattrs["name"] not in people
            ):
                people.append(rattrs["name"])
        rating = attrs.get("contentRating")
        return Listing(
            source_key=mid,
            title=title,
            alt_titles=tuple(alt_titles),
            description=description,
            creator=", ".join(people) or None,
            content_type=_CONTENT_TYPE.get(orig or "", "comic"),
            original_language=orig,
            languages=tuple(attrs.get("availableTranslatedLanguages") or ()),
            cover_url=cover,
            source_url=f"https://mangadex.org/title/{mid}",
            content_rating=rating if rating in ALL_RATINGS else None,
        )

    # ---- catalogue -------------------------------------------------------------------------
    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        first = ticket or Ticket(Priority.INTERACTIVE)
        later = Ticket(Priority.BACKGROUND)
        page_size = defaults.MANGADEX_FEED_PAGE
        units: list[UnitMeta] = []
        offset, n = 0, 0
        while True:
            url = (
                f"{API}/manga/{quote(source_key, safe='')}/feed?translatedLanguage[]={quote(language, safe='')}"
                f"&limit={page_size}&offset={offset}&order[volume]=asc&order[chapter]=asc"
                # no includeExternalUrl: =1 returns ONLY chapters hosted elsewhere (live check 2026-12-22)
                f"&includes[]=scanlation_group&{'&'.join(f'contentRating[]={r}' for r in ALL_RATINGS)}"
            )
            try:
                data = self._http.get_json(
                    url, priority=first if n < defaults.CATALOG_INTERACTIVE_PAGES else later
                )
                batch = [self._unit(c) for c in data["data"]]
                total = int(data["total"])
            except (SourceError, KeyError, TypeError, ValueError, AttributeError) as e:
                if n == 0:
                    if isinstance(e, SourceError):
                        raise
                    raise _parse_error("feed") from e
                return CatalogResult(tuple(units), False)  # INV-1: what we have, never "complete"
            units += batch
            n += 1
            offset += page_size
            if offset >= total or not batch:
                return CatalogResult(tuple(units), True)

    @staticmethod
    def _unit(raw: Mapping[str, Any]) -> UnitMeta:
        a = raw["attributes"]
        groups = tuple(
            r["attributes"]["name"]
            for r in raw.get("relationships", [])
            if r.get("type") == "scanlation_group" and (r.get("attributes") or {}).get("name")
        )
        pages = int(a.get("pages") or 0)
        ext = a.get("externalUrl")
        if ext:
            availability: Literal["available", "external", "unavailable", "unknown"] = "external"
        elif a.get("isUnavailable"):
            availability = "unavailable"
        elif pages > 0:
            availability = "available"
        else:
            availability = "unknown"
        number = a.get("chapter")
        return UnitMeta(
            source_key=str(raw["id"]),
            title=a.get("title") or None,
            number=None if number in (None, "") else str(number),
            volume=None if a.get("volume") in (None, "") else str(a["volume"]),
            unit_type="chapter" if number not in (None, "") else "one_shot",
            published_at=a.get("publishAt"),
            availability=availability,
            external_url=ext or None,
            groups=groups,
            page_count=pages if availability == "available" else None,
        )

    # ---- pages -----------------------------------------------------------------------------
    def _athome(self, chapter: str, ticket: Ticket) -> _Memo:
        data = self._http.get_json(f"{API}/at-home/server/{quote(chapter, safe='')}", priority=ticket)
        try:
            base = str(data["baseUrl"]).rstrip("/")
            ch = data["chapter"]
            hash_ = str(ch["hash"])
        except (KeyError, TypeError, AttributeError) as e:
            raise _parse_error("at-home") from e
        now = self._clock()
        memo = self._base[chapter] = (base, hash_, ch, now + defaults.ATHOME_BASEURL_TTL_S)
        with self._guard:  # forget the chapters nobody reads any more
            for old in [c for c, m in list(self._base.items()) if m[3] <= now]:
                self._base.pop(old, None)
                lock = self._locks.get(old)
                if lock is not None and not lock.locked():
                    del self._locks[old]
        return memo

    def _lock(self, chapter: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(chapter, threading.Lock())

    def _athome_memo(self, chapter: str, ticket: Ticket, *, failed: _Memo | None = None) -> _Memo:
        """The at-home answer for ``chapter``: memoised for ``ATHOME_BASEURL_TTL_S`` (one call serves the descriptor
        and every page), single-flight per chapter. A caller that has to wait for the lock raises the holder's ticket
        to its own priority first, so a VIEW never waits behind a PREFETCH/AHEAD holder (P-6). ``failed`` is the
        answer whose node just failed: it is asked for again unless another page already did."""
        with self._guard:
            holder = self._holders.get(chapter)
        if holder is not None:
            holder.raise_to(ticket.priority)
        with self._lock(chapter):
            memo = self._base.get(chapter)
            if memo is not None and memo[3] > self._clock() and memo is not failed:
                return memo
            with self._guard:
                self._holders[chapter] = ticket
            try:
                return self._athome(chapter, ticket)
            finally:
                with self._guard:
                    self._holders.pop(chapter, None)

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        _, hash_, ch, _ = self._athome_memo(unit_key, ticket)
        quality = "data-saver" if self._data_saver else "data"
        try:
            items = tuple(str(f) for f in ch["dataSaver" if self._data_saver else "data"])
        except (KeyError, TypeError) as e:
            raise _parse_error("at-home files") from e
        return PageDescriptor(unit_key, hash_, quality, items, wall.now_iso())

    def _node_for(
        self, chapter: str, desc: PageDescriptor, ticket: Ticket, *, failed: _Memo | None = None
    ) -> _Memo:
        memo = self._athome_memo(chapter, ticket, failed=failed)
        if memo[1] != desc.version:
            self._base.pop(chapter, None)
            raise SourceError("not_found", "chapter was re-uploaded")
        return memo

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        if not 0 <= index < desc.count:
            raise SourceError("not_found", "page index out of range")
        node = self._node_for(unit_key, desc, ticket)
        try:
            return self._image(node[0], desc, index, ticket)
        except SourceError as e:
            if e.code not in ("unavailable", "not_found"):
                raise
        # node 403/404/timeout: new node, one retry
        node = self._node_for(unit_key, desc, ticket, failed=node)
        return self._image(node[0], desc, index, ticket)

    def _image(self, base: str, desc: PageDescriptor, index: int, ticket: Ticket) -> FetchedImage:
        url = f"{base}/{desc.quality}/{desc.version}/{quote(desc.items[index], safe='')}"
        started = time.monotonic()
        try:
            res = self._http.get_bytes(url, priority=ticket, max_bytes=defaults.PAGE_MAX_BYTES)
        except SourceError:
            self._queue_report(url, False, 0, started, False)
            raise
        self._queue_report(
            url, True, len(res.data), started, bool(res.x_cache and res.x_cache.upper().startswith("HIT"))
        )
        return FetchedImage(res.data, res.media_type)

    # ---- reports (only when the docs require them: ledger O-4) -------------------------------
    def _queue_report(self, url: str, success: bool, size: int, started: float, cached: bool) -> None:
        if not self._report or (httpx.URL(url).host or "").endswith(("mangadex.org",)):
            return
        body = {
            "url": url,
            "success": success,
            "bytes": size,
            "duration": int((time.monotonic() - started) * 1000),
            "cached": cached,
        }
        try:
            self._reports.put_nowait(body)
        except queue.Full:
            return  # overflow is dropped: a report never delays a page
        if self._start_worker and self._worker is None:
            with self._guard:
                if self._worker is None:
                    self._worker = threading.Thread(
                        target=self._report_loop, name="mangadex-reports", daemon=True
                    )
                    self._worker.start()

    def _report_loop(self) -> None:
        while not self._closed.is_set():
            try:
                body = self._reports.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                self._http.post_json(REPORT_URL, body, priority=Ticket(Priority.BACKGROUND))
            except SourceError:
                pass
            finally:
                self._reports.task_done()

    def pending_reports(self) -> int:
        return self._reports.qsize()

    def wait_reports_idle(self, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while self._reports.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.01)
        return self._reports.unfinished_tasks == 0

    # ---- misc ------------------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        res = self._http.get_bytes(url, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(res.data, res.media_type)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "MangaDex has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "MangaDex has no book files")

    def close(self) -> None:
        self._closed.set()
        if self._stack is not None:
            self._stack.close()

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        err = self._http.last_transport_error()
        return ("unavailable", err) if err in ("tls", "connect", "refused") else ("ok", None)
