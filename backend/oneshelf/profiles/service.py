"""Profile services: setup, session selection with the owner PIN, PIN change, profile management, settings.

PINs travel as ``SecretStr`` and are only unwrapped to hash or verify; they are never logged or put in an error.
Log lines carry at most profile id, outcome and client address.
"""

from __future__ import annotations

import logging
import re
import secrets
import sqlite3
from collections.abc import Collection
from copy import deepcopy
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator

from oneshelf.api.schemas import (
    AutoDownloadSettings,
    ContentFilter,
    HiddenSources,
    PersonCreate,
    PinChange,
    ProfileSettings,
    ProfileUpdate,
    ReaderBookSettings,
    ReaderPagesSettings,
    SetupRequest,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.files import limits_repo
from oneshelf.profiles import accounts, accounts_repo, repo, settings_repo
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.pin_guard import Attempt, PinGuard
from oneshelf.profiles.session_repo import SessionStore, count_profiles, hash_token
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry

log = logging.getLogger("oneshelf.profiles")

_LANG_TAG = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{2,8})*$")


def _validation(*errors: tuple[list[str | int], str]) -> ApiError:
    return ApiError(
        422,
        "VALIDATION_FAILED",
        "request validation failed",
        errors=[{"loc": loc, "msg": msg} for loc, msg in errors],
    )


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise _validation((["body", "name"], "name must not be blank"))
    return cleaned


def _new_token() -> str:
    return secrets.token_urlsafe(32)


# ---- setup ----------------------------------------------------------------------------------
def setup_owner(conn: Any, data: SetupRequest) -> tuple[ProfileRow, str]:
    name = _clean_name(data.name)
    pin_hash = pin_mod.hash_pin(data.pin.get_secret_value())  # outside the write lock: scrypt is slow
    token = _new_token()
    with transaction(conn):
        if count_profiles(conn) > 0:
            raise ApiError(409, "SETUP_ALREADY_DONE", "setup was already completed")
        owner = repo.insert_profile(
            conn,
            name=name,
            avatar=data.avatar,
            color=data.color,
            ui_language=data.ui_language or "ar",
            is_owner=True,
            pin_hash=pin_hash,
        )
        repo.create_session(conn, hash_token(token), owner.id, None, clock.now_iso())
        accounts_repo.add_to_device(conn, hash_token(token), owner.id)
    log.info("setup completed profile=%s", owner.id)
    return owner, token


# ---- sessions and the owner PIN -------------------------------------------------------------
def _verify_attempt(guard: PinGuard, profile_id: str, client: str, stored: str, candidate: str) -> None:
    """Admit, verify and settle one PIN attempt; raises PIN_LOCKED / PIN_INVALID. scrypt never runs outside it."""
    attempt = guard.begin(profile_id, client, stored)
    try:
        good = pin_mod.verify_pin(candidate, stored)
    except BaseException:
        attempt.release()
        raise
    if good:
        attempt.ok()
        return
    raise _pin_failed(attempt, guard, profile_id, client, stored)


def verify_owner_pin(conn: Any, guard: PinGuard, owner_id: str, pin: SecretStr, client: str) -> None:
    """The PIN once more, for something the unlocked session alone does not open."""
    _verify_attempt(guard, owner_id, client, repo.get_pin_hash(conn, owner_id) or "", pin.get_secret_value())


def _pin_failed(attempt: Attempt, guard: PinGuard, profile_id: str, client: str, pin_hash: str) -> ApiError:
    left = attempt.failed()
    log.info("pin outcome=invalid profile=%s client=%s", profile_id, client)
    if left <= 0:
        try:
            guard.check(profile_id, client, pin_hash)
        except ApiError as locked:
            return locked
    return ApiError(401, "PIN_INVALID", "wrong PIN", profile_id=profile_id, attempts_left=left)


