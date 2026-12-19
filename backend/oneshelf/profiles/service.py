"""Profile services (stub; P1 implements)."""

from __future__ import annotations

from typing import Any

from pydantic import SecretStr

from oneshelf.api.schemas import ContentFilter, PinChange, ProfileSettings, SetupRequest
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore


def setup_owner(conn: Any, data: SetupRequest) -> tuple[ProfileRow, str]:
    raise NotImplementedError("owned by P1")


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
    raise NotImplementedError("owned by P1")


def change_owner_pin(
    conn: Any,
    guard: PinGuard,
    sessions: SessionStore,
    owner: ProfileRow,
    token: str,
    data: PinChange,
    client: str,
) -> None:
    raise NotImplementedError("owned by P1")


def effective_settings(conn: Any, profile: ProfileRow) -> ProfileSettings:
    raise NotImplementedError("owned by P1")


def patch_settings(conn: Any, profile: ProfileRow, patch: dict[str, Any]) -> ProfileSettings:
    raise NotImplementedError("owned by P1")


def set_content_filter(conn: Any, profile_id: str, value: ContentFilter) -> ContentFilter:
    raise NotImplementedError("owned by P1")
