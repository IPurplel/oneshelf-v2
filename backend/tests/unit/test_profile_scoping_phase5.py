"""ARCHITECTURE 5.4 for the phase-5 tables (plan 4.2): every SQL statement naming one of them names profile_id.

Kept apart from test_profile_scoping.py so phase 3/4/5 can each extend the scoping lint without touching the same
lines; it reuses that module's SQL extraction.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.unit.test_profile_scoping import ROOT, repo_modules, sql_literals

PHASE5_PER_PROFILE = re.compile(
    r"\b(collections|collection_items|tags|work_tags|work_notes|bookmarks|highlights|reading_history"
    r"|work_corrections|smart_shelves)\b",
    re.I,
)


def violations(statements: list[str]) -> list[str]:
    return [s for s in statements if PHASE5_PER_PROFILE.search(s) and "profile_id" not in s]


def test_checker_catches_unscoped_phase5_statements() -> None:
    bad = sql_literals('q = "SELECT * FROM bookmarks WHERE unit_id = ?"\nr = "DELETE FROM reading_history"')
    assert len(violations(bad)) == 2
    assert violations(sql_literals('q = "DELETE FROM reading_history WHERE profile_id = ?"')) == []


def test_the_scan_sees_the_phase5_repos() -> None:
    names = {p.relative_to(ROOT).as_posix() for p in repo_modules()}
    assert "organise/corrections_repo.py" in names


@pytest.mark.parametrize("path", repo_modules(), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_phase5_statement_is_scoped(path: Path) -> None:
    bad = violations(sql_literals(path.read_text()))
    assert not bad, f"{path.relative_to(ROOT)} has unscoped phase-5 SQL: {bad}"
