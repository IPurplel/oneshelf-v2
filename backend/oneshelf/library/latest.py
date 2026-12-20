"""E43: a source's own "latest" list (the Home row "New on 3asq").

Same rules as search (ARCHITECTURE 4.5, O-8): a source hidden from the profile is 404; the profile's content
filter is applied (and part of the cache key, so profiles with different filters never share an answer); answers
are cached in memory for ``LATEST_CACHE_TTL_S`` under ``(source, "latest", page, filter)``; a cache hit touches
neither the network nor the database writes. Covers of the listing are registered (first 6 INTERACTIVE, the rest
PREFETCH when fetched: ``CatalogService.cover_priority``, phase-1 LATER 9).
"""

from __future__ import annotations

from typing import Any

from fastapi import Request

from oneshelf.api import schemas
from oneshelf.library.catalog import CatalogService, get_catalog_service, not_found
from oneshelf.library.catalog_read import rating_allowed
from oneshelf.profiles import settings_repo
from oneshelf.sources.base import SourceError


class LatestService:
    def __init__(self, catalog: CatalogService) -> None:
        self._catalog = catalog

    def latest(self, conn: Any, profile_id: str, source_id: str, page: int) -> schemas.SearchPage:
        catalog = self._catalog
        if source_id in settings_repo.get_hidden_sources(conn, profile_id):
            raise not_found("unknown source")
        adapter, info = catalog._adapter(source_id)  # noqa: SLF001  (disabled -> SourceError, unknown -> 404)
        if "latest" not in info.capabilities:
            raise SourceError("capability", "this source has no latest list")
        allowed = settings_repo.allowed_ratings(conn, profile_id, info.rating_scheme)
        key = (source_id, "latest", page, None if allowed is None else tuple(sorted(allowed)))
        cached = catalog.latest_cache.get(key)
        if cached is not None:
            return cached
        res = catalog.latest_flight.do(f"{source_id}:{page}", lambda: adapter.latest(page))
        items = [i for i in res.items if rating_allowed(i.content_rating, allowed)]
        out = schemas.SearchPage(
            source_id=source_id,
            query="",
            page=page,
            items=catalog._register(conn, source_id, items),  # noqa: SLF001
            next_page=res.next_page,
            hidden_by_filter=len(res.items) - len(items),
        )
        catalog.latest_cache.put(key, out)
        return out


def get_latest_service(request: Request) -> LatestService:
    """FastAPI dependency (app.py is a contract file): built on first use, one per app."""
    state = request.app.state
    svc: LatestService | None = getattr(state, "latest_service", None)
    if svc is None:
        svc = state.latest_service = LatestService(get_catalog_service(request))
    return svc
