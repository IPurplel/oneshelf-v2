"""Households (ARCHITECTURE 4.6): sign-in, one-time invite and reset links, and what the server admin may do.

A household is the wall between families. Its profiles, and everything they own, are visible only to a device signed
in to it. The server admin invites and removes households and can send a reset link, and is told no more than a
household's name: no endpoint gives them another household's profiles, library, progress or downloads.
Passwords and codes travel as ``SecretStr``/body fields and are never logged, stored in clear or put in an error.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
import unicodedata
from datetime import timedelta
from typing import Any

from pydantic import SecretStr

from oneshelf.api.schemas import HouseholdUpdate, InviteAccept, PasswordReset
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.profiles import households_repo as hrepo
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles import repo
from oneshelf.profiles.models import HouseholdRow, InviteRow, ProfileRow
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore, hash_token
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.households")


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned or not hrepo.normalize_key(cleaned):
        raise ApiError(
            422,
            "VALIDATION_FAILED",
            "request validation failed",
            errors=[{"loc": ["body", "household_name"], "msg": "name must not be blank"}],
        )
    return cleaned


def _password(value: SecretStr) -> str:
    """One password whatever keyboard typed it: NFKC, and Arabic-Indic digits as ASCII digits."""
    text = unicodedata.normalize("NFKC", value.get_secret_value())
    return text.translate(pin_mod.DIGIT_MAP)


def hash_password(value: SecretStr) -> str:
    return pin_mod.hash_pin(_password(value))  # the same salted scrypt as the PIN


def _name_taken() -> ApiError:
    return ApiError(409, "HOUSEHOLD_NAME_TAKEN", "choose another household name")


def _label(client_label: str | None) -> str | None:
    return client_label.strip()[:40] or None if client_label else None


# ---- sign-in ----------------------------------------------------------------------------------------
def sign_in(
    conn: Any,
    guard: PinGuard,
    sessions: SessionStore,
    old_token: str | None,
    name: str,
    password: SecretStr,
    client_label: str | None,
    client: str,
) -> tuple[HouseholdRow, str]:
    """A wrong name and a wrong password give the same answer after the same work, so neither the text nor the time
    tells which households exist."""
    key = hrepo.normalize_key(name)
    found = hrepo.credentials(conn, name)
    stored = found[1] if found is not None else ""
    try:
        attempt = guard.begin(key, client, stored)
    except ApiError as e:
        raise _locked(e) from None
    try:
        good = pin_mod.verify_pin(_password(password), stored or _decoy())
    except BaseException:
        attempt.release()
        raise
    if found is None or not good:
        attempt.failed()
        log.info("sign-in outcome=failed client=%s", client)
        try:
            guard.check(key, client, stored)
        except ApiError as e:
            raise _locked(e) from None
        raise ApiError(401, "SIGN_IN_FAILED", "wrong name or password")
    attempt.ok()
    household_id = found[0]
    rehash = pin_mod.hash_pin(_password(password)) if pin_mod.needs_rehash(stored) else None
    token = secrets.token_urlsafe(32)  # always a new token: one planted before sign-in is worth nothing
    with transaction(conn):
        household = hrepo.get(conn, household_id)
        current = hrepo.credentials(conn, name)
        if household is None or current is None or current[1] != stored:
            raise ApiError(401, "SIGN_IN_FAILED", "wrong name or password")  # changed while scrypt ran
        if rehash is not None:
            hrepo.set_password_rehash(conn, household_id, stored, rehash)
        if old_token:
            repo.delete_session(conn, hash_token(old_token))
        repo.create_session(conn, hash_token(token), household_id, None, _label(client_label), None)
    if old_token:
        sessions.invalidate(hash_token(old_token))
    log.info("sign-in outcome=ok household=%s client=%s", household_id, client)
    return household, token


def _locked(e: ApiError) -> ApiError:
    return ApiError(
        429, "SIGN_IN_LOCKED", "too many wrong tries; try again later", retry_after=e.extra.get("retry_after")
    )


_decoys: dict[int, str] = {}


def _decoy() -> str:
    """A hash of nothing anyone can type, at the current cost."""
    cost = defaults.PIN_SCRYPT_LOG2_N
    if cost not in _decoys:
        _decoys[cost] = pin_mod.hash_pin(secrets.token_urlsafe(32))
    return _decoys[cost]


# ---- the manager's own household --------------------------------------------------------------------
def update_household(
    conn: Any, sessions: SessionStore, me: ProfileRow, token: str, data: HouseholdUpdate
) -> HouseholdRow:
    """Rename and/or set the password. A new password signs every other device of the household out."""
    assert me.household_id is not None  # noqa: S101  (a session's profile always has one)
    hid = me.household_id
    password_hash = hash_password(data.password) if data.password is not None else None
    try:
        with transaction(conn):
            if data.name is not None:
                hrepo.set_name(conn, hid, _clean_name(data.name))
            if password_hash is not None:
                hrepo.set_password_hash(conn, hid, password_hash)
                hrepo.delete_resets(conn, hid)
                hrepo.delete_sessions(conn, hid, except_token_hash=hash_token(token))
            row = hrepo.get(conn, hid)
    except sqlite3.IntegrityError:
        raise _name_taken() from None
    sessions.invalidate_household(hid)
    if row is None:  # removed meanwhile
        raise ApiError(401, "SIGN_IN_REQUIRED", "sign in to a household first")
    return row


# ---- the server admin -------------------------------------------------------------------------------
def list_households(conn: Any) -> tuple[list[HouseholdRow], list[InviteRow]]:
    return hrepo.list_all(conn), hrepo.list_invites(conn, clock.now_iso())


def _new_code() -> tuple[str, str]:
    code = secrets.token_urlsafe(24)
    return code, hash_token(code)


def _expiry(seconds: int) -> str:
    return clock.to_iso(clock.now() + timedelta(seconds=seconds))


def invite(conn: Any) -> tuple[InviteRow, str]:
    """A one-time link with which another family makes its own household. The admin's household needs a password
    first: until then every device on the network opens it without asking."""
    code, code_hash = _new_code()
    with transaction(conn):
        now = clock.now_iso()
        hrepo.delete_expired_invites(conn, now)
        admin = hrepo.get_admin(conn)
        if admin is None or not admin.has_password:
            raise ApiError(409, "HOUSEHOLD_PASSWORD_REQUIRED", "set a password for your own household first")
        open_joins = sum(1 for i in hrepo.list_invites(conn, now) if i.kind == "join")
        if len(hrepo.list_all(conn)) + open_joins >= defaults.MAX_HOUSEHOLDS:
            raise ApiError(409, "HOUSEHOLD_LIMIT", f"at most {defaults.MAX_HOUSEHOLDS} households")
        row = hrepo.insert_invite(
            conn,
            code_hash=code_hash,
            kind="join",
            household_id=None,
            expires_at=_expiry(defaults.INVITE_TTL_S),
        )
    return row, code


def reset_link(conn: Any, household_id: str) -> tuple[InviteRow, str]:
    """A one-time link that lets a household choose a new password and manager PIN. The newest link replaces older
    ones. The admin's own household is not reachable this way (its manager is already in settings)."""
    code, code_hash = _new_code()
    with transaction(conn):
        household = hrepo.get(conn, household_id)
        if household is None or household.is_admin:
            raise ApiError(404, "NOT_FOUND", "household not found")
        hrepo.delete_resets(conn, household_id)
        row = hrepo.insert_invite(
            conn,
            code_hash=code_hash,
            kind="reset",
            household_id=household_id,
            expires_at=_expiry(defaults.RESET_TTL_S),
        )
    return row, code