def select_profile(
    conn: Any,
    guard: PinGuard,
    sessions: SessionStore,
    token: str | None,
    profile_id: str,
    client_label: str | None,
    pin: SecretStr | None,
    client: str,
) -> tuple[ProfileRow, str]:
    target = repo.get_profile(conn, profile_id)
    accounts_on = accounts_repo.accounts_on(conn)
    if accounts_on and not (token and accounts_repo.on_device(conn, hash_token(token), profile_id)):
        target = None  # never signed in on this browser: it does not exist here
    if target is None:
        if count_profiles(conn) == 0:
            raise ApiError(409, "SETUP_REQUIRED", "no profile exists yet")
        raise ApiError(404, "NOT_FOUND", "profile not found")
    if limits_repo.is_suspended(conn, target.id):
        raise ApiError(403, "ACCOUNT_SUSPENDED", "the owner has suspended this account")
    label = client_label.strip()[:40] or None if client_label else None

    existing = hash_token(token) if token and repo.session_exists(conn, hash_token(token)) else None
    token_out = token if existing and token else _new_token()
    th = hash_token(token_out)

    verified_at: str | None = None
    rehash: str | None = None
    if target.has_pin:
        view = sessions.resolve(token, lambda: conn) if existing and token else None
        if (
            view is not None
            and view.profile is not None
            and view.profile.id == target.id
            and sessions.is_unlocked(view)
        ):
            verified_at = view.pin_verified_at
        else:
            if pin is None:
                raise ApiError(401, "PIN_REQUIRED", "the owner PIN is required", profile_id=target.id)
            stored = repo.get_pin_hash(conn, target.id) or ""
            _verify_attempt(guard, target.id, client, stored, pin.get_secret_value())
            if pin_mod.needs_rehash(stored):
                rehash = pin_mod.hash_pin(pin.get_secret_value())
            verified_at = clock.now_iso()
            log.info("pin outcome=ok profile=%s client=%s", target.id, client)
    with transaction(conn):
        if rehash is not None:
            repo.set_pin_hash(conn, target.id, rehash)
        if existing:
            repo.set_session_profile(conn, th, target.id, label, verified_at)
        else:
            repo.create_session(conn, th, target.id, label, verified_at)
        accounts_repo.add_to_device(conn, th, target.id)
    sessions.invalidate(th)
    return target, token_out


def end_session(conn: Any, sessions: SessionStore, token: str | None) -> None:
    if not token:
        return
    th = hash_token(token)
    with transaction(conn):
        repo.delete_session(conn, th)
    sessions.invalidate(th)


def leave_profile(conn: Any, sessions: SessionStore, token: str) -> None:
    """The browser keeps its accounts; the profile and any PIN or password check are dropped."""
    th = hash_token(token)
    with transaction(conn):
        repo.set_session_profile(conn, th, None, None, None)
    sessions.invalidate(th)


def change_owner_pin(
    conn: Any,
    guard: PinGuard,
    sessions: SessionStore,
    owner: ProfileRow,
    token: str,
    data: PinChange,
    client: str,
) -> None:
    stored = repo.get_pin_hash(conn, owner.id) or ""
    _verify_attempt(guard, owner.id, client, stored, data.current_pin.get_secret_value())
    new_hash = pin_mod.hash_pin(data.new_pin.get_secret_value())
    th = hash_token(token)
    with transaction(conn):
        repo.set_pin_hash(conn, owner.id, new_hash)
        repo.lock_owner_sessions(conn, owner.id, except_token_hash=th)
        repo.set_session_profile(conn, th, owner.id, None, clock.now_iso())
    sessions.invalidate_profile(owner.id)
    log.info("pin outcome=changed profile=%s client=%s", owner.id, client)


# ---- profile management ---------------------------------------------------------------------
def _person(conn: Any, me: ProfileRow, profile_id: str) -> ProfileRow:
    """404 for someone another person added, exactly as for someone who does not exist (P-1)."""
    row = accounts_repo.get_person(conn, me, profile_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "profile not found")
    return row


def create_profile(conn: Any, me: ProfileRow, data: PersonCreate) -> ProfileRow:
    """Someone new, added by ``me``. With accounts on they get a username and a first password; the person may
    change both. Only the owner lets someone add people of their own."""
    name = _clean_name(data.name)
    on = accounts_repo.accounts_on(conn)
    if data.can_add_people and not me.is_owner:
        raise ApiError(403, "OWNER_REQUIRED", "only the owner can do this")
    if on:
        missing: list[str] = [f for f in ("username", "password") if getattr(data, f) is None]
        if missing:
            errors: list[tuple[list[str | int], str]] = [(["body", f], "required") for f in missing]
            raise _validation(*errors)
    elif data.username is not None or data.password is not None or data.can_add_people:
        raise ApiError(409, "ACCOUNTS_OFF", "the owner has not turned accounts on")
    password_hash = accounts.hash_password(data.password) if data.password is not None else None
    try:
        with transaction(conn):
            if accounts_repo.count_people(conn, me) >= defaults.MAX_PROFILES:
                raise ApiError(409, "PROFILE_LIMIT", f"at most {defaults.MAX_PROFILES} profiles")
            row = repo.insert_profile(
                conn,
                name=name,
                avatar=data.avatar,
                color=data.color,
                ui_language=data.ui_language or "ar",
                is_owner=False,
                created_by=None if me.is_owner else me.id,
            )
            if data.username is not None and password_hash is not None:
                accounts_repo.set_username(conn, row.id, data.username, accounts.username_key(data.username))
                accounts_repo.set_password_hash(conn, row.id, password_hash, temp=True)
            if data.can_add_people:
                accounts_repo.set_can_add_people(conn, row.id, True)
            return repo.get_profile(conn, row.id) or row
    except sqlite3.IntegrityError as e:
        if accounts.is_username_clash(e):
            raise accounts.username_taken() from None
        raise ApiError(409, "PROFILE_NAME_TAKEN", "a profile with this name already exists") from None


