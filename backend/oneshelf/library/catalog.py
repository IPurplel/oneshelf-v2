"""Catalogue service (docs/plan/phase-1.md P2a item 5): search, resolve, works, tracks, units, covers.

One ``CatalogService`` per app (created lazily by ``get_catalog_service``; ``app.py`` is a contract file). It owns
the in-memory state that must be shared by requests: the search cache, the work-language memo, single-flight
cover fetches and the per-track catalogue refresh threads.

Content filter (ARCHITECTURE 4.5): every entry point takes the caller's profile id, computes ``allowed`` for the
source's rating scheme and answers 404 for a work outside it. Cover/page bytes are not re-checked here.
"""

from __future__ import annotations

import contextlib
import logging
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from fastapi import Request

from oneshelf.api import schemas
from oneshelf.core import clock
from oneshelf.core.caches import Caches
from oneshelf.core.diskcache import CachedFile
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import connect, transaction
from oneshelf.library import catalog_read, catalog_write, track_prefs, track_prefs_repo
from oneshelf.library.catalog_read import TrackRow, WorkRow, rating_allowed
from oneshelf.library.cover_loader import CoverLoader
from oneshelf.profiles import settings_repo
from oneshelf.settings import defaults
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    Listing,
    Priority,
    SourceAdapter,
    SourceError,
    SourceInfo,
    SourceRegistry,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.search_cache import SearchCache, search_key

log = logging.getLogger("oneshelf.catalog")

_URL_LIKE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://")
_FIRST_BATCH_WAIT_S = 120.0
_FAILURE_BACKOFF_S = 30.0
_COVER_SWAP_WAIT_S = 10.0
_CONTENT_TYPES = frozenset(
    {"manga", "manhwa", "manhua", "comic", "book", "novel", "paper", "other", "unknown"}
)
_RATING_ORDER = {r: i for i, r in enumerate(defaults.CONTENT_RATINGS)}
# phase-1 LATER 9: of one results page only the first covers are fetched at INTERACTIVE (they are on screen);
# the rest are PREFETCH so a screen full of covers cannot drain a source's image bucket.
_COVER_RANK_MAX = 4096


def not_found(what: str = "not found") -> ApiError:
    return ApiError(404, "NOT_FOUND", what)


def validation(loc: Sequence[str | int], msg: str) -> ApiError:
    return ApiError(
        422, "VALIDATION_FAILED", "request validation failed", errors=[{"loc": list(loc), "msg": msg}]
    )


@dataclass
class _Refresh:
    first: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    error: SourceError | None = None


class _SingleFlight:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._inflight: dict[str, Future[Any]] = {}

    def do(self, key: str, fn: Callable[[], Any]) -> Any:
        with self._lock:
            fut = self._inflight.get(key)
            owner = fut is None
            if fut is None:
                fut = self._inflight[key] = Future()
        if owner:
            try:
                fut.set_result(fn())
            except BaseException as e:
                fut.set_exception(e)
            finally:
                with self._lock:
                    self._inflight.pop(key, None)
        return fut.result()