def revoke_invite(conn: Any, invite_id: str) -> None:
    with transaction(conn):
        if not hrepo.delete_invite(conn, invite_id):
            raise ApiError(404, "NOT_FOUND", "invite not found")


def delete_household(conn: Any, sessions: SessionStore, engine: Any, household_id: str) -> None:
    """Removes a household with its profiles and everything they own. Files on disk are shared and stay."""
    household = hrepo.get(conn, household_id)
    if household is None:
        raise ApiError(404, "NOT_FOUND", "household not found")
    if household.is_admin:
        raise ApiError(409, "CANNOT_DELETE_OWNER", "the server admin's household cannot be deleted")
    if engine is not None:
        for job_id in hrepo.active_job_ids(conn, household_id):
            engine.cancel(conn, job_id)
    with transaction(conn):
        hrepo.delete(conn, household_id)
    sessions.invalidate_household(household_id)
    log.info("household removed id=%s", household_id)


# ---- opening a link ---------------------------------------------------------------------------------
def _open_invite(conn: Any, code: str, kind: str | None = None) -> InviteRow:
    row = hrepo.find_invite(conn, hash_token(code), clock.now_iso())
    if row is None or (kind is not None and row.kind != kind):
        raise ApiError(404, "INVITE_INVALID", "this link was used, was cancelled or has expired")
    return row


