"""An account per person (ARCHITECTURE 4.6): sign-in, own username and password, and what the person who added
somebody may do for them.

Accounts are off until the owner sets a password; until then the picker lists everyone, as before. Once on, a browser
is told only about the accounts that signed in on it, and a person only about the people they added themselves.
Passwords travel as ``SecretStr`` and are never logged, stored in clear or put in an error.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
import unicodedata
from typing import Any, get_args

from pydantic import SecretStr

from oneshelf.api.schemas import OwnAccountUpdate, PersonAccountUpdate, ProfileColor, SignUp
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.files import limits_repo
from oneshelf.profiles import accounts_repo as arepo
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles import repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore, hash_token
from oneshelf.profiles.sign_up_guard import SignUpGuard
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.accounts")


# ---- names and passwords ------------------------------------------------------------------------
def username_key(name: str) -> str:
    """What sign-in matches: case, width and the keyboard's digits do not matter."""
    return unicodedata.normalize("NFKC", name.strip()).casefold().translate(pin_mod.DIGIT_MAP)


def _password(value: SecretStr) -> str:
    """One password whatever keyboard typed it: NFKC, and Arabic-Indic digits as ASCII digits."""
    return unicodedata.normalize("NFKC", value.get_secret_value()).translate(pin_mod.DIGIT_MAP)


def hash_password(value: SecretStr) -> str:
    return pin_mod.hash_pin(_password(value))  # the same salted scrypt as the PIN


def _invalid(field: str, msg: str) -> ApiError:
    return ApiError(
        422, "VALIDATION_FAILED", "request validation failed", errors=[{"loc": ["body", field], "msg": msg}]
    )


def username_taken() -> ApiError:
    return ApiError(409, "USERNAME_TAKEN", "choose another username")


def is_username_clash(error: sqlite3.IntegrityError) -> bool:
    return "username_key" in str(error)


def account_suspended() -> ApiError:
    return ApiError(403, "ACCOUNT_SUSPENDED", "the owner has suspended this account")


def _off() -> ApiError:
    return ApiError(409, "ACCOUNTS_OFF", "the owner has not turned accounts on")


_decoys: dict[int, str] = {}


def _decoy() -> str:
    """A hash of nothing anyone can type, at the current cost."""
    cost = defaults.PIN_SCRYPT_LOG2_N
    if cost not in _decoys:
        _decoys[cost] = pin_mod.hash_pin(secrets.token_urlsafe(32))
    return _decoys[cost]


def _locked(e: ApiError) -> ApiError:
    return ApiError(
        429, "SIGN_IN_LOCKED", "too many wrong tries; try again later", retry_after=e.extra.get("retry_after")
    )


def _check(guard: PinGuard, key: str, client: str, stored: str | None, password: SecretStr) -> bool:
    """One counted attempt. The same work whether or not the account exists (``stored`` None)."""
    try:
        attempt = guard.begin(key, client, stored or "")
    except ApiError as e:
        raise _locked(e) from None
    try:
        good = pin_mod.verify_pin(_password(password), stored or _decoy()) and stored is not None
    except BaseException:
        attempt.release()
        raise
    if good:
        attempt.ok()
        return True
    attempt.failed()
    log.info("password outcome=failed client=%s", client)
    try:
        guard.check(key, client, stored or "")
    except ApiError as e:
        raise _locked(e) from None
    return False


