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

Refusal = Literal["DOWNLOADS_BLOCKED", "STORAGE_LIMIT"]


@dataclass(frozen=True)
class Allowance:
    bytes_left: int | None  # None = no limit
    refusal: Refusal | None  # why nothing more may be downloaded


def window_start() -> str:
    """The monitor also says how much was downloaded lately. That is for the owner to see, not a limit."""
    return clock.to_iso(clock.now() - timedelta(hours=24))


def allowance(conn: Any, profile_id: str) -> Allowance:
    account = limits_repo.account_of(conn, profile_id)
    if account is None:
        return Allowance(0, "DOWNLOADS_BLOCKED")
    account_id, is_owner = account
    if is_owner:
        return Allowance(None, None)
    own, base = limits_repo.get(conn, account_id), limits_repo.get_defaults(conn)
    if own.downloads_blocked or own.suspended:
        return Allowance(0, "DOWNLOADS_BLOCKED")
    storage = base.storage_gib if own.storage_gib is None else own.storage_gib
    left = min(
        storage * defaults.GiB - limits_repo.used(conn, account_id)[1],
        base.others_total_gib * defaults.GiB - limits_repo.others_bytes(conn),
    )
    if left <= 0:
        return Allowance(0, "STORAGE_LIMIT")
    return Allowance(left, None)


def refusal(conn: Any, profile_id: str) -> Refusal | None:
    return allowance(conn, profile_id).refusal


def refused(code: Refusal) -> ApiError:
    return ApiError(409, code, "this account cannot download more now")


def room(conn: Any, profile_id: str, need_bytes: int = 1) -> Refusal | None:
    """Why a file of this size may not be saved now."""
    a = allowance(conn, profile_id)
    if a.refusal is not None:
        return a.refusal
    if a.bytes_left is not None and need_bytes > a.bytes_left:
        return "STORAGE_LIMIT"
    return None
