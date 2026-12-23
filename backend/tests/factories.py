"""Row factories for tests (CONTRACT FILE). Direct SQL is fine here; app code keeps SQL in *repo*/catalog_* modules.

PINs are random per call (``random_pin``) and returned to the test; no fixed PIN exists anywhere (ARCHITECTURE 4.4).
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Sequence
from typing import Any

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.core.text import normalize_key
from oneshelf.library import catalog_read
from oneshelf.library.catalog_read import TrackRow, UnitRow, WorkRow
from oneshelf.profiles import households_repo
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles.models import HouseholdRow, ProfileRow
from oneshelf.profiles.session_repo import hash_token
from oneshelf.sources import fake as fake_source
from oneshelf.sources.fake import FakeAdapter

_NAMES = iter(range(1, 10**6))


def random_pin(digits: int | None = None) -> str:
    n = digits or 4 + secrets.randbelow(5)
    return "".join(str(secrets.randbelow(10)) for _ in range(n))


def random_password() -> str:
    return secrets.token_urlsafe(12)


def admin_household(conn: Any) -> str:
    """The first household's id, created without a password on first use (as a fresh or migrated server has it)."""
    row = households_repo.get_admin(conn)
    return (row or households_repo.insert(conn, name="Home", is_admin=True, password_hash=None)).id


def make_household(conn: Any, *, name: str | None = None, password: str | None = None) -> HouseholdRow:
    """Another family's household; it always has a password (random unless given)."""
    return households_repo.insert(
        conn,
        name=name or f"Household {next(_NAMES)}",
        is_admin=False,
        password_hash=pin_mod.hash_pin(password or random_password()),
    )


def make_profile(
    conn: Any,
    *,
    household_id: str | None = None,
    is_manager: bool = False,
    name: str | None = None,
    is_owner: bool = False,
    pin: str | None = None,
    ui_language: str = "en",
    color: str = "forest",
    avatar: str = "A",
) -> ProfileRow:
    """The owner manages the first household. Manager rows always get a PIN hash (a random one unless ``pin`` is
    given); members have none. Without ``household_id`` the profile joins the first household."""
    is_manager = is_manager or is_owner
    household_id = household_id or admin_household(conn)
    pid = new_id()
    name = name or f"Profile {next(_NAMES)}"
    pin_hash = pin_mod.hash_pin(pin or random_pin()) if is_manager else None
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO profiles(id,name,avatar,color,is_owner,is_manager,household_id,ui_language,pin_hash,created_at,"
        "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            pid,
            name,
            avatar,
            color,
            int(is_owner),
            int(is_manager),
            household_id,
            ui_language,
            pin_hash,
            now,
            now,
        ),
    )
    return ProfileRow(
        pid,
        name,
        avatar,
        color,
        is_owner,
        pin_hash is not None,
        ui_language,
        now,
        now,
        is_manager,
        household_id,
    )


def make_owner(conn: Any, *, name: str | None = None, ui_language: str = "en") -> tuple[ProfileRow, str]:
    """(owner row, its plaintext PIN): the PIN exists only in the test."""
    pin = random_pin()
    return make_profile(conn, name=name or "Owner", is_owner=True, pin=pin, ui_language=ui_language), pin


def make_session(
    conn: Any,
    profile_id: str | None,
    *,
    pin_verified_at: str | None = None,
    token: str | None = None,
    household_id: str | None = None,
) -> str:
    """Insert a session row (in the profile's household unless given) and return the raw cookie token."""
    if household_id is None and profile_id is not None:
        row = conn.execute("SELECT household_id FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        household_id = row[0] if row else None
    token = token or secrets.token_urlsafe(32)
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO sessions(token_hash,household_id,profile_id,pin_verified_at,created_at,last_seen_at)"
        " VALUES (?,?,?,?,?,?)",
        (hash_token(token), household_id or admin_household(conn), profile_id, pin_verified_at, now, now),
    )
    return token


def ensure_source(conn: Any, source_id: str = "fake") -> None:
    conn.execute(
        "INSERT OR IGNORE INTO sources(id, enabled, settings_json, updated_at) VALUES (?,1,'{}',?)",
        (source_id, clock.now_iso()),
    )


