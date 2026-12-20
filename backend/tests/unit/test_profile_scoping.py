"""ARCHITECTURE 5.4: per-profile SQL always names profile_id; pin_hash is touched only by profiles/repo.py.

Parses every SQL string literal (adjacent-literal concatenation and the constant parts of f-strings) in the
repo-style modules and checks the statements.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "oneshelf"
PER_PROFILE = re.compile(
    r"\b(shelf_entries|reading_state|profile_settings|track_preferences|follows|notifications)\b", re.I
)
SQL_START = re.compile(r"^\s*\(?\s*(SELECT|INSERT|UPDATE|DELETE|WITH|REPLACE)\b", re.I)

# Modules allowed to mention pin_hash. profiles/repo.py is the only reader/writer of the hash value. The session
# loader only tests `pin_hash IS NOT NULL` to derive has_pin and never selects the hash itself (P0 contract file).
PIN_HASH_ALLOWED = {"profiles/repo.py", "profiles/session_repo.py"}


def sql_literals(source: str) -> list[str]:
    out: list[str] = []
    tree = ast.parse(source)
    parts = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    for node in ast.walk(tree):
        if id(node) in parts:
            continue  # a fragment of an f-string: judged as part of the whole
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        elif isinstance(node, ast.JoinedStr):
            text = "".join(
                p.value for p in node.values if isinstance(p, ast.Constant) and isinstance(p.value, str)
            )
        else:
            continue
        if SQL_START.match(text):
            out.append(text)
    return out


def scoping_violations(statements: list[str]) -> list[str]:
    return [s for s in statements if PER_PROFILE.search(s) and "profile_id" not in s]


def repo_modules() -> list[Path]:
    found = (
        set(ROOT.rglob("*repo*.py")) | set(ROOT.rglob("catalog_*.py")) | set((ROOT / "progress").glob("*.py"))
    )
    return sorted(found)


def test_checker_catches_unscoped_statements() -> None:
    bad = sql_literals(
        'q = "SELECT * FROM shelf_entries WHERE work_id = ?"\nr = ("DELETE FROM reading_state " "WHERE x=1")'
    )
    assert len(scoping_violations(bad)) == 2
    good = sql_literals('q = "SELECT * FROM shelf_entries WHERE profile_id = ? AND work_id = ?"')
    assert scoping_violations(good) == []
    assert sql_literals('f = f"UPDATE profile_settings SET v = {x} WHERE profile_id = ?"') != []


def test_the_scan_sees_the_real_modules() -> None:
    names = {p.relative_to(ROOT).as_posix() for p in repo_modules()}
    assert {"profiles/repo.py", "library/shelf_repo.py", "profiles/session_repo.py"} <= names


@pytest.mark.parametrize("path", repo_modules(), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_per_profile_statement_is_scoped(path: Path) -> None:
    bad = scoping_violations(sql_literals(path.read_text()))
    assert not bad, f"{path.relative_to(ROOT)} has unscoped per-profile SQL: {bad}"


def test_pin_hash_only_in_the_profile_repo() -> None:
    offenders = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in PIN_HASH_ALLOWED:
            continue
        if any("pin_hash" in s for s in sql_literals(path.read_text())):
            offenders.append(rel)
    assert offenders == []


def test_session_repo_never_selects_the_hash_value() -> None:
    for s in sql_literals((ROOT / "profiles/session_repo.py").read_text()):
        for m in re.finditer(r"pin_hash", s):
            assert s[m.start() :].startswith("pin_hash IS NOT NULL"), s
