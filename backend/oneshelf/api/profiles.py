"""E3-E12 and E40-E42, E45: setup, session, profiles, own profile and settings, manager PIN, content filter, hidden sources.

Handlers are thin; the rules live in ``profiles/service.py``. Nothing here logs a request body.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Request, Response

from oneshelf.api.deps import (
    SESSION_COOKIE,
    clear_session_cookie,
    client_address,
    current_household,
    current_session,
    get_conn,
    get_fetcher,
    get_pin_guard,
    get_registry,
    get_sessions,
    require_household,
    require_manager,
    require_profile,
    session_state,
    set_session_cookie,
)
from oneshelf.api.schemas import (
    ContentFilter,
    HiddenSources,
    PinChange,
    Profile,
    ProfileCreate,
    ProfileList,
    ProfileSettings,
    ProfileUpdate,
    SessionSelect,
    SessionState,
    SetupRequest,
    profile_schema,
)
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.profiles import repo, service
from oneshelf.profiles.models import HouseholdRow, ProfileRow, SessionView
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore, count_profiles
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
    household, owner, token = service.setup_owner(conn, data)
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return session_state(household, owner)


@router.get("/session", response_model=SessionState)
def get_session(
    request: Request,
    session: SessionView | None = Depends(current_session),
    household: HouseholdRow | None = Depends(current_household),
    sessions: SessionStore = Depends(get_sessions),
    conn: LazyConnection = Depends(get_conn),
) -> SessionState:
    if household is None:
        if count_profiles(conn) == 0:
            return SessionState(household=None, sign_in_required=False, profile=None, setup_required=True)
        return session_state(None)
    if session is not None and session.profile is not None:
        if sessions.is_unlocked(session):
            return session_state(household, session.profile)
        return session_state(household, locked=session.profile.id)
    return session_state(household)


@router.put("/session", response_model=SessionState)
def select_session(
    data: SessionSelect,
    request: Request,
    response: Response,
    household: HouseholdRow = Depends(require_household),
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_pin_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> SessionState:
    profile, token = service.select_profile(
        conn,
        guard,
        sessions,
        household,
        request.cookies.get(SESSION_COOKIE),
        data.profile_id,
        data.client_label,
        data.pin,
        client_address(request),
    )
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return session_state(household, profile)


@router.delete("/session", status_code=204)
def delete_session(
    request: Request,
    session: SessionView | None = Depends(current_session),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    """Leave the profile ("switch profile"). A device signed in with a password stays in its household; signing it
    out is ``DELETE /household/session``."""
    if session is not None and session.household is not None and session.household.has_password:
        service.leave_profile(conn, sessions, session.token_hash)
        return Response(status_code=204)
    service.end_session(conn, sessions, request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=204)
    clear_session_cookie(response)
    return response


# ---- E7-E10 ---------------------------------------------------------------------------------
@router.get("/profiles", response_model=ProfileList)
def list_profiles(
    household: HouseholdRow = Depends(require_household), conn: LazyConnection = Depends(get_conn)
) -> ProfileList:
    return ProfileList(items=[profile_schema(p) for p in repo.list_household(conn, household.id)])


@router.post("/profiles", status_code=201, response_model=Profile)
def create_profile(
    data: ProfileCreate, me: ProfileRow = Depends(require_manager), conn: LazyConnection = Depends(get_conn)
) -> Profile:
    return profile_schema(service.create_profile(conn, me, data))


@router.patch("/profiles/{profile_id}", response_model=Profile)
def update_profile(
    profile_id: str,
    data: ProfileUpdate,
    me: ProfileRow = Depends(require_manager),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Profile:
    return profile_schema(service.update_profile(conn, sessions, me, profile_id, data))


@router.delete("/profiles/{profile_id}", status_code=204)
def delete_profile(
    profile_id: str,
    me: ProfileRow = Depends(require_manager),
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
    me: ProfileRow = Depends(require_manager),
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_pin_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:  # unreachable behind require_manager; defence in depth
        raise ApiError(401, "PROFILE_REQUIRED", "choose a profile first")
    service.change_manager_pin(conn, guard, sessions, me, token, data, client_address(request))
    return Response(status_code=204)


@router.get("/profiles/{profile_id}/content-filter", response_model=ContentFilter)
def get_content_filter(
    profile_id: str, me: ProfileRow = Depends(require_manager), conn: LazyConnection = Depends(get_conn)
) -> ContentFilter:
    return service.get_content_filter(conn, me, profile_id)


@router.put("/profiles/{profile_id}/content-filter", response_model=ContentFilter)
def put_content_filter(
    profile_id: str,
    data: ContentFilter,
    me: ProfileRow = Depends(require_manager),
    conn: LazyConnection = Depends(get_conn),
    fetcher: ReaderFetcher = Depends(get_fetcher),
) -> ContentFilter:
    out = service.set_content_filter(conn, me, profile_id, data)
    fetcher.unit_memo.clear()  # as for hidden sources: the new filter applies to the reader at once
    return out


@router.get("/profiles/{profile_id}/hidden-sources", response_model=HiddenSources)
def get_hidden_sources(
    profile_id: str, me: ProfileRow = Depends(require_manager), conn: LazyConnection = Depends(get_conn)
) -> HiddenSources:
    return service.get_hidden_sources(conn, me, profile_id)


@router.put("/profiles/{profile_id}/hidden-sources", response_model=HiddenSources)
def put_hidden_sources(
    profile_id: str,
    data: HiddenSources,
    me: ProfileRow = Depends(require_manager),
    conn: LazyConnection = Depends(get_conn),
    registry: SourceRegistry = Depends(get_registry),
    fetcher: ReaderFetcher = Depends(get_fetcher),
) -> HiddenSources:
    out = service.set_hidden_sources(conn, registry.ids(), me, profile_id, data)
    fetcher.unit_memo.clear()  # the reader's per-unit decisions must not outlive the owner's change
    return out
