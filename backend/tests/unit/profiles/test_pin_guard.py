from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from oneshelf.core.errors import ApiError
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.settings import defaults


class FakeNow:
    def __init__(self) -> None:
        self.t = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


@pytest.fixture
def now() -> FakeNow:
    return FakeNow()


@pytest.fixture
def guard(now: FakeNow) -> PinGuard:
    return PinGuard(now=now)


def locked(guard: PinGuard, profile: str, client: str, h: str = "h1") -> ApiError | None:
    try:
        guard.check(profile, client, h)
    except ApiError as e:
        return e
    return None


def test_attempts_left_counts_down_then_locks(guard: PinGuard) -> None:
    assert [guard.failure("p", "c1") for _ in range(4)] == [4, 3, 2, 1]
    assert guard.failure("p", "c1") == 0
    err = locked(guard, "p", "c1")
    assert err is not None and err.status == 429 and err.code == "PIN_LOCKED"
    assert err.extra["retry_after"] == defaults.PIN_LOCKOUT_S
    assert err.extra["profile_id"] == "p"


def test_lock_expires_and_success_resets(guard: PinGuard, now: FakeNow) -> None:
    for _ in range(5):
        guard.failure("p", "c1")
    now.advance(defaults.PIN_LOCKOUT_S - 1)
    assert locked(guard, "p", "c1") is not None
    now.advance(2)
    assert locked(guard, "p", "c1") is None
    guard.success("p", "c1")
    assert guard.failure("p", "c1") == 4  # counters and escalation cleared


def test_second_lockout_doubles_and_is_capped(guard: PinGuard, now: FakeNow) -> None:
    waits = []
    for _ in range(8):
        for _ in range(5):
            guard.failure("p", "c1")
        err = locked(guard, "p", "c1")
        assert err is not None
        waits.append(err.extra["retry_after"])
        now.advance(err.extra["retry_after"] + 1)
    assert waits[:3] == [300, 600, 1200]
    assert max(waits) == defaults.PIN_LOCKOUT_MAX_S
    assert waits[-1] == defaults.PIN_LOCKOUT_MAX_S


def test_clients_are_independent_until_profile_limit(guard: PinGuard) -> None:
    for _ in range(5):
        guard.failure("p", "A")
    assert locked(guard, "p", "A") is not None
    assert locked(guard, "p", "B") is None
    for _ in range(5):
        guard.failure("p", "B")  # 10 against the profile
    assert locked(guard, "p", "C") is not None  # a third address is locked out too


def test_failures_outside_window_do_not_count(guard: PinGuard, now: FakeNow) -> None:
    for _ in range(4):
        guard.failure("p", "c1")
    now.advance(defaults.PIN_FAILURE_WINDOW_S + 1)
    assert guard.failure("p", "c1") == 4


def test_changed_hash_clears_profile_lock(guard: PinGuard) -> None:
    for _ in range(5):
        guard.failure("p", "A")
    for _ in range(5):
        guard.failure("p", "B")
    assert locked(guard, "p", "C", "h1") is not None
    assert locked(guard, "p", "C", "h2") is None  # reset elsewhere: profile key cleared
    assert locked(guard, "p", "A", "h2") is not None  # per-client lock stays


def test_default_construction_takes_no_arguments() -> None:
    PinGuard()
