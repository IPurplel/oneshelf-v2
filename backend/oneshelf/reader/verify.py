"""Off-path full decode verifier (stub; P3 implements)."""

from __future__ import annotations


class Verifier:
    def enqueue(self, cache_key: str) -> None:
        raise NotImplementedError("owned by P3")

    def close(self) -> None:
        raise NotImplementedError("owned by P3")
