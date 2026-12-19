from __future__ import annotations

import getpass
import sqlite3
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf import cli
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from tests import factories


def reader(*answers: str) -> Any:
    it: Iterator[str] = iter(answers)
    return lambda prompt: next(it)


def owner_hash(conn: sqlite3.Connection) -> str:
    return str(conn.execute("SELECT pin_hash FROM profiles WHERE is_owner = 1").fetchone()[0])


def test_reset_sets_new_hash_and_locks_owner_sessions(
    config: Config, conn: Any, owner: ProfileRow, owner_pin: str, capsys: pytest.CaptureFixture[str]
) -> None:
    token_unlocked = factories.make_session(conn, owner.id, pin_verified_at=clock.now_iso())
    new = factories.random_pin(8)
    cli.reset_owner_pin(config, read_pin=reader(new, new), is_tty=lambda: True)
    stored = owner_hash(conn)
    assert pin_mod.verify_pin(new, stored) and not pin_mod.verify_pin(owner_pin, stored)
    assert conn.execute("SELECT count(*) FROM sessions WHERE pin_verified_at IS NOT NULL").fetchone()[0] == 0
    out = capsys.readouterr()
    assert new not in out.out + out.err and owner_pin not in out.out + out.err and token_unlocked
    assert "locked" in out.out.lower()


def two_pins() -> tuple[str, str]:
    a = factories.random_pin(6)
    while (b := factories.random_pin(6)) == a:
        pass
    return a, b


def test_arabic_indic_digits_are_normalised(config: Config, conn: Any, owner: ProfileRow) -> None:
    pin = factories.random_pin(6)
    arabic = pin.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    cli.reset_owner_pin(config, read_pin=reader(arabic, arabic), is_tty=lambda: True)
    assert pin_mod.verify_pin(pin, owner_hash(conn))


def test_mismatched_confirmation_changes_nothing(
    config: Config, conn: Any, owner: ProfileRow, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin_a, pin_b = two_pins()
    before = owner_hash(conn)
    with pytest.raises(cli.CliError):
        cli.reset_owner_pin(config, read_pin=reader(pin_a, pin_b), is_tty=lambda: True)
    assert owner_hash(conn) == before
    monkeypatch.setenv("ONESHELF_DATA_DIR", str(config.data_dir))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter([pin_a, pin_b])
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": next(answers))
    assert cli.main(["reset-owner-pin"]) == 1
    assert owner_hash(conn) == before


def test_malformed_pin_is_refused_without_echo(
    config: Config, conn: Any, owner: ProfileRow, capsys: pytest.CaptureFixture[str]
) -> None:
    before = owner_hash(conn)
    with pytest.raises(cli.CliError) as e:
        cli.reset_owner_pin(config, read_pin=reader("12ab", "12ab"), is_tty=lambda: True)
    assert "12ab" not in str(e.value)
    assert owner_hash(conn) == before


def test_non_tty_is_refused(config: Config, conn: Any, owner: ProfileRow) -> None:
    pin_a, pin_b = two_pins()
    before = owner_hash(conn)
    with pytest.raises(cli.CliError):
        cli.reset_owner_pin(config, read_pin=reader(pin_a, pin_a), is_tty=lambda: False)
    assert owner_hash(conn) == before


def test_no_owner_is_refused(config: Config, client: TestClient) -> None:
    pin_a, pin_b = two_pins()
    with pytest.raises(cli.CliError):
        cli.reset_owner_pin(config, read_pin=reader(pin_a, pin_a), is_tty=lambda: True)


def test_missing_database_is_refused(tmp_path: Path) -> None:
    pin_a, pin_b = two_pins()
    cfg = Config(data_dir=tmp_path / "nothing")
    with pytest.raises(cli.CliError):
        cli.reset_owner_pin(cfg, read_pin=reader(pin_a, pin_a), is_tty=lambda: True)
    assert not cfg.db_path.exists()


def test_main_has_no_pin_option_and_help_lists_the_command(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        cli.main(["reset-owner-pin", "--pin", factories.random_pin(4)])
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e2:
        cli.main(["--help"])
    assert e2.value.code == 0
    out = capsys.readouterr().out
    assert "reset-owner-pin" in out and "--pin" not in out


def test_end_to_end_old_pin_fails_new_works_and_guard_lockout_clears(
    app: FastAPI,
    config: Config,
    client: TestClient,
    conn: Any,
    owner: ProfileRow,
    owner_pin: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t = {"now": datetime(2026, 3, 1, tzinfo=UTC)}
    monkeypatch.setattr(clock, "now", lambda: t["now"])
    headers = {"Sec-Fetch-Site": "same-origin"}

    def peer(ip: str) -> TestClient:
        return TestClient(app, base_url="http://127.0.0.1", client=(ip, 40000), headers=headers)

    # lock the owner profile for every client: 10 wrong PINs from two addresses
    for ip in ("192.168.1.10", "192.168.1.11"):
        c = peer(ip)
        for _ in range(5):
            c.put("/api/session", json={"profile_id": owner.id, "pin": factories.random_pin(8)})
    assert (
        peer("192.168.1.12").put("/api/session", json={"profile_id": owner.id, "pin": owner_pin}).status_code
        == 429
    )

    new = factories.random_pin(8)
    cli.reset_owner_pin(config, read_pin=reader(new, new), is_tty=lambda: True)
    t["now"] += timedelta(seconds=defaults.SESSION_MEMO_TTL_S + 1)
    fresh = peer("192.168.1.12")
    assert fresh.put("/api/session", json={"profile_id": owner.id, "pin": owner_pin}).status_code == 401
    assert fresh.put("/api/session", json={"profile_id": owner.id, "pin": new}).status_code == 200
