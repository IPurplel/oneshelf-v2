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
from pydantic import SecretStr

from oneshelf import cli
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.profiles import accounts, accounts_repo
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


# ---- reset-owner-password -----------------------------------------------------------------------
def _turn_on(conn: Any, owner: ProfileRow) -> str:
    password = factories.random_password()
    accounts_repo.set_username(conn, owner.id, "sara", accounts.username_key("sara"))
    accounts_repo.set_password_hash(conn, owner.id, accounts.hash_password(SecretStr(password)), temp=False)
    return password


def _password_hash(conn: Any, owner: ProfileRow) -> str | None:
    return accounts_repo.own_credentials(conn, owner.id)[1]


def test_reset_owner_password_replaces_it_and_signs_the_owner_out(
    config: Config, conn: Any, client: TestClient, owner: ProfileRow, capsys: pytest.CaptureFixture[str]
) -> None:
    old = _turn_on(conn, owner)
    headers = {"Sec-Fetch-Site": "same-origin"}
    signed_in = client.post(
        "/api/accounts/sign-in", json={"username": "sara", "password": old}, headers=headers
    )
    assert signed_in.status_code == 200
    new = factories.random_password()
    cli.reset_owner_password(config, read_password=reader(new, new), is_tty=lambda: True)
    out = capsys.readouterr()
    assert new not in out.out + out.err and "sara" in out.out
    assert conn.execute("SELECT count(*) FROM device_accounts").fetchone()[0] == 0
    fresh = TestClient(client.app, base_url="http://127.0.0.1", client=("127.0.0.1", 40000), headers=headers)
    body = {"username": "sara", "password": old}
    assert fresh.post("/api/accounts/sign-in", json=body).status_code == 401
    assert fresh.post("/api/accounts/sign-in", json={**body, "password": new}).status_code == 200


@pytest.mark.parametrize("case", ["mismatch", "short", "no tty"])
def test_reset_owner_password_refusals_change_nothing(
    config: Config, conn: Any, owner: ProfileRow, case: str
) -> None:
    _turn_on(conn, owner)
    before = _password_hash(conn, owner)
    a, b = factories.random_password(), factories.random_password()
    answers = {"mismatch": (a, b), "short": (a[:4], a[:4]), "no tty": (a, a)}[case]
    with pytest.raises(cli.CliError) as e:
        cli.reset_owner_password(config, read_password=reader(*answers), is_tty=lambda: case != "no tty")
    assert a[:4] not in str(e.value)
    assert _password_hash(conn, owner) == before


def test_reset_owner_password_does_not_turn_accounts_on(config: Config, conn: Any, owner: ProfileRow) -> None:
    new = factories.random_password()
    with pytest.raises(cli.CliError):
        cli.reset_owner_password(config, read_password=reader(new, new), is_tty=lambda: True)
    assert not accounts_repo.accounts_on(conn)
