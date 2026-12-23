"""E3-E12 and E40-E42, E45: setup, session, profiles, own profile and settings, owner PIN, content filter, hidden sources.

Handlers are thin; the rules live in ``profiles/service.py``. Nothing here logs a request body.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Request, Response

from oneshelf.api.deps import (
    SESSION_COOKIE,
    clear_session_cookie,
    client_address,
    current_session,
    get_conn,
    get_fetcher,
    get_pin_guard,
    get_registry,
    get_sessions,
    require_owner,
    require_people_manager,
    require_profile,
    session_state,
    set_session_cookie,
)
from oneshelf.api.schemas import (
    ContentFilter,
    HiddenSources,
    Person,
    PersonCreate,
    PinChange,
    Profile,
    ProfileList,
    ProfileSettings,
    ProfileUpdate,
    SessionSelect,
    SessionState,
    SetupRequest,
    person_schema,
    profile_schema,
)
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.profiles import accounts_repo, repo, service
from oneshelf.profiles.models import ProfileRow, SessionView
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore, count_profiles, hash_token
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.sources.base import SourceRegistry

router = APIRouter()


# ---- E3-E6 ----------------------------------------------------------------------------------
@router.post("/setup", status_code=201, response_model=SessionState)
def setup(
    data: SetupRequest,
    request: Request,
    response: Response,
    conn: LazyConnection = Depends(get_conn),
) -> SessionState:
    roots = getattr(request.app.state, "storage_roots", None)
    if roots is not None and roots.blocked_reason is not None:  # the data-root guard: no fresh library
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage unavailable", reason="data_root")
    owner, token = service.setup_owner(conn, data)
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return session_state(conn, owner)


@router.get("/session", response_model=SessionState)
def get_session(
    request: Request,
    session: SessionView | None = Depends(current_session),
    sessions: SessionStore = Depends(get_sessions),
    conn: LazyConnection = Depends(get_conn),
) -> SessionState:
    if session is not None and session.profile is not None:
        if sessions.is_unlocked(session):
            return session_state(conn, session.profile)
        return session_state(conn, None, locked=session.profile.id)
    return session_state(conn, None, setup_required=count_profiles(conn) == 0)


@router.put("/session", response_model=SessionState)
def select_session(
    data: SessionSelect,
    request: Request,
    response: Response,
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_pin_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> SessionState:
    profile, token = service.select_profile(
        conn,
        guard,
        sessions,
        request.cookies.get(SESSION_COOKIE),
        data.profile_id,
        data.client_label,
        data.pin,
        client_address(request),
    )
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return session_state(conn, profile)


@router.delete("/session", status_code=204)
def delete_session(
    request: Request,
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    """Leave the profile ("switch profile"). With accounts on the browser keeps the accounts signed in on it;
    signing one out is ``DELETE /accounts/device/{id}``."""
    token = request.cookies.get(SESSION_COOKIE)
    if token and accounts_repo.accounts_on(conn):
        service.leave_profile(conn, sessions, token)
        return Response(status_code=204)
    service.end_session(conn, sessions, token)
    response = Response(status_code=204)
    clear_session_cookie(response)
    return response


# ---- E7-E10 ---------------------------------------------------------------------------------
@router.get("/profiles", response_model=ProfileList)
def list_profiles(request: Request, conn: LazyConnection = Depends(get_conn)) -> ProfileList:
    """The picker. With accounts on: only those signed in on this browser (nothing says that others exist)."""
    if accounts_repo.accounts_on(conn):
        token = request.cookies.get(SESSION_COOKIE)
        rows = accounts_repo.list_device(conn, hash_token(token)) if token else []
    else:
        rows = repo.list_profiles(conn)
    return ProfileList(items=[profile_schema(p) for p in rows])


@router.post("/profiles", status_code=201, response_model=Person)
def create_profile(
    data: PersonCreate,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
) -> Person:
    return person_schema(service.create_profile(conn, me, data))


@router.patch("/profiles/{profile_id}", response_model=Person)
def update_profile(
    profile_id: str,
    data: ProfileUpdate,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Person:
    return person_schema(service.update_profile(conn, sessions, me, profile_id, data))


@router.delete("/profiles/{profile_id}", status_code=204)
def delete_profile(
    profile_id: str,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    service.delete_profile(conn, sessions, me, profile_id)
    return Response(status_code=204)


# ---- E11-E12 --------------------------------------------------------------------------------
@router.get("/me", response_model=Profile)
def get_me(me: ProfileRow = Depends(require_profile)) -> Profile:
    return profile_schema(me)


@router.patch("/me", response_model=Profile)
def patch_me(
    data: ProfileUpdate,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Profile:
    return profile_schema(service.update_profile(conn, sessions, me, me.id, data))


@router.get("/me/settings", response_model=ProfileSettings)
def get_my_settings(
    me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> ProfileSettings:
    return service.effective_settings(conn, me)


@router.patch("/me/settings", response_model=ProfileSettings)
def patch_my_settings(
    patch: Annotated[dict[str, Any], Body()],
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    registry: SourceRegistry = Depends(get_registry),
) -> ProfileSettings:
    return service.patch_settings(conn, registry, me, patch)


# ---- E40-E42 --------------------------------------------------------------------------------
@router.put("/me/pin", status_code=204)
def change_pin(
    data: PinChange,
    request: Request,
    owner: ProfileRow = Depends(require_owner),
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_pin_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:  # unreachable behind require_owner; defence in depth
        raise ApiError(401, "PROFILE_REQUIRED", "choose a profile first")
    service.change_owner_pin(conn, guard, sessions, owner, token, data, client_address(request))
    return Response(status_code=204)


@router.get("/profiles/{profile_id}/content-filter", response_model=ContentFilter)
def get_content_filter(
    profile_id: str,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
) -> ContentFilter:
    return service.get_content_filter(conn, me, profile_id)


@router.put("/profiles/{profile_id}/content-filter", response_model=ContentFilter)
def put_content_filter(
    profile_id: str,
    data: ContentFilter,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
    fetcher: ReaderFetcher = Depends(get_fetcher),
) -> ContentFilter:
    out = service.set_content_filter(conn, me, profile_id, data)
    fetcher.unit_memo.clear()  # as for hidden sources: the new filter applies to the reader at once
    return out


@router.get("/profiles/{profile_id}/hidden-sources", response_model=HiddenSources)
def get_hidden_sources(
    profile_id: str,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
) -> HiddenSources:
    return service.get_hidden_sources(conn, me, profile_id)


@router.put("/profiles/{profile_id}/hidden-sources", response_model=HiddenSources)
def put_hidden_sources(
    profile_id: str,
    data: HiddenSources,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
    registry: SourceRegistry = Depends(get_registry),
    fetcher: ReaderFetcher = Depends(get_fetcher),
) -> HiddenSources:
    out = service.set_hidden_sources(conn, registry.ids(), me, profile_id, data)
    fetcher.unit_memo.clear()  # the reader's per-unit decisions must not outlive the owner's change
    return out
