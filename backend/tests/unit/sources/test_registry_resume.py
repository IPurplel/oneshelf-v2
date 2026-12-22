"""At startup, enabled sources continue a catalogue harvest a restart interrupted (live 2026-12-22: OAPEN sat idle)."""

from __future__ import annotations

from oneshelf.sources.base import SourceError
from oneshelf.sources.registry import resume_interrupted_builds


class _Resumable:
    def __init__(self, result: bool | Exception = True) -> None:
        self.calls = 0
        self.result = result

    def resume_interrupted_build(self) -> bool:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class _Plain:
    pass


class _Reg:
    def __init__(self, adapters: dict[str, object], enabled: set[str]) -> None:
        self.adapters = adapters
        self.enabled = enabled

    def ids(self) -> list[str]:
        return list(self.adapters)

    def is_enabled(self, source_id: str) -> bool:
        return source_id in self.enabled

    def get(self, source_id: str) -> object:
        return self.adapters[source_id]


def test_resumes_only_enabled_sources_that_support_it() -> None:
    oapen, off = _Resumable(), _Resumable()
    reg = _Reg({"oapen": oapen, "plain": _Plain(), "off": off}, enabled={"oapen", "plain"})
    assert resume_interrupted_builds(reg) == ["oapen"]  # type: ignore[arg-type]
    assert oapen.calls == 1 and off.calls == 0


def test_a_failing_source_does_not_stop_startup() -> None:
    bad, good = _Resumable(SourceError("unavailable", "down")), _Resumable()
    reg = _Reg({"bad": bad, "good": good}, enabled={"bad", "good"})
    assert resume_interrupted_builds(reg) == ["good"]  # type: ignore[arg-type]