# ---- sign-in ------------------------------------------------------------------------------------
def sign_in(
    conn: Any,
    guard: PinGuard,
    sessions: SessionStore,
    old_token: str | None,
    username: str,
    password: SecretStr,
    client_label: str | None,
    client: str,
) -> tuple[ProfileRow, str]:
    """A wrong username and a wrong password give the same answer after the same work, so neither the text nor the
    time tells which accounts exist. The browser gets a new token and keeps the accounts already on it."""
    if not arepo.accounts_on(conn):
        raise _off()
    key = username_key(username)
    found = arepo.credentials(conn, key)
    stored = found[1] if found is not None else None
    failed = ApiError(401, "SIGN_IN_FAILED", "wrong username or password")
    if not _check(guard, key, client, stored, password) or found is None or stored is None:
        raise failed
    profile_id = found[0]
    if limits_repo.is_suspended(conn, profile_id):  # only told to someone who knows the password
        raise account_suspended()
    rehash = hash_password(password) if pin_mod.needs_rehash(stored) else None
    with transaction(conn):
        if arepo.credentials(conn, key) != found:
            raise failed  # changed while scrypt ran
        if rehash is not None:
            arepo.set_password_rehash(conn, profile_id, stored, rehash)
        token = _enter(conn, old_token, profile_id, client_label)
        profile = repo.get_profile(conn, profile_id)
    if old_token:
        sessions.invalidate(hash_token(old_token))
    if profile is None:  # cannot happen: read in the transaction that matched it
        raise failed
    log.info("sign-in outcome=ok profile=%s client=%s", profile_id, client)
    return profile, token


def _enter(conn: Any, old_token: str | None, profile_id: str, client_label: str | None) -> str:
    """Put an account on this browser and open it (inside the caller's transaction). Returns the new session token."""
    label = client_label.strip()[:40] or None if client_label else None
    token = secrets.token_urlsafe(32)
    th, now = hash_token(token), clock.now_iso()
    if old_token and arepo.rotate_token(conn, hash_token(old_token), th):
        repo.set_session_profile(conn, th, profile_id, label, now)
    else:
        repo.create_session(conn, th, profile_id, label, now)
    arepo.add_to_device(conn, th, profile_id)
    return token


# ---- sign-up ------------------------------------------------------------------------------------
_COLORS = get_args(ProfileColor)


def sign_up(
    conn: Any,
    guard: SignUpGuard,
    sessions: SessionStore,
    old_token: str | None,
    data: SignUp,
    client: str,
) -> tuple[ProfileRow, str]:
    """Someone makes their own account, while accounts are on and the owner has not closed sign-up. They get an empty
    library, the default content filter and none of the owner's imported files, and they are told about nobody."""

    def allowed() -> None:
        if not arepo.accounts_on(conn):
            raise _off()
        if not arepo.sign_up_open(conn):
            raise ApiError(403, "SIGN_UP_CLOSED", "the owner has closed sign-up")
        if arepo.count_self_created(conn) >= defaults.SIGN_UP_MAX_ACCOUNTS:
            raise ApiError(409, "PROFILE_LIMIT", "no more accounts can be made here")

    allowed()
    name = " ".join(data.name.split())
    if not name:
        raise _invalid("name", "name must not be blank")
    guard.admit(client)
    password_hash = hash_password(data.password)
    try:
        with transaction(conn):
            allowed()  # again: scrypt took a while
            row = repo.insert_profile(
                conn,
                name=name,
                avatar=name[:2],
                color=secrets.choice(_COLORS),
                ui_language=data.ui_language,
                is_owner=False,
                self_created=True,
            )
            arepo.set_username(conn, row.id, data.username, username_key(data.username))
            arepo.set_password_hash(conn, row.id, password_hash, temp=False)
            token = _enter(conn, old_token, row.id, data.client_label)
            profile = repo.get_profile(conn, row.id) or row
    except sqlite3.IntegrityError as e:
        if is_username_clash(e):
            raise username_taken() from None
        raise
    guard.made(client)
    if old_token:
        sessions.invalidate(hash_token(old_token))
    log.info("sign-up outcome=ok profile=%s client=%s", profile.id, client)
    return profile, token


def set_sign_up_open(conn: Any, value: bool) -> None:
    with transaction(conn):
        arepo.set_sign_up_open(conn, value)
    log.info("sign-up open=%s", value)


def forget_on_device(conn: Any, sessions: SessionStore, token: str, profile_id: str) -> None:
    """Sign one account out of this browser. Nothing of the account itself changes."""
    th = hash_token(token)
    with transaction(conn):
        arepo.remove_from_device(conn, th, profile_id)
    sessions.invalidate(th)


