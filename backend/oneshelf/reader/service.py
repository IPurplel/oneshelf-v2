"""Reader service (ARCHITECTURE 8): contexts, page lists, page bytes, EPUB. Routes stay thin.

Hot-path rule (P-7): the unit row, its content-filter decision and its neighbours are memoised per
(profile, unit) for ``PAGE_UNIT_MEMO_TTL_S`` in ``fetcher.unit_memo``; with that memo and the SessionStore memo
warm, a page request answered from the cache opens no database connection (``conn`` is a ``LazyConnection``).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from oneshelf.api.schemas import (
    BookManifest,
    BookPreparing,
    CatalogStatus,
    PageItem,
    PageList,
    ReaderContext,
    SpineItem,
    TocItem,
    Track,
    Unit,
    WorkSummary,
)
from oneshelf.core.caches import Caches
from oneshelf.core.diskcache import CachedFile
from oneshelf.core.errors import ApiError
from oneshelf.files.local_index import LocalIndex
from oneshelf.library import catalog_read, track_prefs_repo
from oneshelf.library.catalog_read import TrackRow, UnitRow, WorkRow
from oneshelf.profiles import settings_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader import prefetch
from oneshelf.reader.books import BookInvalid
from oneshelf.reader.epub import ResourceNotFound
from oneshelf.reader.fetcher import (
    PageTiming,
    ReaderFetcher,
    UnitRef,
    book_key,
    page_key,
    pdf_desc,
)
from oneshelf.reader.pdf_types import PdfError
from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, SourceRegistry

log = logging.getLogger("oneshelf.reader.service")

Kind = Literal["pages", "epub", "external", "unavailable"]
Hint = Literal["view", "near", "ahead"]
_HINT = {"view": Priority.VIEW, "near": Priority.NEAR, "ahead": Priority.AHEAD}
_BOOK_TYPES = ("book", "novel", "paper")


@dataclass
class UnitCtx:
    ref: UnitRef
    kind: Kind
    page_source: Literal["images", "pdf"] | None
    track_id: str
    prev_id: str | None = None
    next_id: str | None = None
    next_ref: UnitRef | None = None
    neighbours_known: bool = False


def _quality(registry: SourceRegistry, source_id: str) -> str:
    """The descriptor-cache quality: a source with a ``data_saver`` setting is 'data'/'data-saver'; else 'orig'."""
    info = registry.info(source_id)
    if "data_saver" not in info.default_settings:
        return "orig"
    return "data-saver" if registry.settings(source_id).get("data_saver") else "data"


def classify_unit(
    registry: SourceRegistry,
    caches: Caches,
    local_index: LocalIndex | None,
    unit: UnitRow,
    track: TrackRow,
    work: WorkRow,
    *,
    resolve_format: Callable[[], str | None] | None = None,
) -> tuple[Kind, Literal["images", "pdf"] | None]:
    """What the reader can do with ``unit``, without touching the network (download eligibility shares this).

    A book unit whose format is neither cached nor declared by its source (``SourceInfo.book_format``) is an
    ``epub`` here; the reader passes ``resolve_format`` (one memoised ``book_file`` lookup) to find out whether
    it is really a PDF. ``local_index`` is for the local-first branch (P3-3); unused until then."""
    del local_index  # P3-3 adds the local-first branch
    if unit.availability == "external":
        return "external", None
    if unit.availability == "unavailable":
        return "unavailable", None
    try:
        caps = registry.info(track.source_id).capabilities
    except KeyError:
        return "unavailable", None
    book_first = "book_file" in caps and (work.content_type in _BOOK_TYPES or "pages" not in caps)
    if book_first:
        got = caches.books.get(f"book:{unit.id}")  # stat + 16 bytes
        fmt: str | None
        if got is not None:
            fmt = "pdf" if got.media_type == "application/pdf" else "epub"
        else:
            fmt = registry.info(track.source_id).book_format  # declared: no network on the request thread
            if fmt is None and resolve_format is not None:
                try:
                    fmt = resolve_format()
                except SourceError as e:
                    log.info("book_file for %s failed (%s): classified unavailable", unit.id, e.code)
                    return "unavailable", None
        return ("pages", "pdf") if fmt == "pdf" else ("epub", None)
    if "pages" in caps:
        return "pages", "images"
    return "unavailable", None


def _classify(
    registry: SourceRegistry, fetcher: ReaderFetcher, unit: UnitRow, track: TrackRow, work: WorkRow
) -> tuple[Kind, Literal["images", "pdf"] | None]:
    ref = UnitRef(unit.id, track.source_id, unit.source_key, "orig")
    return classify_unit(
        registry,
        fetcher.caches,
        None,
        unit,
        track,
        work,
        resolve_format=lambda: fetcher.book_ref(ref).format,  # memoised: the download job reuses it
    )


def _load(
    conn: Any,
    registry: SourceRegistry,
    fetcher: ReaderFetcher,
    profile: ProfileRow,
    unit_id: str,
    *,
    fresh: bool = False,
) -> tuple[UnitCtx, tuple[UnitRow, TrackRow, WorkRow] | None]:
    memo_key = (profile.id, unit_id)
    if not fresh:
        hit = fetcher.unit_memo.get(memo_key)
        if hit is not None:
            return hit, None
    unit = catalog_read.get_unit(conn, unit_id)
    track = catalog_read.get_track(conn, unit.track_id) if unit else None
    work = catalog_read.get_work(conn, track.work_id) if track else None
    if unit is None or track is None or work is None:
        raise ApiError(404, "NOT_FOUND", "unit not found")
    if track.source_id in settings_repo.get_hidden_sources(conn, profile.id):
        raise ApiError(404, "NOT_FOUND", "unit not found")  # hidden from this profile by the owner (O-8)
    try:
        scheme = registry.info(track.source_id).rating_scheme
    except KeyError:
        scheme = None
    allowed = settings_repo.allowed_ratings(conn, profile.id, scheme)
    if not catalog_read.rating_allowed(work.content_rating, allowed):
        raise ApiError(404, "NOT_FOUND", "unit not found")
    kind, page_source = _classify(registry, fetcher, unit, track, work)
    ref = UnitRef(
        unit.id,
        track.source_id,
        unit.source_key,
        "pdf"
        if page_source == "pdf"
        else _quality(registry, track.source_id)
        if kind != "unavailable"
        else "orig",
        page_source or "images",
    )
    ctx = UnitCtx(ref, kind, page_source, track.id)
    fetcher.unit_memo.put(memo_key, ctx)
    return ctx, (unit, track, work)


def _neighbours(conn: Any, registry: SourceRegistry, ctx: UnitCtx, profile_id: str) -> None:
    if ctx.neighbours_known:
        return
    units = catalog_read.list_units(conn, ctx.track_id)
    preferred = track_prefs_repo.get(
        conn, profile_id, ctx.track_id
    )  # read only (E44); one read per recompute
    ctx.prev_id, ctx.next_id = _neighbours_of(units, ctx.ref.unit_id, preferred)
    ctx.next_ref = None
    if ctx.next_id is not None and ctx.page_source == "images":
        nxt = next((u for u in units if u.id == ctx.next_id), None)
        if nxt is not None and nxt.availability in ("available", "unknown"):
            ctx.next_ref = UnitRef(nxt.id, ctx.ref.source_id, nxt.source_key, ctx.ref.quality)
    ctx.neighbours_known = True


def _neighbours_of(
    units: list[UnitRow], unit_id: str, preferred: Sequence[str] = ()
) -> tuple[str | None, str | None]:
    from oneshelf.reader.navigation import neighbours

    return neighbours(units, unit_id, preferred)


def _require(ctx: UnitCtx, *kinds: Kind) -> None:
    if ctx.kind not in kinds:
        raise ApiError(409, "UNIT_NOT_READABLE", f"this unit has no {'/'.join(kinds)} content to read")


def _book_error(err: BaseException | None) -> Exception:
    if isinstance(err, BookInvalid):
        return ApiError(502, "BOOK_INVALID", err.detail)
    if isinstance(err, PdfError):
        if err.code in ("timeout", "crashed"):  # transient worker trouble: the book itself is fine
            return SourceError("unavailable", f"PDF {err.code}", retry_after=2.0)
        return ApiError(502, "BOOK_INVALID", f"PDF {err.code}")
    if isinstance(err, Exception):
        return err
    return RuntimeError("book download failed")


# ---- E29 -------------------------------------------------------------------------------------
def _unit_schema(u: UnitRow) -> Unit:
    return Unit(
        id=u.id,
        track_id=u.track_id,
        title=u.title,
        number=u.number,
        volume=u.volume,
        unit_type=u.unit_type,
        order=u.source_order,
        published_at=u.published_at,
        availability=u.availability,
        external_url=u.external_url,
        groups=list(u.groups),
        missing=u.missing_since is not None,
    )


def _track_schema(conn: Any, t: TrackRow, w: WorkRow) -> Track:
    return Track(
        id=t.id,
        work_id=t.work_id,
        source_id=t.source_id,
        source_key=t.source_key,
        language=t.language,
        title=t.title,
        source_url=t.source_url,
        cover_id=catalog_read.cover_id_for(t.source_id, t.cover_url) if t.cover_url else None,
        reading_direction=catalog_read.effective_direction(t.reading_direction, w.content_type),
        catalog=CatalogStatus(
            fetched_at=t.catalog_fetched_at,
            complete=t.catalog_complete,
            unit_count=catalog_read.count_units(conn, t.id),
            refreshing=False,
        ),
    )


def _direction(t: TrackRow, w: WorkRow, page_source: str | None) -> catalog_read.Direction:
    if page_source == "pdf" and t.reading_direction == "auto":
        if t.language.lower().split("-")[0] == "ar":
            return "rtl"
        return catalog_read.effective_direction("auto", w.content_type)
    return catalog_read.effective_direction(t.reading_direction, w.content_type)


def context(
    conn: Any,
    registry: SourceRegistry,
    fetcher: ReaderFetcher,
    profile: ProfileRow,
    unit_id: str,
) -> ReaderContext:
    ctx, rows = _load(conn, registry, fetcher, profile, unit_id, fresh=True)
    assert rows is not None  # noqa: S101
    unit, track, work = rows
    ctx.neighbours_known = False
    _neighbours(conn, registry, ctx, profile.id)
    sources = registry.info(track.source_id)
    attribution = sources.name if not unit.groups else f"{sources.name} · {', '.join(unit.groups)}"
    cover = catalog_read.cover_id_for(track.source_id, track.cover_url) if track.cover_url else None
    out = ReaderContext(
        unit=_unit_schema(unit),
        track=_track_schema(conn, track, work),
        work=WorkSummary(
            id=work.id,
            title=work.title,
            content_type=work.content_type,
            creator=work.creator,
            cover_id=cover,
        ),
        kind=ctx.kind,
        page_source=ctx.page_source,
        prev_unit_id=ctx.prev_id,
        next_unit_id=ctx.next_id,
        reading_direction=_direction(track, work, ctx.page_source),
        attribution=attribution,
    )
    # E29 is not an "open": only E30/E32 call fetcher.opened(), so peeking at the next chapter's context
    # never drops the queue of the unit the session is reading (phase-1 LATER 3).
    if ctx.kind in ("pages", "epub"):
        plan_kind = "pdf" if ctx.page_source == "pdf" else ctx.kind
        fetcher.schedule(ctx.ref, prefetch.on_context(ctx.ref, plan_kind))
    return out


# ---- E30 / E31 -------------------------------------------------------------------------------
def _page_items(
    ctx: UnitCtx, fetcher: ReaderFetcher, desc: PageDescriptor, aspects: tuple[float, ...] | None
) -> tuple[PageList, set[int]]:
    version = f"{desc.version}.{desc.quality}"
    cached: set[int] = set()
    items: list[PageItem] = []
    for i in range(desc.count):
        is_cached = fetcher.caches.pages.contains_known(page_key(ctx.ref, desc, i)) is True
        if is_cached:
            cached.add(i)
        items.append(
            PageItem(
                index=i,
                url=f"/api/reader/units/{ctx.ref.unit_id}/pages/{i}?v={version}",
                cached=is_cached,
                aspect=aspects[i] if aspects is not None else None,
            )
        )
    return PageList(
        unit_id=ctx.ref.unit_id, count=desc.count, version=version, from_cache=True, pages=items
    ), cached


def page_list(
    conn: Any,
    registry: SourceRegistry,
    fetcher: ReaderFetcher,
    profile: ProfileRow,
    unit_id: str,
    *,
    session_key: str | None = None,
) -> PageList | BookPreparing:
    ctx, _ = _load(conn, registry, fetcher, profile, unit_id)
    _require(ctx, "pages")
    ref = ctx.ref
    if session_key is not None:
        fetcher.opened(session_key, unit_id)
    aspects: tuple[float, ...] | None = None
    from_cache = True
    if ctx.page_source == "pdf":
        st = fetcher.book_state(ref)
        if st.kind == "failed":
            raise _book_error(st.error)
        if st.kind != "cached":
            fetcher.start_book(ref, Priority.VIEW)  # idempotent; raises a prefetch download to VIEW
            return BookPreparing(received_bytes=st.received, total_bytes=st.total)
        try:
            info = fetcher.pdf_info(ref, Priority.VIEW)
        except PdfError as e:
            raise _book_error(e) from e
        desc, aspects = pdf_desc(ref, info), info.aspects
    else:
        desc, from_cache = fetcher.descriptor_ex(ref, Priority.VIEW)
    result, cached = _page_items(ctx, fetcher, desc, aspects)
    result.from_cache = from_cache
    _neighbours(conn, registry, ctx, profile.id)
    fetcher.schedule(ref, prefetch.on_page_list(ref, desc, cached, ctx.next_ref))
    return result


def page(
    conn: Any,
    registry: SourceRegistry,
    fetcher: ReaderFetcher,
    profile: ProfileRow,
    unit_id: str,
    index: int,
    hint: Hint = "view",
) -> tuple[CachedFile, PageTiming]:
    ctx, _ = _load(conn, registry, fetcher, profile, unit_id)
    _require(ctx, "pages")
    ref = ctx.ref
    priority = _HINT[hint]
    try:
        if ctx.page_source == "pdf" and not fetcher.caches.books.contains(book_key(ref)):
            fetcher.start_book(ref, Priority.VIEW)
            raise SourceError("unavailable", "the book is not ready yet", retry_after=2.0)
        desc, _ = fetcher.descriptor_ex(ref, priority)
        if not 0 <= index < desc.count:
            raise ApiError(404, "NOT_FOUND", "no such page")
        cf, timing = fetcher.page_timed(
            ref,
            desc,
            index,
            priority,
            timeout_s=defaults.GOVERNOR_MAX_WAIT_S[priority] + defaults.HTTP_READ_TIMEOUT_S,
        )
    except (PdfError, BookInvalid) as e:
        raise _book_error(e) from e
    if hint == "view":
        if ctx.page_source == "pdf":
            window = range(max(0, index - 1), min(desc.count, index + defaults.PDF_AHEAD_PAGES))
        else:
            window = range(desc.count)
        cached = {i for i in window if fetcher.caches.pages.contains_known(page_key(ref, desc, i)) is True}
        fetcher.schedule(ref, prefetch.on_view(ref, desc, index, cached))
    return cf, timing


# ---- E32-E34 ---------------------------------------------------------------------------------
def book_manifest(
    conn: Any,
    registry: SourceRegistry,
    fetcher: ReaderFetcher,
    profile: ProfileRow,
    unit_id: str,
    *,
    session_key: str | None = None,
) -> BookManifest | BookPreparing:
    ctx, _ = _load(conn, registry, fetcher, profile, unit_id)
    _require(ctx, "epub")
    ref = ctx.ref
    if session_key is not None:
        fetcher.opened(session_key, unit_id)
    man = fetcher.epub.manifest_cached(unit_id)
    if man is None:
        st = fetcher.book_state(ref)
        if st.kind == "failed":
            raise _book_error(st.error)
        if st.kind != "cached":
            fetcher.start_book(ref, Priority.VIEW)
            return BookPreparing(received_bytes=st.received, total_bytes=st.total)
        try:
            man = fetcher.epub.manifest(unit_id)
        except BookInvalid as e:
            raise _book_error(e) from e
    base = f"/api/reader/units/{unit_id}/book/spine"
    return BookManifest(
        unit_id=unit_id,
        title=man["title"],
        language=man["language"],
        direction=man["direction"],
        spine=[SpineItem(index=i, url=f"{base}/{i}", linear=s["linear"]) for i, s in enumerate(man["spine"])],
        toc=[TocItem(**t) for t in man["toc"]],
    )


def book_spine(
    conn: Any, registry: SourceRegistry, fetcher: ReaderFetcher, profile: ProfileRow, unit_id: str, index: int
) -> tuple[CachedFile, Literal["ram", "disk", "miss"]]:
    ctx, _ = _load(conn, registry, fetcher, profile, unit_id)
    _require(ctx, "epub")
    try:
        cf, source = fetcher.epub.spine(unit_id, index)
    except ResourceNotFound as e:
        raise ApiError(404, "NOT_FOUND", "no such spine item") from e
    except BookInvalid as e:
        raise _book_error(e) from e
    man = fetcher.epub.manifest_cached(unit_id)
    if man is not None:
        fetcher.schedule(ctx.ref, prefetch.on_spine(ctx.ref, index, len(man["spine"])))
    return cf, source


def book_resource(
    conn: Any, registry: SourceRegistry, fetcher: ReaderFetcher, profile: ProfileRow, unit_id: str, path: str
) -> tuple[CachedFile, Literal["ram", "disk", "miss"]]:
    ctx, _ = _load(conn, registry, fetcher, profile, unit_id)
    _require(ctx, "epub")
    try:
        return fetcher.epub.resource(unit_id, path)
    except ResourceNotFound as e:
        raise ApiError(404, "NOT_FOUND", "no such resource") from e
    except BookInvalid as e:
        raise _book_error(e) from e
