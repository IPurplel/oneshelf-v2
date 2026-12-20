"""E60-E64 and E69: follows of the calling profile (P4-2; docs/plan/phase-4.md §4.3).

Registered by app.py from P4-0 on; the owning package adds the routes. Handlers stay thin (CLAUDE.md): the
profile always comes from the session, the logic is in ``follows.service``."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from oneshelf.api.deps import get_conn, get_corrections, get_registry, require_profile
from oneshelf.api.schemas import (
    FollowCheckRequested,
    FollowItem,
    FollowList,
    FollowRemoved,
    FollowWrite,
    WorkFollows,
)
from oneshelf.db.connection import LazyConnection
from oneshelf.events.types import EventPublisher
from oneshelf.follows import runtime
from oneshelf.follows.service import FollowService
from oneshelf.follows.types import ReleaseSink
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.base import SourceRegistry

router = APIRouter()


def _retitle(
    items: list[FollowItem], conn: LazyConnection, profile_id: str, store: CorrectionStore
) -> list[FollowItem]:
    """The viewer's corrected title (phase 5, E96) instead of the source's, for the lists that show titles."""
    corr = store.for_profile(conn, profile_id)
    return [
        i.model_copy(update={"work_title": c.title}) if (c := corr.get(i.work_id)) and c.title else i
        for i in items
    ]


def get_follow_service(request: Request, registry: SourceRegistry = Depends(get_registry)) -> FollowService:
    publisher: EventPublisher = runtime.get_publisher(request)
    sink: ReleaseSink = runtime.get_release_sink(request)
    catalog = getattr(request.app.state, "catalog_service", None)
    return FollowService(
        registry,
        publisher=publisher,
        sink=sink,
        scheduler=runtime.get_follow_scheduler(request),
        is_refreshing=(lambda track_id: bool(catalog.is_refreshing(track_id)))
        if catalog
        else (lambda _t: False),
    )


@router.get("/follows", response_model=FollowList)
def list_follows(
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    svc: FollowService = Depends(get_follow_service),
    corrections: CorrectionStore = Depends(get_corrections),
) -> FollowList:
    return FollowList(items=_retitle(svc.list_for_profile(conn, me.id), conn, me.id, corrections))


@router.get("/works/{work_id}/follows", response_model=WorkFollows)
def work_follows(
    work_id: str,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    svc: FollowService = Depends(get_follow_service),
    corrections: CorrectionStore = Depends(get_corrections),
) -> WorkFollows:
    view = svc.for_work(conn, me.id, work_id)
    tracks = [
        t.model_copy(update={"following": _retitle([t.following], conn, me.id, corrections)[0]})
        if t.following
        else t
        for t in view.tracks
    ]
    return view.model_copy(update={"tracks": tracks})


@router.put("/follows/{track_id}", response_model=FollowItem)
def follow(
    track_id: str,
    body: FollowWrite,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    svc: FollowService = Depends(get_follow_service),
    corrections: CorrectionStore = Depends(get_corrections),
) -> FollowItem:
    return _retitle(
        [svc.follow(conn, me.id, track_id, notify=body.notify, download_new=body.download_new)],
        conn,
        me.id,
        corrections,
    )[0]


@router.delete("/follows/{track_id}", response_model=FollowRemoved)
def unfollow(
    track_id: str,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    svc: FollowService = Depends(get_follow_service),
) -> FollowRemoved:
    return svc.unfollow(conn, me.id, track_id)


@router.post("/follows/{track_id}/restore", response_model=FollowItem)
def restore(
    track_id: str,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    svc: FollowService = Depends(get_follow_service),
    corrections: CorrectionStore = Depends(get_corrections),
) -> FollowItem:
    return _retitle([svc.restore(conn, me.id, track_id)], conn, me.id, corrections)[0]


@router.post("/follows/{track_id}/check", response_model=FollowCheckRequested)
def check_now(
    track_id: str,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    svc: FollowService = Depends(get_follow_service),
) -> FollowCheckRequested:
    return svc.request_check(conn, me.id, track_id)
