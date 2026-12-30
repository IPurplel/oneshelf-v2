"""The adapter contract (CONTRACT FILE: changes only through the lead). See docs/plan/phase-1.md 4.4."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx  # noqa: F401  (documented in the contract; Governor signatures use httpx.URL)


class Priority(IntEnum):
    """Lower value = served first (ARCHITECTURE 7.2)."""

    VIEW = 0  # the page / spine item on screen
    NEAR = 1  # next 2-3 pages and the previous one
    INTERACTIVE = 2  # user waiting on search, work, catalogue, cover
    AHEAD = 3  # rest of the open chapter
    PREFETCH = 4  # next chapter, unit behind the work screen's Start/Continue, neighbouring spine items
    BACKGROUND = 5  # catalogue builds, at-home reports, sweeps


RESERVED_FOR = Priority.INTERACTIVE  # priorities <= this may use the reserved last slot/token of a class


class Ticket:
    """Thread-safe holder of a request's current priority; may only be raised (lower value), never lowered.
    ``after_peers``: among waiters of the same priority it goes last, however early it came (a cover, so that
    opening a book never waits behind the pictures of the list it was in)."""

    def __init__(
        self,
        priority: Priority,
        *,
        preemptible: bool = False,
        should_abort: Callable[[], bool] | None = None,
        after_peers: bool = False,
    ) -> None:
        if preemptible and priority != Priority.BACKGROUND:
            raise AssertionError("only BACKGROUND tickets may be preemptible")
        self._priority = Priority(priority)
        self._preemptible = preemptible
        self.after_peers = after_peers
        self._should_abort = should_abort
        self._lock = threading.Lock()
        self._listeners: list[Callable[[], None]] = []

    @property
    def priority(self) -> Priority:
        return self._priority

    @property
    def preemptible(self) -> bool:
        """True while this is a BACKGROUND ticket that agreed to yield its slot to a better waiter between chunks
        (phase-3 book downloads). A ticket raised above BACKGROUND (a reader now waits on it) stops yielding."""
        return self._preemptible and self._priority == Priority.BACKGROUND

    @property
    def aborted(self) -> bool:
        """True when the owner of this request (the download engine) wants it stopped: a cancel, a pause or a
        shutdown. A chunked download checks it between chunks and ends with ``SourceError("preempted")``."""
        return self._should_abort is not None and self._should_abort()

    def raise_to(self, priority: Priority) -> None:
        """No-op if already at least that urgent; otherwise raises and wakes governor waiters to re-sort."""
        with self._lock:
            if priority >= self._priority:
                return
            self._priority = Priority(priority)
            listeners = list(self._listeners)
        for wake in listeners:
            wake()

    def add_listener(self, wake: Callable[[], None]) -> None:
        with self._lock:
            self._listeners.append(wake)

    def remove_listener(self, wake: Callable[[], None]) -> None:
        with self._lock:
            if wake in self._listeners:
                self._listeners.remove(wake)

    @staticmethod
    def of(p: Priority | Ticket) -> Ticket:
        return p if isinstance(p, Ticket) else Ticket(p)


@dataclass(frozen=True)
class HostClass:
    name: str  # 'api', 'athome', 'nodes', 'uploads', 'report', 'gutenberg', ...
    hosts: tuple[str, ...]  # exact host or '*.suffix' (same matching as the egress allowlist)
    path_prefix: str | None = None  # a request is charged to EVERY matching class
    exclude_prefixes: tuple[str, ...] = ()  # paths that do NOT match this class
    rate_per_s: float = 1.0
    burst: int = 1
    concurrency: int = 1
    per_host: bool = False  # True: each concrete host gets its own bucket + semaphore
    min_priority: Priority = Priority.VIEW  # e.g. 'report' declares BACKGROUND


Capability = Literal["search", "work", "catalog", "pages", "book_file", "latest"]
SourceErrorCode = Literal[
    "disabled",
    "robots_disallowed",
    "rate_limited",
    "unavailable",
    "not_found",
    "parse_error",
    "too_large",
    "forbidden_host",
    "catalog_building",
    "capability",
    "preempted",  # a preemptible BACKGROUND download yielded its slot; internal, never an API code
]


class SourceError(Exception):
    code: SourceErrorCode
    detail: str
    retry_after: float | None
    reason: (
        str | None
    )  # a stable word the app turns into a sentence; 'visitor_check' = the site asks for a human

    def __init__(
        self,
        code: SourceErrorCode,
        detail: str = "",
        *,
        retry_after: float | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.retry_after = retry_after
        self.reason = reason


@dataclass(frozen=True)
class SourceInfo:
    id: str
    name: str
    kinds: tuple[str, ...]
    languages: tuple[str, ...] | None
    capabilities: frozenset[Capability]
    homepage_url: str
    attribution: str
    default_settings: Mapping[str, Any]
    rating_scheme: str | None = None  # key into ContentFilter: 'mangadex'; None = unrated
    progressive_catalog: bool = False  # True: list_units reports batches through `progress` (3asq)
    book_format: Literal["epub", "pdf"] | None = (
        None  # the one file format of a book-file source; None = ask book_file
    )
    access_levels: tuple[
        Literal["link", "catalog", "read"], ...
    ] = ()  # non-empty: owner-set `access` setting
    search_url: str | None = None  # the site's own search page; the encoded query is appended by the browser


@dataclass(frozen=True)
class Listing:
    source_key: str
    title: str
    alt_titles: tuple[str, ...] = ()
    description: str | None = None
    creator: str | None = None
    content_type: str = "unknown"
    original_language: str | None = None
    languages: tuple[str, ...] = ()
    cover_url: str | None = None
    source_url: str | None = None
    content_rating: str | None = None  # 'safe'|'suggestive'|'erotica'|'pornographic'; None = unrated


@dataclass(frozen=True)
class SearchResult:
    items: tuple[Listing, ...]
    next_page: int | None


@dataclass(frozen=True)
class WorkMeta(Listing):
    reading_direction: Literal["auto", "ltr", "rtl", "vertical"] = "auto"


@dataclass(frozen=True)
class UnitMeta:
    source_key: str
    title: str | None = None
    number: str | None = None
    volume: str | None = None
    unit_type: Literal["chapter", "one_shot", "special", "other"] = "chapter"
    published_at: str | None = None
    availability: Literal["available", "external", "unavailable", "unknown"] = "unknown"
    external_url: str | None = None
    groups: tuple[str, ...] = ()
    page_count: int | None = None


@dataclass(frozen=True)
class CatalogResult:
    units: tuple[UnitMeta, ...]  # in the source's reading order
    complete: bool  # True only if every page of the listing was read successfully
    stopped_early: bool = False  # the catalogue service asked a progressive listing to stop


@dataclass(frozen=True)
class PageDescriptor:
    """Persistable; NO expiring URLs (those stay inside the adapter)."""

    unit_key: str
    version: str  # changes when the source re-uploads the unit (MangaDex: chapter hash)
    quality: str  # 'data' | 'data-saver' for MangaDex; 'orig' elsewhere
    items: tuple[str, ...]  # opaque per-page keys in reading order
    fetched_at: str

    @property
    def count(self) -> int:
        return len(self.items)

    def to_json(self) -> dict[str, Any]:
        return {
            "unit_key": self.unit_key,
            "version": self.version,
            "quality": self.quality,
            "items": list(self.items),
            "fetched_at": self.fetched_at,
        }

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> PageDescriptor:
        return cls(
            unit_key=str(d["unit_key"]),
            version=str(d["version"]),
            quality=str(d["quality"]),
            items=tuple(str(i) for i in d["items"]),
            fetched_at=str(d["fetched_at"]),
        )


@dataclass(frozen=True)
class FileRef:
    url: str
    format: Literal["epub", "pdf"]
    size_hint: int | None = None


@dataclass(frozen=True)
class FetchedImage:
    data: bytes
    media_type: str  # adapter does not validate pixels; the reader/cover services do


@dataclass(frozen=True)
class FetchResult:
    data: bytes
    media_type: str
    http_version: str | None = None
    elapsed_ms: float = 0.0
    x_cache: str | None = None


class SourceAdapter(Protocol):
    info: SourceInfo
    host_classes: tuple[HostClass, ...]

    def configure(self, settings: Mapping[str, Any]) -> None: ...
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult: ...
    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The source's own "latest" list (INTERACTIVE by default); ``SourceError("capability")`` where absent."""
        ...

    def get_work(self, source_key: str) -> WorkMeta: ...
    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult: ...
    def resolve_url(self, url: str) -> str | None: ...
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor: ...
    def fetch_page(
        self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket
    ) -> FetchedImage: ...
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        """The book's file link. INTERACTIVE for the reader's cold open; the download engine passes BACKGROUND."""
        ...

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int: ...
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage: ...
    def close(self) -> None: ...
    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]: ...