def verify_password(
    conn: Any,
    guard: PinGuard,
    sessions: SessionStore,
    me: ProfileRow,
    token: str,
    password: SecretStr,
    client: str,
) -> None:
    """The person is the one holding the device: opens the people they added for ``PEOPLE_VERIFY_S``."""
    key, stored = arepo.own_credentials(conn, me.id)
    if key is None or stored is None:
        raise _off()
    if not _check(guard, key, client, stored, password):
        raise ApiError(401, "PASSWORD_INVALID", "wrong password")
    th = hash_token(token)
    with transaction(conn):
        arepo.set_verified(conn, th, clock.now_iso())
    sessions.invalidate(th)


# ---- the person's own account -------------------------------------------------------------------
def update_own(
    conn: Any,
    guard: PinGuard,
    sessions: SessionStore,
    me: ProfileRow,
    token: str,
    data: OwnAccountUpdate,
    client: str,
) -> ProfileRow:
    """Username and/or password. The owner's first password turns accounts on for the whole server. A new password
    signs the person out of every other device."""
    if not me.is_owner and not arepo.accounts_on(conn):
        raise _off()
    key, stored = arepo.own_credentials(conn, me.id)
    if stored is None:
        if data.username is None:
            raise _invalid("username", "required with the first password")
        if data.new_password is None:
            raise _invalid("new_password", "required with the first username")
    else:
        if data.current_password is None:
            raise _invalid("current_password", "required")
        if not _check(guard, key or "", client, stored, data.current_password):
            raise ApiError(401, "PASSWORD_INVALID", "wrong password")
    password_hash = hash_password(data.new_password) if data.new_password is not None else None
    th = hash_token(token)
    try:
        with transaction(conn):
            if arepo.own_credentials(conn, me.id)[1] != stored:
                raise ApiError(401, "PASSWORD_INVALID", "wrong password")  # changed while scrypt ran
            if data.username is not None:
                arepo.set_username(conn, me.id, data.username, username_key(data.username))
            if password_hash is not None:
                arepo.set_password_hash(conn, me.id, password_hash, temp=False)
                arepo.remove_from_devices(conn, me.id, except_token_hash=th)
                arepo.add_to_device(conn, th, me.id)
                arepo.set_verified(conn, th, clock.now_iso())
            row = repo.get_profile(conn, me.id)
    except sqlite3.IntegrityError:
        raise username_taken() from None
    sessions.invalidate_profile(me.id)
    if row is None:
        raise ApiError(401, "PROFILE_REQUIRED", "choose a profile first")
    log.info("account updated profile=%s client=%s", me.id, client)
    return row


# ---- for the people someone added ---------------------------------------------------------------
def update_person(
    conn: Any, sessions: SessionStore, me: ProfileRow, profile_id: str, data: PersonAccountUpdate
) -> ProfileRow:
    """A new username or password for someone ``me`` added (signs them out everywhere), and, by the owner only,
    whether they may add people themselves."""
    if not arepo.accounts_on(conn):
        raise _off()
    if data.can_add_people is not None and not me.is_owner:
        raise ApiError(403, "OWNER_REQUIRED", "only the owner can do this")
    if profile_id == me.id:
        raise ApiError(404, "NOT_FOUND", "profile not found")  # one's own account needs the current password
    password_hash = hash_password(data.password) if data.password is not None else None
    try:
        with transaction(conn):
            target = arepo.get_person(conn, me, profile_id)
            if target is None:
                raise ApiError(404, "NOT_FOUND", "profile not found")
            if not target.has_password and (data.username is None) != (data.password is None):
                raise _invalid("password" if data.password is None else "username", "both are required")
            if data.username is not None:
                arepo.set_username(conn, profile_id, data.username, username_key(data.username))
            if password_hash is not None:
                arepo.set_password_hash(conn, profile_id, password_hash, temp=True)
                arepo.remove_from_devices(conn, profile_id)
            if data.can_add_people is not None:
                arepo.set_can_add_people(conn, profile_id, data.can_add_people)
            row = repo.get_profile(conn, profile_id)
    except sqlite3.IntegrityError:
        raise username_taken() from None
    sessions.invalidate_profile(profile_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "profile not found")
    return row
