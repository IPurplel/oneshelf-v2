"""E97-E99 smart shelves (P5-6). Thin routes: logic in ``organise.smart``, SQL in ``organise.smart_repo``.

Static routes (``order``, ``preview``) are declared before ``{shelf_id}`` so they are never read as ids.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response

from oneshelf.api.deps import get_conn, get_corrections, require_profile
from oneshelf.api.schemas import (
    SmartQuery,
    SmartShelf,
    SmartShelfCreate,
    SmartShelfItems,
    SmartShelfList,
    SmartShelfOrder,
    SmartShelfPatch,
)
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import smart
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults

router = APIRouter(tags=["smart_shelves"])


@router.get("/smart-shelves", response_model=SmartShelfList)
def list_shelves(
    me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> SmartShelfList:
    return SmartShelfList(items=smart.list_shelves(conn, me.id))


@router.post("/smart-shelves", response_model=SmartShelf, status_code=201)
def create_shelf(
    body: SmartShelfCreate,
    response: Response,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> SmartShelf:
    shelf, created = smart.create(conn, me.id, body)
    response.status_code = 201 if created else 200
    return shelf


@router.put("/smart-shelves/order", response_model=SmartShelfList)
def order_shelves(
    body: SmartShelfOrder, me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> SmartShelfList:
    return SmartShelfList(items=smart.reorder(conn, me.id, body.smart_shelf_ids))


@router.post("/smart-shelves/preview", response_model=SmartShelfItems)
def preview(
    body: SmartQuery,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    store: CorrectionStore = Depends(get_corrections),
) -> SmartShelfItems:
    return smart.evaluate(conn, store, me.id, body, None)


@router.get("/smart-shelves/{shelf_id}", response_model=SmartShelf)
def get_shelf(
    shelf_id: str, me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> SmartShelf:
    return smart.get(conn, me.id, shelf_id)


@router.patch("/smart-shelves/{shelf_id}", response_model=SmartShelf)
def patch_shelf(
    shelf_id: str,
    body: SmartShelfPatch,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> SmartShelf:
    return smart.patch(conn, me.id, shelf_id, body)


@router.delete("/smart-shelves/{shelf_id}", status_code=204)
def delete_shelf(
    shelf_id: str, me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> Response:
    smart.delete(conn, me.id, shelf_id)
    return Response(status_code=204)


@router.get("/smart-shelves/{shelf_id}/items", response_model=SmartShelfItems)
def shelf_items(
    shelf_id: str,
    limit: int | None = Query(None, ge=1, le=defaults.SMART_SHELF_ITEMS_MAX),
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    store: CorrectionStore = Depends(get_corrections),
) -> SmartShelfItems:
    return smart.items(conn, store, me.id, shelf_id, limit)