def check_invite(conn: Any, code: str) -> tuple[str, str | None]:
    """(kind, the household's name for a reset link)."""
    row = _open_invite(conn, code)
    household = hrepo.get(conn, row.household_id) if row.household_id else None
    return row.kind, household.name if household else None


def accept_invite(
    conn: Any, sessions: SessionStore, old_token: str | None, data: InviteAccept
) -> tuple[HouseholdRow, ProfileRow, str]:
    """Creates the household and its manager, and signs this device in as the manager."""
    _open_invite(conn, data.code, "join")  # before scrypt: a bad code costs nothing
    name = _clean_name(data.household_name)
    profile_name = data.name.strip()
    if not profile_name:
        raise ApiError(
            422,
            "VALIDATION_FAILED",
            "request validation failed",
            errors=[{"loc": ["body", "name"], "msg": "name must not be blank"}],
        )
    password_hash = hash_password(data.password)
    pin_hash = pin_mod.hash_pin(data.pin.get_secret_value())
    token = secrets.token_urlsafe(32)
    try:
        with transaction(conn):
            invite_row = _open_invite(conn, data.code, "join")  # again under the write lock: used once only
            household = hrepo.insert(conn, name=name, is_admin=False, password_hash=password_hash)
            manager = repo.insert_profile(
                conn,
                name=profile_name,
                avatar=data.avatar,
                color=data.color,
                ui_language=data.ui_language or "ar",
                household_id=household.id,
                is_manager=True,
                pin_hash=pin_hash,
            )
            hrepo.delete_invite(conn, invite_row.id)
            if old_token:
                repo.delete_session(conn, hash_token(old_token))
            repo.create_session(conn, hash_token(token), household.id, manager.id, None, clock.now_iso())
    except sqlite3.IntegrityError:
        raise _name_taken() from None
    if old_token:
        sessions.invalidate(hash_token(old_token))
    log.info("household joined id=%s", household.id)
    return household, manager, token


def reset_password(
    conn: Any, sessions: SessionStore, old_token: str | None, data: PasswordReset
) -> tuple[HouseholdRow, str]:
    """New password and manager PIN; every device of the household is signed out, so its family notices."""
    _open_invite(conn, data.code, "reset")
    password_hash = hash_password(data.password)
    pin_hash = pin_mod.hash_pin(data.pin.get_secret_value())
    token = secrets.token_urlsafe(32)
    with transaction(conn):
        row = _open_invite(conn, data.code, "reset")
        assert row.household_id is not None  # noqa: S101  (CHECK in the schema)
        household = hrepo.get(conn, row.household_id)
        manager = repo.get_manager(conn, row.household_id)
        if household is None or manager is None:
            raise ApiError(404, "INVITE_INVALID", "this link was used, was cancelled or has expired")
        hrepo.set_password_hash(conn, household.id, password_hash)
        repo.set_pin_hash(conn, manager.id, pin_hash)
        hrepo.delete_sessions(conn, household.id)
        hrepo.delete_resets(conn, household.id)
        if old_token:
            repo.delete_session(conn, hash_token(old_token))
        repo.create_session(conn, hash_token(token), household.id, None, None, None)
    sessions.invalidate_household(household.id)
    if old_token:
        sessions.invalidate(hash_token(old_token))
    log.info("household password reset id=%s", household.id)
    return household, token
