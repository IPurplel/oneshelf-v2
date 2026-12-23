from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProfileRow:
    id: str
    name: str
    avatar: str
    color: str
    is_owner: bool
    has_pin: bool
    ui_language: str
    created_at: str
    updated_at: str  # pin_hash and password_hash are never loaded into ProfileRow (P-8)
    username: str | None = None
    has_password: bool = False
    password_temp: bool = False  # chosen by whoever added or reset this account, not by its person
    can_add_people: bool = False  # may add accounts for their own family; set by the server owner only
    created_by: str | None = None  # None = added by the server owner, or self_created
    self_created: bool = False  # made their own account from the sign-in screen


@dataclass(frozen=True)
class SessionView:
    token_hash: str
    profile: ProfileRow | None
    pin_verified_at: str | None
    last_seen_at: str  # from the DB; SessionStore overlays newer in-memory activity