class HttpClientLike(Protocol):
    """The only network surface an adapter sees (SourceHttp for real, FakeSourceHttp in tests)."""

    def get_json(self, url: str, *, priority: Priority | Ticket) -> Any: ...
    def get_text(
        self, url: str, *, priority: Priority | Ticket, accept: str, headers: Mapping[str, str] = ...
    ) -> str: ...
    def get_bytes(
        self, url: str, *, priority: Priority | Ticket, max_bytes: int, headers: Mapping[str, str] = ...
    ) -> FetchResult: ...
    def post_form(
        self,
        url: str,
        data: Mapping[str, str],
        *,
        priority: Priority | Ticket,
        accept: str,
        headers: Mapping[str, str] = ...,
        idempotent: bool = False,
    ) -> str: ...
    def post_json(self, url: str, body: Any, *, priority: Priority | Ticket) -> None: ...
    def download(
        self,
        url: str,
        dest: Path,
        *,
        priority: Priority | Ticket,
        max_bytes: int,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> int:
        """Stream ``url`` into ``dest``. With a *preemptible* Ticket the download yields between chunks to a better
        waiter (``SourceError("preempted")``, partial file + ``{dest}.validator`` kept) and a later call resumes with
        ``Range``/``If-Range``; ``on_progress`` then counts bytes of the whole file, not of the resumed part."""
        ...

    def last_transport_error(self) -> str | None: ...
    def warm_robots(self, url: str) -> None:
        """Fetch (and cache) the robots.txt that governs ``url`` in the background at BACKGROUND priority, so
        the first reader request to that host does not pay for it. Never raises, never blocks."""
        ...


class SourceRegistry(Protocol):
    def ids(self) -> list[str]: ...
    def info(self, source_id: str) -> SourceInfo: ...
    def is_enabled(self, source_id: str) -> bool: ...
    def settings(self, source_id: str) -> Mapping[str, Any]: ...
    def get(self, source_id: str) -> SourceAdapter: ...
    def sync_from_db(self, conn: sqlite3.Connection) -> None: ...
    def apply(
        self,
        conn: sqlite3.Connection,
        source_id: str,
        *,
        enabled: bool | None,
        settings: Mapping[str, Any] | None,
    ) -> None: ...
    def close(self) -> None: ...
