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
    updated_at: str  # pin_hash is never loaded into ProfileRow (P-8)


@dataclass(frozen=True)
class SessionView:
    token_hash: str
    profile: ProfileRow | None
    pin_verified_at: str | None
    last_seen_at: str  # from the DB; SessionStore overlays newer in-memory activity
