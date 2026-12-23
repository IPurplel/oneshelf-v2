"""How much an account may still download (ARCHITECTURE 4.7). The owner has no limit.

Checked where a job is made (E47, retry, auto-download, followed releases) and again by the engine before a file is
saved, so neither a full queue nor a limit lowered meanwhile lets one through.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.files import limits_repo
from oneshelf.settings import defaults

Refusal = Literal["DOWNLOADS_BLOCKED", "STORAGE_LIMIT", "DAILY_LIMIT"]


@dataclass(frozen=True)
class Allowance:
    units: int | None  # more jobs that may be made now; None = no limit
    bytes_left: int | None
    refusal: Refusal | None  # why there are none


def window_start() -> str:
    return clock.to_iso(clock.now() - timedelta(hours=24))


def allowance(conn: Any, profile_id: str) -> Allowance:
    account = limits_repo.account_of(conn, profile_id)
    if account is None:
        return Allowance(0, 0, "DOWNLOADS_BLOCKED")
    account_id, is_owner = account
    if is_owner:
        return Allowance(None, None, None)
    own, base = limits_repo.get(conn, account_id), limits_repo.get_defaults(conn)
    if own.downloads_blocked or own.suspended:
        return Allowance(0, 0, "DOWNLOADS_BLOCKED")
    storage = base.storage_gib if own.storage_gib is None else own.storage_gib
    left = min(
        storage * defaults.GiB - limits_repo.used(conn, account_id)[1],
        base.others_total_gib * defaults.GiB - limits_repo.others_bytes(conn),
    )
    if left <= 0:
        return Allowance(0, 0, "STORAGE_LIMIT")
    per_day = base.downloads_per_day if own.downloads_per_day is None else own.downloads_per_day
    taken = limits_repo.saved_since(conn, account_id, window_start()) + limits_repo.active_jobs(
        conn, account_id
    )
    units = max(0, per_day - taken)
    return Allowance(units, left, None if units else "DAILY_LIMIT")


def refusal(conn: Any, profile_id: str) -> Refusal | None:
    return allowance(conn, profile_id).refusal


def refused(code: Refusal) -> ApiError:
    return ApiError(409, code, "this account cannot download more now")


def room(conn: Any, profile_id: str, need_bytes: int = 1) -> Refusal | None:
    """For a job that already exists, so it does not count itself against the daily limit."""
    a = allowance(conn, profile_id)
    if a.refusal is not None and a.refusal != "DAILY_LIMIT":
        return a.refusal
    if a.bytes_left is not None and need_bytes > a.bytes_left:
        return "STORAGE_LIMIT"
    return None
