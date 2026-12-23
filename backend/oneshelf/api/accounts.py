"""E110-E118: sign-in and sign-up with a username and password, one's own account, and the people one added (ARCHITECTURE 4.6).

Usernames and passwords arrive in request bodies only, never in a path or query, so no access log holds them.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from oneshelf.api import schemas
from oneshelf.api.deps import (
    SESSION_COOKIE,
    client_address,
    get_conn,
    get_sessions,
    get_sign_in_guard,
    get_sign_up_guard,
    require_owner,
    require_people_manager,
    require_profile,
    session_state,
    set_session_cookie,
)
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.profiles import accounts, accounts_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore
from oneshelf.profiles.sign_up_guard import SignUpGuard

router = APIRouter()


def _token(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:  # unreachable behind require_profile; defence in depth
        raise ApiError(401, "PROFILE_REQUIRED", "choose a profile first")
    return token


@router.post("/accounts/sign-in", response_model=schemas.SessionState)
def sign_in(
    data: schemas.SignIn,
    request: Request,
    response: Response,
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_sign_in_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.SessionState:
    profile, token = accounts.sign_in(
        conn,
        guard,
        sessions,
        request.cookies.get(SESSION_COOKIE),
        data.username,
        data.password,
        data.client_label,
        client_address(request),
    )
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return session_state(conn, profile)


@router.post("/accounts/sign-up", response_model=schemas.SessionState, status_code=201)
def sign_up(
    data: schemas.SignUp,
    request: Request,
    response: Response,
    conn: LazyConnection = Depends(get_conn),
    guard: SignUpGuard = Depends(get_sign_up_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.SessionState:
    profile, token = accounts.sign_up(
        conn, guard, sessions, request.cookies.get(SESSION_COOKIE), data, client_address(request)
    )
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return session_state(conn, profile)


@router.put("/accounts/sign-up", response_model=schemas.SignUpSetting)
def set_sign_up(
    data: schemas.SignUpSetting,
    _: ProfileRow = Depends(require_owner),
    conn: LazyConnection = Depends(get_conn),
) -> schemas.SignUpSetting:
    """The owner opens or closes sign-up. Accounts that exist are not affected."""
    accounts.set_sign_up_open(conn, data.open)
    return data


@router.delete("/accounts/device/{profile_id}", status_code=204)
def forget_on_device(
    profile_id: str,
    request: Request,
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    """Sign out of this browser. The same answer for an account that is not on it."""
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        accounts.forget_on_device(conn, sessions, token, profile_id)
    return Response(status_code=204)


@router.get("/me/account", response_model=schemas.Person)
def get_own_account(me: ProfileRow = Depends(require_profile)) -> schemas.Person:
    return schemas.person_schema(me)


@router.put("/me/account", response_model=schemas.Person)
def update_own_account(
    data: schemas.OwnAccountUpdate,
    request: Request,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_sign_in_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.Person:
    row = accounts.update_own(conn, guard, sessions, me, _token(request), data, client_address(request))
    return schemas.person_schema(row)


@router.post("/me/verify-password", status_code=204)
def verify_password(
    data: schemas.PasswordCheck,
    request: Request,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    guard: PinGuard = Depends(get_sign_in_guard),
    sessions: SessionStore = Depends(get_sessions),
) -> Response:
    accounts.verify_password(
        conn, guard, sessions, me, _token(request), data.password, client_address(request)
    )
    return Response(status_code=204)


@router.get("/people", response_model=schemas.PersonList)
def list_people(
    me: ProfileRow = Depends(require_people_manager), conn: LazyConnection = Depends(get_conn)
) -> schemas.PersonList:
    """Only the people ``me`` added. That someone may add people is all the owner learns about theirs."""
    return schemas.PersonList(items=[schemas.person_schema(p) for p in accounts_repo.list_people(conn, me)])


@router.put("/people/{profile_id}/account", response_model=schemas.Person)
def update_person_account(
    profile_id: str,
    data: schemas.PersonAccountUpdate,
    me: ProfileRow = Depends(require_people_manager),
    conn: LazyConnection = Depends(get_conn),
    sessions: SessionStore = Depends(get_sessions),
) -> schemas.Person:
    return schemas.person_schema(accounts.update_person(conn, sessions, me, profile_id, data))