class CatalogService:
    def __init__(
        self,
        registry: SourceRegistry,
        caches: Caches,
        db_path: Path,
        *,
        search_cache: SearchCache | None = None,
        mono: Callable[[], float] = time.monotonic,
    ) -> None:
        self.registry = registry
        self.caches = caches
        self._db_path = db_path
        self.search_cache = search_cache if search_cache is not None else SearchCache()
        self._mono = mono
        self._lock = threading.Lock()
        self._refreshes: dict[str, _Refresh] = {}
        self._failed: dict[str, tuple[float, SourceError]] = {}
        self._last_full: dict[str, float] = {}
        self._languages: dict[tuple[str, str], tuple[float, tuple[str, ...]]] = {}
        self.covers = CoverLoader(caches.covers, db_path, self._fetch_cover)
        # what a source just listed: enough to open the work at once (``resolve``); its own page is read afterwards
        self._listed: OrderedDict[tuple[str, str], tuple[float, Listing]] = OrderedDict()
        self._enriching: dict[str, float | None] = {}  # work id -> None while running, else when it failed
        self._enriched: set[str] = set()  # works whose page was read since the start
        self.latest_flight = (
            _SingleFlight()
        )  # E43: one adapter call per (source, page) however many cold loads
        self._cover_rank: OrderedDict[str, int] = OrderedDict()
        # E43 answers live in their own cache (same class as the search cache, longer TTL); keys start with the
        # source id so ``invalidate_source`` clears both.
        self.latest_cache = SearchCache(ttl_s=defaults.LATEST_CACHE_TTL_S)
        self._closed = False
        self._workers: list[threading.Thread] = []
        # called when a refresh changed any unit's availability (access change, a chapter turned external); the
        # reader's per-unit memo would otherwise keep serving the old decision for PAGE_UNIT_MEMO_TTL_S
        self.on_availability_changed: Callable[[], None] | None = None

    def invalidate_source(self, source_id: str) -> None:
        """E19: a changed setting (e.g. ``access``) drops the source's cached search and latest answers."""
        self.search_cache.clear_source(source_id)
        self.latest_cache.clear_source(source_id)

    def close(self) -> None:
        """Stop the catalogue refresh threads (phase-1 LATER 10): they are daemons that check ``_closed`` between
        batches; ``close`` waits briefly for them. Called from the app lifespan shutdown."""
        with self._lock:
            self._closed = True
            workers = list(self._workers)
        deadline = time.monotonic() + 2.0  # one shared deadline, not 2 s per stuck worker
        self.covers.close(deadline)
        for t in workers:
            t.join(timeout=max(0.0, deadline - time.monotonic()))

    # ---- helpers ---------------------------------------------------------------------------
    @staticmethod
    def _require_visible(conn: Any, profile_id: str, source_id: str) -> None:
        """O-8: a source the owner hid from the profile behaves as not found (like the content filter)."""
        if source_id in settings_repo.get_hidden_sources(conn, profile_id):
            raise not_found("unknown source")

    def _adapter(self, source_id: str) -> tuple[SourceAdapter, SourceInfo]:
        try:
            adapter = self.registry.get(source_id)  # SourceError("disabled") propagates
        except KeyError:
            raise not_found("unknown source") from None
        return adapter, self.registry.info(source_id)

    def _allowed(self, conn: Any, profile_id: str, info: SourceInfo | None) -> frozenset[str] | None:
        return settings_repo.allowed_ratings(conn, profile_id, info.rating_scheme if info else None)

    def _work_for_profile(self, conn: Any, profile_id: str, work_id: str) -> WorkRow:
        work = catalog_read.get_work(conn, work_id)
        if work is None:
            raise not_found()
        tracks = catalog_read.list_tracks(conn, work_id)
        hidden = settings_repo.get_hidden_sources(conn, profile_id)
        if tracks and all(t.source_id in hidden for t in tracks):
            raise not_found()  # every source of the work is hidden from this profile (O-8)
        for t in tracks[:1]:
            allowed = self._allowed(conn, profile_id, self._info_or_none(t.source_id))
            if not rating_allowed(work.content_rating, allowed):
                raise not_found()
        return work

    def _info_or_none(self, source_id: str) -> SourceInfo | None:
        """None for a source that was taken out of the app: what it left in the catalogue stays readable (INV-10)."""
        try:
            return self.registry.info(source_id)
        except KeyError:
            return None

    def _track_for_profile(self, conn: Any, profile_id: str, track_id: str) -> tuple[TrackRow, WorkRow]:
        track = catalog_read.get_track(conn, track_id)
        if track is None:
            raise not_found()
        self._require_visible(conn, profile_id, track.source_id)
        return track, self._work_for_profile(conn, profile_id, track.work_id)

    @staticmethod
    def _ratings_list(allowed: frozenset[str] | None) -> list[str] | None:
        return None if allowed is None else sorted(allowed, key=lambda r: _RATING_ORDER.get(r, 99))

    @staticmethod
    def _to_listing(source_id: str, item: Any, cover_id: str | None) -> schemas.Listing:
        return schemas.Listing(
            source_id=source_id,
            source_key=item.source_key,
            title=item.title,
            alt_titles=list(item.alt_titles),
            description=item.description,
            creator=item.creator,
            content_type=item.content_type if item.content_type in _CONTENT_TYPES else "unknown",
            original_language=item.original_language,
            languages=list(item.languages),
            content_rating=item.content_rating,
            cover_id=cover_id,
            source_url=item.source_url,
        )

    # ---- search (E20) ----------------------------------------------------------------------
    def search(
        self, conn: Any, profile_id: str, source_id: str, q: str, page: int, langs: Sequence[str]
    ) -> schemas.SearchPage:
        self._require_visible(conn, profile_id, source_id)
        adapter, info = self._adapter(source_id)
        q = q.strip()
        is_url = bool(_URL_LIKE.match(q))
        # a pasted work URL needs only `work`; a text query needs `search` (phase-2 plan 4.3, E20)
        needed = "work" if is_url else "search"
        if needed not in info.capabilities:
            raise SourceError("capability", f"{needed} is not available for this source")
        allowed = self._allowed(conn, profile_id, info)
        if is_url:
            return self._search_url(conn, adapter, info, q, page, allowed)
        key = search_key(source_id, q, page, langs, allowed)
        cached = self.search_cache.get(key)
        if cached is not None:
            return cached
        res = adapter.search(q, page, languages=list(langs), content_ratings=self._ratings_list(allowed))
        items = [i for i in res.items if rating_allowed(i.content_rating, allowed)]
        out = schemas.SearchPage(
            source_id=source_id,
            query=q,
            page=page,
            items=self._register(conn, source_id, items),
            next_page=res.next_page,
            hidden_by_filter=len(res.items) - len(items),
        )
        self.search_cache.put(key, out)
        return out

    def _search_url(
        self,
        conn: Any,
        adapter: SourceAdapter,
        info: SourceInfo,
        q: str,
        page: int,
        allowed: frozenset[str] | None,
    ) -> schemas.SearchPage:
        if not q.startswith("https://") or (key := adapter.resolve_url(q)) is None:
            raise validation(["query", "q"], "not a work URL of this source")
        meta = adapter.get_work(key)
        items = [meta] if rating_allowed(meta.content_rating, allowed) else []
        return schemas.SearchPage(
            source_id=info.id,
            query=q,
            page=page,
            items=self._register(conn, info.id, items),
            next_page=None,
            resolved_from_url=True,
            hidden_by_filter=1 - len(items),
        )

    def _register(self, conn: Any, source_id: str, items: Sequence[Any]) -> list[schemas.Listing]:
        urls = [i.cover_url for i in items if i.cover_url]
        ids: dict[str, str] = {}
        if urls:
            with transaction(conn):
                for u in urls:
                    ids[u] = catalog_write.register_cover(conn, source_id, u)
        listings = [
            self._to_listing(source_id, i, ids.get(i.cover_url) if i.cover_url else None) for i in items
        ]
        with self._lock:
            for rank, listing in enumerate(listings):
                if listing.cover_id is not None:
                    self._cover_rank[listing.cover_id] = rank
                    self._cover_rank.move_to_end(listing.cover_id)
            while len(self._cover_rank) > _COVER_RANK_MAX:
                self._cover_rank.popitem(last=False)
            now = self._mono()
            for i in items:
                self._listed[(source_id, i.source_key)] = (now, i)
                self._listed.move_to_end((source_id, i.source_key))
            while len(self._listed) > defaults.LISTED_MEMO_MAX:
                self._listed.popitem(last=False)
        self.covers.warm(
            source_id,
            [(ids[u], u, self.cover_priority(ids[u])) for u in urls[: defaults.COVER_WARM_PER_LISTING]],
        )
        return listings

    def cover_priority(self, cover_id: str) -> Priority:
        """INTERACTIVE for the first covers of a results page, PREFETCH for the rest (LATER 9). A cover the
        service has not listed (shelf, work page) is on screen when asked for: INTERACTIVE."""
        with self._lock:
            rank = self._cover_rank.get(cover_id)
        return (
            Priority.PREFETCH
            if rank is not None and rank >= defaults.COVERS_INTERACTIVE_FIRST
            else Priority.INTERACTIVE
        )

    # ---- resolve / add track (E22, E25) ----------------------------------------------------
    def resolve(
        self, conn: Any, profile_id: str, req: schemas.ResolveRequest
    ) -> tuple[schemas.ResolveResponse, bool]:
        self._require_visible(conn, profile_id, req.source_id)
        adapter, info = self._adapter(req.source_id)
        allowed = self._allowed(conn, profile_id, info)
        language = req.language.lower() if req.language else None
        existing_work = catalog_write.find_work_for_source_key(conn, req.source_id, req.source_key)
        if existing_work is not None:
            w = catalog_read.get_work(conn, existing_work)
            if w is not None and not rating_allowed(w.content_rating, allowed):
                raise not_found()
            track = (
                catalog_write.find_track(conn, req.source_id, req.source_key, language)
                if language
                else next(iter(catalog_read.list_tracks(conn, existing_work)), None)
            )
            if track is not None:
                return schemas.ResolveResponse(work_id=track.work_id, track_id=track.id, created=False), False
        listed = self._from_listing(info, req.source_key, language)
        meta = listed if listed is not None else adapter.get_work(req.source_key)
        if not rating_allowed(meta.content_rating, allowed):
            raise not_found()
        lang = self._pick_language(meta, language)
        with transaction(conn):
            track = catalog_write.find_track(conn, req.source_id, req.source_key, lang)
            if track is not None:
                return schemas.ResolveResponse(work_id=track.work_id, track_id=track.id, created=False), False
            work_id = catalog_write.find_work_for_source_key(conn, req.source_id, req.source_key)
            if work_id is None:
                work_id = catalog_write.insert_work(conn, meta).id
            elif listed is None:  # a listing knows less than the work page: never overwrite with it
                catalog_write.update_work_from_meta(conn, work_id, meta)
            track = catalog_write.insert_track(conn, work_id, req.source_id, meta, lang)
            if meta.cover_url:
                catalog_write.register_cover(conn, req.source_id, meta.cover_url)
        if listed is None:
            self._remember_languages(req.source_id, req.source_key, meta)
            with self._lock:
                self._enriched.add(work_id)
        else:
            rf, _ = self._ensure_refresh(track, adapter, info, force=False)  # the chapters are wanted next
            self._start_enrich(track, adapter, after=rf)
        return schemas.ResolveResponse(work_id=work_id, track_id=track.id, created=True), True

    # ---- opening a work from its listing ---------------------------------------------------
    def _from_listing(self, info: SourceInfo, source_key: str, language: str | None) -> WorkMeta | None:
        """The work as the source listed it a moment ago, or None when that is not enough to create it: an unknown
        language or, on a rated source, an unknown rating (the content filter never guesses, ARCHITECTURE 4.5)."""
        with self._lock:
            hit = self._listed.get((info.id, source_key))
        if hit is None or self._mono() - hit[0] > defaults.LISTED_MEMO_TTL_S:
            return None
        item = hit[1]
        langs = [x.lower() for x in item.languages]
        if not item.title or not langs or (language is not None and language not in langs):
            return None
        if info.rating_scheme is not None and item.content_rating is None:
            return None
        return WorkMeta(**{f.name: getattr(item, f.name) for f in fields(Listing)})

    def _start_enrich(self, track: TrackRow, adapter: SourceAdapter, *, after: _Refresh | None) -> None:
        with self._lock:
            if self._closed or self._enriching.get(track.work_id, 0.0) is None:
                return
            self._enriching[track.work_id] = None
            worker = threading.Thread(
                target=self._run_enrich,
                args=(track, adapter, after),
                name=f"enrich-{track.id[:8]}",
                daemon=True,
            )
            self._workers = [t for t in self._workers if t.is_alive()]
            self._workers.append(worker)
        worker.start()

    def _run_enrich(self, track: TrackRow, adapter: SourceAdapter, after: _Refresh | None) -> None:
        """Read the source's own work page (full description, larger cover, direction) once the chapter list, which
        the reader is waiting for, has had the source's budget first."""
        done = False
        try:
            if after is not None:
                after.done.wait(_FIRST_BATCH_WAIT_S)
            if self._closed:
                return
            meta = adapter.get_work(track.source_key)
            if meta.cover_url and meta.cover_url != track.cover_url:
                self._preload_cover(track.source_id, meta.cover_url)
            conn = connect(self._db_path)
            try:
                with transaction(conn):
                    catalog_write.update_work_from_meta(conn, track.work_id, meta)
                    catalog_write.update_track_from_meta(conn, track.id, meta)
                    if meta.cover_url:
                        catalog_write.register_cover(conn, track.source_id, meta.cover_url)
            finally:
                conn.close()
            self._remember_languages(track.source_id, track.source_key, meta)
            done = True
        except SourceError as e:
            log.info("work page of %s not read: %s", track.id, e.code)
        except Exception:
            log.exception("work page of track %s failed", track.id)
        finally:
            with self._lock:
                if done:
                    self._enriching.pop(track.work_id, None)
                    self._enriched.add(track.work_id)
                else:
                    self._enriching[track.work_id] = self._mono()

    def _preload_cover(self, source_id: str, url: str) -> None:
        """Have the new picture ready before the work points at it, so the page never swaps a cover for a blank."""
        cover_id = catalog_read.cover_id_for(source_id, url)
        with contextlib.suppress(Exception):
            self.covers.wait(source_id, cover_id, url, Priority.AHEAD, _COVER_SWAP_WAIT_S)

    def _details_pending(self, work: WorkRow, tracks: Sequence[TrackRow]) -> bool:
        """True while the source's own work page is still being read; a failed read is retried on a later visit.
        A work without a description may have been opened from a listing just before a restart: read it once."""
        for t in tracks[:1]:
            with self._lock:
                if t.work_id not in self._enriching:
                    if work.description is not None or t.work_id in self._enriched:
                        return False
                    state: float | None = float("-inf")
                else:
                    state = self._enriching[t.work_id]
            if state is not None and self._mono() - state >= defaults.ENRICH_RETRY_S:
                with contextlib.suppress(SourceError, ApiError):
                    self._start_enrich(t, self._adapter(t.source_id)[0], after=None)
                    return True
            return state is None
        return False

    @staticmethod
    def _pick_language(meta: WorkMeta, requested: str | None) -> str:
        langs = [x.lower() for x in meta.languages]
        if requested:
            if langs and requested not in langs:
                raise ApiError(422, "LANGUAGE_UNAVAILABLE", "this language is not offered by the source")
            return requested
        return (langs[0] if langs else None) or (meta.original_language or "").lower() or "und"

    def add_track(
        self, conn: Any, profile_id: str, work_id: str, req: schemas.TrackCreate
    ) -> tuple[schemas.Track, bool]:
        self._require_visible(conn, profile_id, req.source_id)
        work = self._work_for_profile(conn, profile_id, work_id)
        tracks = catalog_read.list_tracks(conn, work_id)
        same_source = [t for t in tracks if t.source_id == req.source_id]
        if not same_source:
            raise not_found("the work has no track on that source")
        adapter, _ = self._adapter(req.source_id)
        lang = req.language.lower()
        key = same_source[0].source_key
        existing = catalog_write.find_track(conn, req.source_id, key, lang)
        if existing is not None:
            return self._track_schema(conn, existing, work), False
        meta = adapter.get_work(key)
        if meta.languages and lang not in [x.lower() for x in meta.languages]:
            raise ApiError(422, "LANGUAGE_UNAVAILABLE", "this language is not offered by the source")
        with transaction(conn):
            track = catalog_write.find_track(conn, req.source_id, key, lang)
            created = track is None
            if track is None:
                track = catalog_write.insert_track(conn, work_id, req.source_id, meta, lang)
                if meta.cover_url:
                    catalog_write.register_cover(conn, req.source_id, meta.cover_url)
        return self._track_schema(conn, track, work), created

    # ---- work detail / languages (E23, E24) ------------------------------------------------
    def _track_schema(self, conn: Any, t: TrackRow, work: WorkRow) -> schemas.Track:
        refreshing = self.is_refreshing(t.id)  # sampled before the read, see units()
        out = schemas.track_schema(t, work.content_type, catalog_read.count_units(conn, t.id))
        return out.model_copy(update={"catalog": out.catalog.model_copy(update={"refreshing": refreshing})})

    def work_detail(self, conn: Any, profile_id: str, work_id: str) -> schemas.WorkDetail:
        with (
            self._lock
        ):  # sampled before the read: a page saved in between must not leave the client with old text
            reading = self._enriching.get(work_id, 0.0) is None
        work = self._work_for_profile(conn, profile_id, work_id)
        hidden = settings_repo.get_hidden_sources(conn, profile_id)
        tracks = [t for t in catalog_read.list_tracks(conn, work_id) if t.source_id not in hidden]
        cover = next(
            (catalog_read.cover_id_for(t.source_id, t.cover_url) for t in tracks if t.cover_url), None
        )
        base = schemas.work_summary(work, cover)
        return schemas.WorkDetail(
            **base.model_dump(),
            original_title=work.original_title,
            description=work.description,
            content_rating=work.content_rating,
            tracks=[self._track_schema(conn, t, work) for t in tracks],
            details_pending=self._details_pending(work, tracks) or reading,
        )

    def _remember_languages(self, source_id: str, source_key: str, meta: WorkMeta) -> None:
        with self._lock:
            self._languages[(source_id, source_key)] = (self._mono(), tuple(meta.languages))

    def work_languages(self, conn: Any, profile_id: str, work_id: str) -> schemas.WorkLanguages:
        self._work_for_profile(conn, profile_id, work_id)
        hidden = settings_repo.get_hidden_sources(conn, profile_id)
        seen: set[tuple[str, str]] = set()
        items: list[schemas.WorkLanguageItem] = []
        for t in catalog_read.list_tracks(conn, work_id):
            if t.source_id in hidden:
                continue
            k = (t.source_id, t.source_key)
            if k in seen:
                continue
            seen.add(k)
            with self._lock:
                memo = self._languages.get(k)
            if memo is not None and self._mono() - memo[0] < defaults.WORK_LANGUAGES_TTL_S:
                langs = memo[1]
            else:
                try:
                    adapter, _ = self._adapter(t.source_id)
                except SourceError as e:
                    if e.code == "disabled":
                        continue
                    raise
                except ApiError:  # the source was taken out of the app: it offers nothing any more
                    continue
                meta = adapter.get_work(t.source_key)
                self._remember_languages(t.source_id, t.source_key, meta)
                langs = tuple(meta.languages)
            items.append(
                schemas.WorkLanguageItem(
                    source_id=t.source_id, source_key=t.source_key, languages=list(langs)
                )
            )
        return schemas.WorkLanguages(items=items)

    # ---- units (E26, E27) ------------------------------------------------------------------
    def is_refreshing(self, track_id: str) -> bool:
        with self._lock:
            return track_id in self._refreshes

    def units(self, conn: Any, profile_id: str, track_id: str, *, force: bool = False) -> schemas.UnitList:
        track, work = self._track_for_profile(conn, profile_id, track_id)
        info = self._info_or_none(track.source_id)
        adapter: SourceAdapter | None = None
        if info is not None:
            try:
                adapter = self.registry.get(track.source_id)
            except SourceError as e:
                if e.code != "disabled":
                    raise  # disabled: stored units stay readable; nothing is refreshed
        stored = catalog_read.count_units(conn, track_id)
        error: SourceError | None = None
        if adapter is not None and info is not None and (force or self._stale(track)):
            rf, failure = self._ensure_refresh(track, adapter, info, force=force)
            error = failure
            if rf is not None:
                wait_for = (
                    rf.first
                    if info.progressive_catalog and stored == 0
                    else (None if info.progressive_catalog else rf.done)
                )
                if wait_for is not None:
                    wait_for.wait(_FIRST_BATCH_WAIT_S)
                # ``first`` is set a moment before ``done`` (and also on failure), so test the error itself, not
                # ``done``: otherwise a failed first fetch is served as an empty, error-free list.
                if rf.error is not None:
                    error = rf.error
        elif adapter is not None:
            with self._lock:
                failed = self._failed.get(track_id)
            error = failed[1] if failed else None
        # Sample ``refreshing`` BEFORE reading the stored state: a refresh commits its rows and the complete flag and
        # only then deregisters, so "not refreshing" read first means the rows read next are final. Sampling after
        # the read could report ``complete=False, refreshing=False`` (a state that never exists) and stop a poller.
        refreshing = self.is_refreshing(track_id)
        fresh = catalog_read.get_track(conn, track_id) or track
        rows = catalog_read.list_units(conn, track_id)
        if error is not None and not rows:
            raise error
        status = schemas.track_schema(fresh, work.content_type, len(rows)).catalog
        return schemas.UnitList(
            track_id=track_id,
            # of a source taken out of the app only downloaded units open (``works._with_local`` marks those)
            units=[schemas.unit_schema(r if info else replace(r, availability="unavailable")) for r in rows],
            catalog=status.model_copy(update={"refreshing": refreshing}),
            refresh_error=(
                schemas.RefreshError(code=_api_code(error), retry_after=error.retry_after) if error else None
            ),
        )

    @staticmethod
    def _stale(track: TrackRow) -> bool:
        if track.catalog_fetched_at is None:
            return True
        age = (clock.now() - clock.from_iso(track.catalog_fetched_at)).total_seconds()
        return age > defaults.CATALOG_STALE_AFTER_S

    def _ensure_refresh(
        self, track: TrackRow, adapter: SourceAdapter, info: SourceInfo, *, force: bool
    ) -> tuple[_Refresh | None, SourceError | None]:
        with self._lock:
            running = self._refreshes.get(track.id)
            if running is not None:
                return running, None
            failed = self._failed.get(track.id)
            if failed is not None and not force and self._mono() - failed[0] < _FAILURE_BACKOFF_S:
                return None, failed[1]
            last_full = self._last_full.get(track.id)
            incremental = (
                not force
                and track.catalog_complete
                and last_full is not None
                and self._mono() - last_full < defaults.CATALOG_FULL_REFRESH_S
            )
            rf = self._refreshes[track.id] = _Refresh()
        worker = threading.Thread(
            target=self._run_refresh,
            args=(rf, track, adapter, info, incremental),
            name=f"catalog-{track.id[:8]}",
            daemon=True,
        )
        with self._lock:
            self._workers = [t for t in self._workers if t.is_alive()]
            self._workers.append(worker)
        worker.start()
        return rf, None

    def _run_refresh(
        self, rf: _Refresh, track: TrackRow, adapter: SourceAdapter, info: SourceInfo, incremental: bool
    ) -> None:
        conn: sqlite3.Connection | None = None
        try:
            conn = connect(self._db_path)
            position = 0

            def progress(batch: Sequence[UnitMeta]) -> bool:
                nonlocal position
                assert conn is not None  # noqa: S101
                with transaction(conn):
                    new = catalog_write.upsert_batch(
                        conn,
                        track.id,
                        batch,
                        first_position=position,
                        newest_first=True,
                        seen_at=clock.now_iso(),
                    )
                position += len(batch)
                rf.first.set()
                if self._closed:
                    return False  # shutting down: stop after this batch (LATER 10)
                return not (
                    incremental and new == 0
                )  # False: a known chapter page ends an incremental update

            before = {u.id: u.availability for u in catalog_read.list_units(conn, track.id)}
            result: CatalogResult = adapter.list_units(
                track.source_key,
                track.language,
                ticket=Ticket(Priority.INTERACTIVE),
                progress=progress if info.progressive_catalog else None,
            )
            with transaction(conn):
                catalog_write.apply_catalog(conn, track.id, result, fetched_at=clock.now_iso())
            after = {u.id: u.availability for u in catalog_read.list_units(conn, track.id)}
            if any(before.get(uid, a) != a for uid, a in after.items()) and self.on_availability_changed:
                self.on_availability_changed()
            with self._lock:
                self._failed.pop(track.id, None)
                if result.complete and not result.stopped_early:
                    self._last_full[track.id] = self._mono()
        except SourceError as e:
            rf.error = e
        except Exception:
            log.exception("catalogue refresh failed for track %s", track.id)
            rf.error = SourceError("parse_error", "catalogue refresh failed")
        finally:
            if conn is not None:
                conn.close()
            with self._lock:
                self._refreshes.pop(track.id, None)
                if rf.error is not None:
                    self._failed[track.id] = (self._mono(), rf.error)
            rf.first.set()
            rf.done.set()

    # ---- track preferences (E44) -----------------------------------------------------------
    def track_preferences(self, conn: Any, profile_id: str, track_id: str) -> schemas.TrackPreferences:
        track, _ = self._track_for_profile(conn, profile_id, track_id)
        units = catalog_read.list_units(conn, track.id)
        return schemas.TrackPreferences(
            track_id=track.id,
            preferred_groups=track_prefs_repo.get(conn, profile_id, track.id),
            groups=track_prefs.groups_for_track(units),
        )

    def set_track_preferences(
        self, conn: Any, profile_id: str, track_id: str, body: schemas.TrackPreferencesWrite
    ) -> schemas.TrackPreferences:
        track, _ = self._track_for_profile(conn, profile_id, track_id)
        with transaction(conn):
            track_prefs_repo.put(conn, profile_id, track.id, body.preferred_groups)
        return self.track_preferences(conn, profile_id, track_id)

    # ---- covers (E28) ----------------------------------------------------------------------
    def cover(self, conn: Any, cover_id: str, *, wait_s: float | None = None) -> CachedFile | None:
        """The cover, or None when it is still being fetched after ``wait_s`` (default ``COVER_WAIT_S``; E28 answers 202: ask again)."""
        hit = self.caches.covers.get(cover_id)
        if hit is not None:
            self.covers.shrink_later(cover_id, hit)
            return hit  # no database access, no write (P-7)
        row = catalog_write.get_cover(conn, cover_id)
        if row is None:
            raise not_found()
        self._adapter(row.source_id)  # a disabled source answers at once
        return self.covers.wait(
            row.source_id, cover_id, row.url, self.cover_priority(cover_id), wait_s or defaults.COVER_WAIT_S
        )

    def _fetch_cover(self, source_id: str, url: str, ticket: Ticket) -> FetchedImage:
        return self._adapter(source_id)[0].fetch_cover(url, ticket=ticket)


def _api_code(e: SourceError) -> Any:
    from oneshelf.core.errors import SOURCE_ERROR_MAP

    return SOURCE_ERROR_MAP.get(e.code, (502, "SOURCE_FAILED"))[1]


def get_catalog_service(request: Request) -> CatalogService:
    """FastAPI dependency: the app's CatalogService, created on first use (app.py is a contract file)."""
    state = request.app.state
    svc: CatalogService | None = getattr(state, "catalog_service", None)
    if svc is None:
        with _CREATE_LOCK:
            svc = getattr(state, "catalog_service", None)
            if svc is None:
                svc = CatalogService(state.registry, state.caches, state.config.db_path)
                fetcher = getattr(state, "fetcher", None)
                if fetcher is not None:
                    svc.on_availability_changed = fetcher.unit_memo.clear
                state.catalog_service = svc
    return svc


_CREATE_LOCK = threading.Lock()
