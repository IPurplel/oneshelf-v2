from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProfileRow:
    id: str
    name: str
    avatar: str
    color: str
    is_owner: bool  # the server admin: exactly one, in the admin household
    has_pin: bool
    ui_language: str
    created_at: str
    updated_at: str  # pin_hash is never loaded into ProfileRow (P-8)
    is_manager: bool = False  # runs their own household's profiles; the server admin manages theirs
    household_id: str | None = None


@dataclass(frozen=True)
class HouseholdRow:
    id: str
    name: str
    is_admin: bool
    has_password: bool  # password_hash is never loaded into HouseholdRow (P-8)
    created_at: str


@dataclass(frozen=True)
class InviteRow:
    id: str
    kind: str  # 'join' | 'reset'
    household_id: str | None
    created_at: str
    expires_at: str


@dataclass(frozen=True)
class SessionView:
    token_hash: str
    profile: ProfileRow | None
    pin_verified_at: str | None
    last_seen_at: str  # from the DB; SessionStore overlays newer in-memory activity
    household: HouseholdRow | None = None  # what the device is signed in to