def update_profile(
    conn: Any, sessions: SessionStore, me: ProfileRow, profile_id: str, data: ProfileUpdate
) -> ProfileRow:
    fields = data.model_dump(exclude_none=True)
    if "name" in fields:
        fields["name"] = _clean_name(fields["name"])
    try:
        with transaction(conn):
            if profile_id != me.id:
                _person(conn, me, profile_id)
            row = repo.update_profile(conn, profile_id, **fields)
    except sqlite3.IntegrityError:
        raise ApiError(409, "PROFILE_NAME_TAKEN", "a profile with this name already exists") from None
    sessions.invalidate_profile(profile_id)
    return row


def delete_profile(conn: Any, sessions: SessionStore, me: ProfileRow, profile_id: str) -> None:
    with transaction(conn):
        target = _person(conn, me, profile_id)
        gone = [profile_id, *(p.id for p in accounts_repo.list_people(conn, target))]
        if target.is_owner:
            raise ApiError(409, "CANNOT_DELETE_OWNER", "the owner profile cannot be deleted")
        repo.delete_profile(conn, profile_id)  # and the people they added (created_by cascades)
    for pid in gone:
        sessions.invalidate_profile(pid)


# ---- settings -------------------------------------------------------------------------------
class _Stored(BaseModel):
    """The per-profile settings a profile may change (content_filter is owner-only)."""

    model_config = ConfigDict(extra="forbid")

    content_languages: list[str] = Field(min_length=1, max_length=defaults.PROFILE_CONTENT_LANGUAGES_MAX)
    reader_pages: ReaderPagesSettings
    reader_book: ReaderBookSettings
    auto_download: AutoDownloadSettings
    discover_sources: list[str] | None = Field(default=None, max_length=defaults.SOURCE_LIST_MAX)

    @field_validator("content_languages")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        if not all(_LANG_TAG.match(t) for t in v):
            raise ValueError("language tags look like 'ar', 'en', 'pt-br'")
        return list(dict.fromkeys(v))


_PATCHABLE = ("content_languages", "reader_pages", "reader_book", "auto_download", "discover_sources")


def _stored_defaults(ui_language: str) -> dict[str, Any]:
    return {
        "content_languages": list(defaults.PROFILE_CONTENT_LANGUAGES_BY_UI[ui_language]),
        "reader_pages": deepcopy(defaults.PROFILE_SETTINGS_DEFAULTS["reader_pages"]),
        "reader_book": deepcopy(defaults.PROFILE_SETTINGS_DEFAULTS["reader_book"]),
        "auto_download": deepcopy(defaults.PROFILE_SETTINGS_DEFAULTS["auto_download"]),
        "discover_sources": None,  # null = every visible source with `latest`
    }


def _merged(profile: ProfileRow, stored: dict[str, Any]) -> dict[str, Any]:
    out = _stored_defaults(profile.ui_language)
    for key in _PATCHABLE:
        if key in stored:
            out[key] = stored[key] if not isinstance(out[key], dict) else {**out[key], **stored[key]}
    return out


def effective_settings(conn: Any, profile: ProfileRow) -> ProfileSettings:
    merged = _merged(profile, repo.get_settings(conn, profile.id))
    if merged.get("discover_sources"):
        # a source the owner hid after the profile chose it is left out, so it is neither shown nor re-sent
        hidden = settings_repo.get_hidden_sources(conn, profile.id)
        merged["discover_sources"] = [s for s in merged["discover_sources"] if s not in hidden]
    return ProfileSettings(**merged, content_filter=settings_repo.get_content_filter(conn, profile.id))


