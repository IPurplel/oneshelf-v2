"""E110-E119: household sign-in, the manager's household settings, and the server admin's invites (ARCHITECTURE 4.6).

Codes and passwords arrive in request bodies only, never in a path or query, so no access log holds them.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from oneshelf.api import schemas
from oneshelf.api.deps import (
    SESSION_COOKIE,
    clear_session_cookie,
    client_address,
    get_conn,
    get_sessions,
    get_sign_in_guard,
    require_manager,
    require_owner,
    session_state,
    set_session_cookie,
)
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.profiles import households, service
from oneshelf.profiles.models import HouseholdRow, InviteRow, ProfileRow
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore

router = APIRouter()


def _token(request: Request) -> str | None:
    return request.cookies.get(SESSION_COOKIE)


def _signed_in(
    request: Request, response: Response, token: str, household: HouseholdRow, profile: ProfileRow | None
) -> schemas.SessionState:
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return session_state(household, profile)


def _invite(row: InviteRow, names: dict[str, str]) -> schemas.HouseholdInvite:
    return schemas.HouseholdInvite(
        id=row.id,
        kind=row.kind,
        household_name=names.get(row.household_id or ""),
        created_at=row.created_at,
        expires_at=row.expires_at,
    )


# ---- any device -------------------------------------------------------------------------------------
@router.post("/household/session", response_model=schemas.SessionState)
def sign_in(
    data: schemas.HouseholdSignIn,
    request: Request,
    response: Response,
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_sign_in_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.SessionState:
    household, token = households.sign_in(
        conn,
        guard,
        sessions,
        _token(request),
        data.name,
        data.password,
        data.client_label,
        client_address(request),
    )
    return _signed_in(request, response, token, household, None)


@router.delete("/household/session", status_code=204)
def sign_out(
    request: Request,
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    """Signs this device out of the household (``DELETE /session`` only leaves the profile)."""
    service.end_session(conn, sessions, _token(request))
    response = Response(status_code=204)
    clear_session_cookie(response)
    return response


@router.post("/household-invites/check", response_model=schemas.InviteCheck)
def check_invite(data: schemas.InviteCode, conn: LazyConnection = Depends(get_conn)) -> schemas.InviteCheck:
    kind, name = households.check_invite(conn, data.code)
    return schemas.InviteCheck(kind=kind, household_name=name)


@router.post("/household-invites/accept", status_code=201, response_model=schemas.SessionState)
def accept_invite(
    data: schemas.InviteAccept,
    request: Request,
    response: Response,
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.SessionState:
    household, manager, token = households.accept_invite(conn, sessions, _token(request), data)
    return _signed_in(request, response, token, household, manager)


@router.post("/household-invites/reset", response_model=schemas.SessionState)
def reset_password(
    data: schemas.PasswordReset,
    request: Request,
    response: Response,
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.SessionState:
    household, token = households.reset_password(conn, sessions, _token(request), data)
    return _signed_in(request, response, token, household, None)


# ---- the manager ------------------------------------------------------------------------------------
@router.patch("/household", response_model=schemas.Household)
def update_household(
    data: schemas.HouseholdUpdate,
    request: Request,
    me: ProfileRow = Depends(require_manager),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.Household:
    token = _token(request)
    if not token:  # unreachable behind require_manager; defence in depth
        raise ApiError(401, "SIGN_IN_REQUIRED", "sign in to a household first")
    return schemas.household_schema(households.update_household(conn, sessions, me, token, data))


# ---- the server admin -------------------------------------------------------------------------------
@router.get("/households", response_model=schemas.HouseholdList)
def list_households(
    _: ProfileRow = Depends(require_owner), conn: LazyConnection = Depends(get_conn)
) -> schemas.HouseholdList:
    rows, invites = households.list_households(conn)
    names = {h.id: h.name for h in rows}
    return schemas.HouseholdList(
        items=[
            schemas.HouseholdListItem(id=h.id, name=h.name, mine=h.is_admin, created_at=h.created_at)
            for h in rows
        ],
        invites=[_invite(i, names) for i in invites],
    )


@router.post("/household-invites", status_code=201, response_model=schemas.HouseholdInviteCreated)
def create_invite(
    _: ProfileRow = Depends(require_owner), conn: LazyConnection = Depends(get_conn)
) -> schemas.HouseholdInviteCreated:
    row, code = households.invite(conn)
    return schemas.HouseholdInviteCreated(**_invite(row, {}).model_dump(), code=code)


@router.delete("/household-invites/{invite_id}", status_code=204)
def revoke_invite(
    invite_id: str, _: ProfileRow = Depends(require_owner), conn: LazyConnection = Depends(get_conn)
) -> Response:
    households.revoke_invite(conn, invite_id)
    return Response(status_code=204)


@router.post(
    "/households/{household_id}/reset-link", status_code=201, response_model=schemas.HouseholdInviteCreated
)
def create_reset_link(
    household_id: str, _: ProfileRow = Depends(require_owner), conn: LazyConnection = Depends(get_conn)
) -> schemas.HouseholdInviteCreated:
    row, code = households.reset_link(conn, household_id)
    return schemas.HouseholdInviteCreated(**_invite(row, {}).model_dump(), code=code)


@router.delete("/households/{household_id}", status_code=204)
def delete_household(
    household_id: str,
    request: Request,
    _: ProfileRow = Depends(require_owner),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    engine = getattr(request.app.state, "download_engine", None)
    households.delete_household(conn, sessions, engine, household_id)
    return Response(status_code=204)
