"""PIN lockout guard (stub; P1 implements - docs/plan/phase-1.md 4.2). In memory, thread-safe, injectable clock."""

from __future__ import annotations


class PinGuard:
    def check(self, profile_id: str, client: str, pin_hash_now: str) -> None:
        raise NotImplementedError("owned by P1")

    def failure(self, profile_id: str, client: str) -> int:
        raise NotImplementedError("owned by P1")

    def success(self, profile_id: str, client: str) -> None:
        raise NotImplementedError("owned by P1")
