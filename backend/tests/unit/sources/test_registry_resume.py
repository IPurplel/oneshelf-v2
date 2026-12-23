"""At startup, enabled sources continue a catalogue harvest a restart interrupted (live 2026-12-22: OAPEN sat idle)."""

from __future__ import annotations

import sqlite3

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


def test_any_failure_to_resume_is_only_logged() -> None:
    # a damaged index file (sqlite3.DatabaseError) or a full disk (OSError) must not stop the server from starting
    bad, full, good = (
        _Resumable(sqlite3.DatabaseError("malformed")),
        _Resumable(OSError(28, "full")),
        _Resumable(),
    )
    reg = _Reg({"bad": bad, "full": full, "good": good}, enabled={"bad", "full", "good"})
    assert resume_interrupted_builds(reg) == ["good"]  # type: ignore[arg-type]


def test_mangadex_reports_image_loads_as_its_docs_require(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # MangaDex's retrieving-chapter docs ask every reader to report each image fetched from a volunteer node;
    # it ships together with the owner-approved /at-home/server/ robots exception (2026-12-22)
    from oneshelf.config import Config
    from oneshelf.sources.registry import build_registry

    reg = build_registry(Config(data_dir=tmp_path))
    assert reg.get("mangadex")._report is True  # type: ignore[attr-defined]