def make_work(
    conn: Any,
    *,
    title: str | None = None,
    content_type: str = "manga",
    content_rating: str | None = None,
    creator: str | None = None,
    original_title: str | None = None,
) -> WorkRow:
    wid = new_id()
    title = title or f"Work {next(_NAMES)}"
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO works(id,title,original_title,content_type,creator,content_rating,search_key,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (
            wid,
            title,
            original_title,
            content_type,
            creator,
            content_rating,
            normalize_key(f"{title} {original_title or ''}"),
            now,
            now,
        ),
    )
    row = catalog_read.get_work(conn, wid)
    assert row is not None
    return row


def make_track(
    conn: Any,
    work_id: str,
    *,
    source_id: str = "fake",
    source_key: str | None = None,
    language: str = "en",
    title: str | None = None,
    cover_url: str | None = None,
    source_url: str | None = None,
    reading_direction: str = "auto",
) -> TrackRow:
    ensure_source(conn, source_id)
    tid = new_id()
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO tracks(id,work_id,source_id,source_key,language,title,source_url,cover_url,reading_direction,"
        "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            tid,
            work_id,
            source_id,
            source_key or f"key-{tid[:8]}",
            language,
            title or "Track",
            source_url,
            cover_url,
            reading_direction,
            now,
            now,
        ),
    )
    row = catalog_read.get_track(conn, tid)
    assert row is not None
    return row


def make_units(
    conn: Any,
    track_id: str,
    n: int = 3,
    *,
    availability: str = "available",
    unit_type: str = "chapter",
    page_count: int | None = 6,
    groups: tuple[str, ...] = (),
    keys: Sequence[str] | None = None,
    numbers: Sequence[str | None] | None = None,
    groups_per_unit: Sequence[tuple[str, ...]] | None = None,
    availabilities: Sequence[str] | None = None,
    external_urls: Sequence[str | None] | None = None,
    page_counts: Sequence[int | None] | None = None,
) -> list[UnitRow]:
    """``n`` units (or ``len(keys)`` when ``keys`` is given). Per-unit sequences override the scalar defaults."""
    if keys is not None:
        n = len(keys)
    now = clock.now_iso()
    out: list[UnitRow] = []
    for i in range(n):
        uid = new_id()
        conn.execute(
            "INSERT INTO units(id,track_id,source_key,title,number,unit_type,source_order,availability,external_url,"
            "groups_json,page_count,first_seen_at,last_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                uid,
                track_id,
                keys[i] if keys is not None else f"u-{uid[:8]}",
                f"Chapter {i + 1}",
                (numbers[i] if numbers is not None else str(i + 1)),
                unit_type,
                float(i),
                availabilities[i] if availabilities is not None else availability,
                external_urls[i] if external_urls is not None else None,
                json.dumps(list(groups_per_unit[i] if groups_per_unit is not None else groups)),
                page_counts[i] if page_counts is not None else page_count,
                now,
                now,
            ),
        )
        row = catalog_read.get_unit(conn, uid)
        assert row is not None
        out.append(row)
    return out


def seed_fake(
    conn: Any, source_key: str = "fake-manga", language: str = "en"
) -> tuple[WorkRow, TrackRow, list[UnitRow]]:
    """Catalogue rows for one FakeAdapter work, mirroring the adapter (source_keys, groups, availability,
    external URLs, page counts, rating, content type), so reader tests can address the adapter's own units."""
    meta = FakeAdapter().get_work(source_key)
    work = make_work(
        conn,
        title=meta.title,
        content_type=meta.content_type,
        content_rating=meta.content_rating,
        creator=meta.creator,
    )
    track = make_track(
        conn,
        work.id,
        source_id="fake",
        source_key=source_key,
        language=language,
        title=meta.title,
        cover_url=meta.cover_url,
        source_url=meta.source_url,
    )
    metas = fake_source._units_for(source_key)
    units = make_units(
        conn,
        track.id,
        unit_type=metas[0].unit_type,
        keys=[m.source_key for m in metas],
        numbers=[m.number for m in metas],
        groups_per_unit=[tuple(m.groups) for m in metas],
        availabilities=[m.availability for m in metas],
        external_urls=[m.external_url for m in metas],
        page_counts=[fake_source._page_count(m.source_key) for m in metas],
    )
    return work, track, units
