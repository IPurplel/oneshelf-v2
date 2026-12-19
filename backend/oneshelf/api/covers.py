"""E28 GET /covers/{cover_id}: validated image bytes with the section 3.3 binary headers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from oneshelf.api.deps import get_conn, require_profile
from oneshelf.db.connection import LazyConnection
from oneshelf.library.catalog import CatalogService, get_catalog_service
from oneshelf.profiles.models import ProfileRow

router = APIRouter()

IMAGE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "sandbox; default-src 'none'",
    "Cache-Control": "private, max-age=604800, immutable",
}


@router.get("/covers/{cover_id}")
def cover(
    cover_id: str,
    _: ProfileRow = Depends(require_profile),
    catalog: CatalogService = Depends(get_catalog_service),
    conn: LazyConnection = Depends(get_conn),
) -> Response:
    f = catalog.cover(conn, cover_id)
    data = f.data if f.data is not None else f.path.read_bytes()
    return Response(data, media_type=f.media_type, headers={**IMAGE_HEADERS, "X-OneShelf-Cache": f.tier})
