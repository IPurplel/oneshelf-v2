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
    PinChange,
    ProfileCreate,
    ProfileSettings,
    ProfileUpdate,
    ReaderBookSettings,
    ReaderPagesSettings,
    SetupRequest,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.profiles import households_repo, repo, settings_repo
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles.models import HouseholdRow, ProfileRow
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
def setup_owner(conn: Any, data: SetupRequest) -> tuple[HouseholdRow, ProfileRow, str]:
    name = _clean_name(data.name)
    pin_hash = pin_mod.hash_pin(data.pin.get_secret_value())  # outside the write lock: scrypt is slow
    token = _new_token()
    with transaction(conn):
        if count_profiles(conn) > 0:
            raise ApiError(409, "SETUP_ALREADY_DONE", "setup was already completed")
        household = households_repo.insert(
            conn,
            name=defaults.HOUSEHOLD_FIRST_NAME[data.ui_language or "ar"],
            is_admin=True,
            password_hash=None,
        )
        owner = repo.insert_profile(
            conn,
            name=name,
            avatar=data.avatar,
            color=data.color,
            ui_language=data.ui_language or "ar",
            household_id=household.id,
            is_owner=True,
            is_manager=True,
            pin_hash=pin_hash,
        )
        repo.create_session(conn, hash_token(token), household.id, owner.id, None, clock.now_iso())
    log.info("setup completed profile=%s", owner.id)
    return household, owner, token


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
    household: HouseholdRow,
    token: str | None,
    profile_id: str,
    client_label: str | None,
    pin: SecretStr | None,
    client: str,
) -> tuple[ProfileRow, str]:
    target = repo.get_in_household(conn, household.id, profile_id)
    if target is None:
        raise ApiError(404, "NOT_FOUND", "profile not found")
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
                raise ApiError(401, "PIN_REQUIRED", "the PIN is required", profile_id=target.id)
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
            repo.create_session(conn, th, household.id, target.id, label, verified_at)
    sessions.invalidate(th)
    return target, token_out


def end_session(conn: Any, sessions: SessionStore, token: str | None) -> None:
    if not token:
        return
    th = hash_token(token)
    with transaction(conn):
        repo.delete_session(conn, th)
    sessions.invalidate(th)


def leave_profile(conn: Any, sessions: SessionStore, token_hash: str) -> None:
    """The device stays signed in to its household; the profile and its PIN unlock are dropped."""
    with transaction(conn):
        repo.set_session_profile(conn, token_hash, None, None, None)
    sessions.invalidate(token_hash)


def change_manager_pin(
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
def _in_household(conn: Any, me: ProfileRow, profile_id: str) -> ProfileRow:
    """404 for a profile of another household, exactly as for one that does not exist (P-1)."""
    row = repo.get_in_household(conn, me.household_id, profile_id) if me.household_id else None
    if row is None:
        raise ApiError(404, "NOT_FOUND", "profile not found")
    return row


def create_profile(conn: Any, me: ProfileRow, data: ProfileCreate) -> ProfileRow:
    assert me.household_id is not None  # noqa: S101  (a session's profile always has one)
    name = _clean_name(data.name)
    try:
        with transaction(conn):
            if repo.count_household(conn, me.household_id) >= defaults.MAX_PROFILES:
                raise ApiError(409, "PROFILE_LIMIT", f"at most {defaults.MAX_PROFILES} profiles")
            return repo.insert_profile(
                conn,
                name=name,
                avatar=data.avatar,
                color=data.color,
                ui_language=data.ui_language or "ar",
                household_id=me.household_id,
            )
    except sqlite3.IntegrityError:
        raise ApiError(409, "PROFILE_NAME_TAKEN", "a profile with this name already exists") from None


def update_profile(
    conn: Any, sessions: SessionStore, me: ProfileRow, profile_id: str, data: ProfileUpdate
) -> ProfileRow:
    fields = data.model_dump(exclude_none=True)
    if "name" in fields:
        fields["name"] = _clean_name(fields["name"])
    try:
        with transaction(conn):
            _in_household(conn, me, profile_id)
            row = repo.update_profile(conn, profile_id, **fields)
    except sqlite3.IntegrityError:
        raise ApiError(409, "PROFILE_NAME_TAKEN", "a profile with this name already exists") from None
    sessions.invalidate_profile(profile_id)
    return row


def delete_profile(conn: Any, sessions: SessionStore, me: ProfileRow, profile_id: str) -> None:
    with transaction(conn):
        if _in_household(conn, me, profile_id).is_manager:
            raise ApiError(409, "CANNOT_DELETE_OWNER", "the manager profile cannot be deleted")
        repo.delete_profile(conn, profile_id)
    sessions.invalidate_profile(profile_id)


# ---- settings -------------------------------------------------------------------------------
class _Stored(BaseModel):
    """The per-profile settings a profile may change (content_filter is owner-only)."""

    model_config = ConfigDict(extra="forbid")

    content_languages: list[str] = Field(min_length=1, max_length=10)
    reader_pages: ReaderPagesSettings
    reader_book: ReaderBookSettings
    auto_download: AutoDownloadSettings
    discover_sources: list[str] | None = Field(default=None, max_length=20)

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
    _in_household(conn, me, profile_id)
    return settings_repo.get_content_filter(conn, profile_id)


def set_content_filter(conn: Any, me: ProfileRow, profile_id: str, value: ContentFilter) -> ContentFilter:
    with transaction(conn):
        _in_household(conn, me, profile_id)
        repo.put_settings(conn, profile_id, {"content_filter": value.model_dump()})
    return value


# ---- hidden sources (O-8, E45) ----------------------------------------------------------------
def get_hidden_sources(conn: Any, me: ProfileRow, profile_id: str) -> HiddenSources:
    _in_household(conn, me, profile_id)
    return HiddenSources(source_ids=sorted(settings_repo.get_manager_hidden_sources(conn, profile_id)))


def set_hidden_sources(
    conn: Any, known_source_ids: Collection[str], me: ProfileRow, profile_id: str, value: HiddenSources
) -> HiddenSources:
    """Set by the manager; an id that is not a registered source is a 422 (nothing is stored). Order is kept."""
    known = set(known_source_ids) - settings_repo.private_sources(conn, me.id)
    unknown = [(i, s) for i, s in enumerate(value.source_ids) if s not in known]
    if unknown:
        errors: list[tuple[list[str | int], str]] = [
            (["body", "source_ids", i], "unknown source") for i, _ in unknown
        ]
        raise _validation(*errors)
    with transaction(conn):
        _in_household(conn, me, profile_id)
        repo.put_settings(conn, profile_id, {"hidden_sources": value.model_dump()})
    return value