def _discover_errors(
    conn: Any, registry: SourceRegistry, profile_id: str, ids: list[str]
) -> list[tuple[list[str | int], str]]:
    """Each id must be unique, a registered source with the `latest` capability, and not hidden from the profile."""
    hidden = settings_repo.get_hidden_sources(conn, profile_id)
    known = set(registry.ids())
    errors: list[tuple[list[str | int], str]] = []
    seen: set[str] = set()
    for i, sid in enumerate(ids):
        loc: list[str | int] = ["body", "discover_sources", i]
        if sid in seen:
            errors.append((loc, "duplicate source"))
        elif sid not in known or sid in hidden:
            errors.append((loc, "unknown source"))
        elif "latest" not in registry.info(sid).capabilities:
            errors.append((loc, "source has no latest feed"))
        seen.add(sid)
    return errors


def patch_settings(
    conn: Any, registry: SourceRegistry, profile: ProfileRow, patch: dict[str, Any]
) -> ProfileSettings:
    errors: list[tuple[list[str | int], str]] = []
    if "content_filter" in patch:
        errors.append((["body", "content_filter"], "set by the owner"))
    for key in patch:
        if key not in _PATCHABLE and key != "content_filter":
            errors.append((["body", key], "unknown setting"))
    candidate = _merged(profile, repo.get_settings(conn, profile.id))
    shape_ok = True
    for key in _PATCHABLE:
        if key not in patch:
            continue
        if isinstance(candidate[key], dict):
            if not isinstance(patch[key], dict):
                errors.append((["body", key], "must be an object"))
                shape_ok = False
                continue
            candidate[key].update(patch[key])
        else:
            candidate[key] = patch[key]
    if shape_ok:
        try:
            checked = _Stored.model_validate(candidate)
        except ValidationError as e:
            errors.extend((["body", *map(_loc, err["loc"])], str(err["msg"])) for err in e.errors())
        else:
            if "discover_sources" in patch and checked.discover_sources:
                errors.extend(_discover_errors(conn, registry, profile.id, checked.discover_sources))
    if errors:
        raise _validation(*errors)
    values = checked.model_dump()
    with transaction(conn):
        repo.put_settings(conn, profile.id, {k: values[k] for k in _PATCHABLE if k in patch})
    return effective_settings(conn, profile)


def _loc(part: Any) -> str | int:
    return part if isinstance(part, int) else str(part)


def get_content_filter(conn: Any, me: ProfileRow, profile_id: str) -> ContentFilter:
    _person(conn, me, profile_id)
    return settings_repo.get_content_filter(conn, profile_id)


def set_content_filter(conn: Any, me: ProfileRow, profile_id: str, value: ContentFilter) -> ContentFilter:
    with transaction(conn):
        _person(conn, me, profile_id)
        repo.put_settings(conn, profile_id, {"content_filter": value.model_dump()})
    return value


# ---- hidden sources (O-8, E45) ----------------------------------------------------------------
def get_hidden_sources(conn: Any, me: ProfileRow, profile_id: str) -> HiddenSources:
    _person(conn, me, profile_id)
    hidden = settings_repo.get_hidden_sources(conn, profile_id)
    if not me.is_owner:
        hidden -= settings_repo.get_hidden_sources(
            conn, me.id
        )  # what they cannot see themselves is not named
    return HiddenSources(source_ids=sorted(hidden))


def set_hidden_sources(
    conn: Any, known_source_ids: Collection[str], me: ProfileRow, profile_id: str, value: HiddenSources
) -> HiddenSources:
    """Set by whoever added the profile; an id that is not a registered source is a 422 (nothing is stored). Order is kept.
    An id already hidden stays accepted: its source may have been taken out of the app since."""
    known = set(known_source_ids) | set(get_hidden_sources(conn, me, profile_id).source_ids)
    if not me.is_owner:
        known -= settings_repo.get_hidden_sources(conn, me.id)
    unknown = [(i, s) for i, s in enumerate(value.source_ids) if s not in known]
    if unknown:
        errors: list[tuple[list[str | int], str]] = [
            (["body", "source_ids", i], "unknown source") for i, _ in unknown
        ]
        raise _validation(*errors)
    with transaction(conn):
        _person(conn, me, profile_id)
        repo.put_settings(conn, profile_id, {"hidden_sources": value.model_dump()})
    return value
