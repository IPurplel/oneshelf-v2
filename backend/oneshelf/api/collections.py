"""E80-E84 collections. Thin routes: logic in ``organise.collections``; the profile always comes from the session."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response

from oneshelf.api.deps import get_conn, get_corrections, require_profile
from oneshelf.api.schemas import (
    CollectionCreate,
    CollectionDetail,
    CollectionItemsOrder,
    CollectionList,
    CollectionOrder,
    CollectionPatch,
    CollectionSummary,
)
from oneshelf.db.connection import LazyConnection
from oneshelf.organise import collections as svc
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow

router = APIRouter(tags=["collections"])


@router.get("/collections", response_model=CollectionList)
def list_collections(
    work_id: str | None = Query(None, max_length=64),
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> CollectionList:
    return svc.list_collections(conn, me.id, work_id)


@router.post("/collections", response_model=CollectionSummary, status_code=201)
def create_collection(
    body: CollectionCreate,
    response: Response,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> CollectionSummary:
    summary, created = svc.create(conn, me.id, body)
    response.status_code = 201 if created else 200
    return summary


# `order` routes before `{collection_id}` so the literal segment is never read as an id.
@router.put("/collections/order", response_model=CollectionList)
def order_collections(
    body: CollectionOrder, me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> CollectionList:
    return svc.reorder(conn, me.id, body.collection_ids)


@router.get("/collections/{collection_id}", response_model=CollectionDetail)
def get_collection(
    collection_id: str,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    corrections: CorrectionStore = Depends(get_corrections),
) -> CollectionDetail:
    return svc.detail(conn, me.id, collection_id, corrections)


@router.patch("/collections/{collection_id}", response_model=CollectionSummary)
def patch_collection(
    collection_id: str,
    body: CollectionPatch,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> CollectionSummary:
    return svc.patch(conn, me.id, collection_id, body)


@router.delete("/collections/{collection_id}", status_code=204)
def delete_collection(
    collection_id: str, me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> Response:
    svc.delete(conn, me.id, collection_id)
    return Response(status_code=204)


@router.put("/collections/{collection_id}/items/order", response_model=CollectionDetail)
def order_items(
    collection_id: str,
    body: CollectionItemsOrder,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    corrections: CorrectionStore = Depends(get_corrections),
) -> CollectionDetail:
    return svc.reorder_items(conn, me.id, collection_id, body.work_ids, corrections)


@router.put("/collections/{collection_id}/items/{work_id}", status_code=204)
def put_item(
    collection_id: str,
    work_id: str,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> Response:
    svc.item_put(conn, me.id, collection_id, work_id)
    return Response(status_code=204)


@router.delete("/collections/{collection_id}/items/{work_id}", status_code=204)
def delete_item(
    collection_id: str,
    work_id: str,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> Response:
    svc.item_delete(conn, me.id, collection_id, work_id)
    return Response(status_code=204)
