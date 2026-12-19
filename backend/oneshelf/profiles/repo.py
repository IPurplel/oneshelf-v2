"""Profile SQL (stub; P1 implements). The only reader/writer of profiles.pin_hash after setup."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from oneshelf.profiles.models import ProfileRow


def list_profiles(conn: Any) -> list[ProfileRow]:
    raise NotImplementedError("owned by P1")


def get_profile(conn: Any, profile_id: str) -> ProfileRow | None:
    raise NotImplementedError("owned by P1")


def insert_profile(
    conn: Any,
    *,
    name: str,
    avatar: str,
    color: str,
    ui_language: str,
    is_owner: bool,
    pin_hash: str | None = None,
) -> ProfileRow:
    raise NotImplementedError("owned by P1")


def update_profile(conn: Any, profile_id: str, **fields: Any) -> ProfileRow:
    raise NotImplementedError("owned by P1")


def delete_profile(conn: Any, profile_id: str) -> None:
    raise NotImplementedError("owned by P1")


def get_pin_hash(conn: Any, profile_id: str) -> str | None:
    raise NotImplementedError("owned by P1")


def set_pin_hash(conn: Any, profile_id: str, pin_hash: str) -> None:
    raise NotImplementedError("owned by P1")


def create_session(
    conn: Any, token_hash: str, profile_id: str | None, client_label: str | None, pin_verified_at: str | None
) -> None:
    raise NotImplementedError("owned by P1")


def set_session_profile(
    conn: Any, token_hash: str, profile_id: str | None, client_label: str | None, pin_verified_at: str | None
) -> None:
    raise NotImplementedError("owned by P1")


def lock_owner_sessions(conn: Any, owner_id: str, *, except_token_hash: str | None) -> list[str]:
    raise NotImplementedError("owned by P1")


def get_settings(conn: Any, profile_id: str) -> dict[str, Any]:
    raise NotImplementedError("owned by P1")


def put_settings(conn: Any, profile_id: str, values: Mapping[str, Any]) -> None:
    raise NotImplementedError("owned by P1")
