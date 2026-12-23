"""`python -m oneshelf.cli reset-owner-pin` (ARCHITECTURE 4.4). argparse with NO pin option and no env variable.

Console access to the server is owner access: the command prompts twice with ``getpass`` (never echoed), refuses a
non-TTY stdin, writes the new hash and locks every owner session in one transaction. It never prints the PIN.
"""

from __future__ import annotations

import argparse
import getpass
import os
import shutil
import sqlite3
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import SecretStr

from oneshelf.config import Config
from oneshelf.core.ids import new_id
from oneshelf.db.connection import connect, transaction
from oneshelf.files import backup as backup_mod
from oneshelf.files import content_repo
from oneshelf.profiles import accounts, accounts_repo, repo
from oneshelf.profiles import pin as pin_mod
from oneshelf.settings import defaults


class CliError(Exception):
    """A refusal the operator should read; the message never contains a PIN."""


def reset_owner_pin(
    config: Config,
    *,
    read_pin: Callable[[str], str] = getpass.getpass,
    is_tty: Callable[[], bool] = sys.stdin.isatty,
) -> None:
    if not is_tty():
        raise CliError("refusing to read a PIN from a non-interactive input; run this in a terminal")
    if not config.db_path.exists():
        raise CliError("no database found: nothing to reset (is ONESHELF_DATA_DIR right?)")
    conn = connect(config.db_path)
    try:
        try:
            owner_id = repo.get_owner_id(conn)
        except sqlite3.OperationalError:
            owner_id = None
        if owner_id is None:
            raise CliError(
                "this database has no owner yet: finish the first-run setup in the browser instead"
            )
        first = read_pin(f"New owner PIN ({defaults.PIN_MIN_DIGITS}-{defaults.PIN_MAX_DIGITS} digits): ")
        second = read_pin("Repeat the new PIN: ")
        try:
            new_pin = pin_mod.normalize_pin(first)
            repeated = pin_mod.normalize_pin(second)
        except ValueError:
            raise CliError(
                f"the PIN must be {defaults.PIN_MIN_DIGITS}-{defaults.PIN_MAX_DIGITS} digits"
            ) from None
        if new_pin != repeated:
            raise CliError("the two PINs do not match; nothing was changed")
        new_hash = pin_mod.hash_pin(new_pin)
        with transaction(conn):
            repo.set_pin_hash(conn, owner_id, new_hash)
            locked = repo.lock_owner_sessions(conn, owner_id, except_token_hash=None)
    finally:
        conn.close()
    print("The owner PIN was changed.")
    print(f"{len(locked)} owner session(s) were locked; each must enter the new PIN.")
    print(
        "A running server clears the owner lockout on the next PIN attempt and applies the change within "
        f"{defaults.SESSION_MEMO_TTL_S} s. A lockout of one device clears by itself or when the server restarts."
    )


def reset_owner_password(
    config: Config,
    *,
    read_password: Callable[[str], str] = getpass.getpass,
    is_tty: Callable[[], bool] = sys.stdin.isatty,
) -> None:
    """The owner's own password (ARCHITECTURE 4.6). Everyone else gets a new one in the app, from whoever added them."""
    if not is_tty():
        raise CliError("refusing to read a password from a non-interactive input; run this in a terminal")
    if not config.db_path.exists():
        raise CliError("no database found: nothing to reset (is ONESHELF_DATA_DIR right?)")
    conn = connect(config.db_path)
    try:
        try:
            owner_id = repo.get_owner_id(conn)
            on = accounts_repo.accounts_on(conn)
        except sqlite3.OperationalError:
            owner_id, on = None, False
        if owner_id is None:
            raise CliError(
                "this database has no owner yet: finish the first-run setup in the browser instead"
            )
        if not on:
            raise CliError("accounts are not turned on: the owner signs in with the PIN only")
        low, high = defaults.PASSWORD_MIN, defaults.PASSWORD_MAX
        first = read_password(f"New owner password (at least {low} characters): ")
        second = read_password("Repeat the new password: ")
        if not low <= len(first) <= high:
            raise CliError(f"the password must be {low}-{high} characters")
        if first != second:
            raise CliError("the two passwords do not match; nothing was changed")
        password_hash = accounts.hash_password(SecretStr(first))
        with transaction(conn):
            accounts_repo.set_password_hash(conn, owner_id, password_hash, temp=False)
            accounts_repo.remove_from_devices(conn, owner_id)
            username = accounts_repo.own_credentials(conn, owner_id)[0]
    finally:
        conn.close()
    print(f"The owner password was changed. The username is: {username}")
    print(f"The owner must sign in again on every device (within {defaults.SESSION_MEMO_TTL_S} s).")


def adopt_root(
    config: Config,
    kind: str,
    *,
    confirm: Callable[[str], str] = input,
    is_tty: Callable[[], bool] = sys.stdin.isatty,
) -> None:
    """Take the folder configured for ``kind`` as that storage root (replacement disk, or ``data`` after the
    data-root guard refused a fresh library). Prints what will change and asks before touching anything."""
    from oneshelf.db.migrate import migrate
    from oneshelf.files.storage import KINDS, AdoptRefused, StorageRoots, read_marker

    if kind not in KINDS:
        raise CliError(f"unknown root {kind!r}; one of: {', '.join(KINDS)}")
    if not is_tty():
        raise CliError("refusing to run without a terminal: run this interactively")
    if kind == "data":
        migrate(config.db_path, config.snapshots_dir)  # a replaced data disk has no database yet
    elif not config.db_path.exists():
        raise CliError("no database found: is ONESHELF_DATA_DIR right?")
    conn = connect(config.db_path)
    try:
        roots = StorageRoots.open(config, conn)
        st = roots.status(kind)
        print(f"Root '{kind}': {st.path}")
        print(f"State now: {st.state}")
        if st.state == "ok":
            raise CliError("this root is fine already; nothing to adopt")
        print("What will change:")
        print(f"  - a marker file {defaults.ROOT_MARKER_NAME} is written into {st.path}")
        print("  - the database remembers this folder as the root (the old disk's id is forgotten)")
        if kind == "data":
            other = read_marker(config.content_dir)
            if other and other.get("install_id"):
                print("  - this database becomes the library of the content disk found there;")
                print("    files that were listed in the lost database will show up as strays, not deleted")
        else:
            print("  - nothing is deleted anywhere; files of the old disk stay unavailable until it returns")
        if confirm("Type 'yes' to continue: ").strip().lower() != "yes":
            raise CliError("not confirmed; nothing was changed")
        try:
            result = roots.adopt(kind)
        except AdoptRefused as e:
            reason = {"not_empty": "the folder is not empty", "already_ok": "the root is fine already"}.get(
                e.reason, e.reason
            )
            raise CliError(f"cannot adopt: {reason}") from None
        print(f"Root '{kind}' is now {result.state}.")
    finally:
        conn.close()


def verify_backup(path: Path) -> bool:
    """Open a copy of a backup and report; never prints a hash or a PIN. True when every check passed."""
    report = backup_mod.verify_backup_file(path)
    print(f"file: {path}")
    print(f"integrity: {'FAILED' if 'integrity_check failed' in report.problems else 'ok'}")
    print(f"schema version: {report.schema_version} (this code: {backup_mod.latest_schema_version()})")
    print(f"profiles: {report.profiles}")
    print(f"shelf entries: {report.shelf_entries}")
    print(f"progress rows: {report.progress_rows}")
    for problem in report.problems:
        print(f"problem: {problem}")
    print("result: " + ("OK" if report.ok else "NOT RESTORABLE"))
    return report.ok


def restore_backup(config: Config, path: Path, into: Path) -> Path:
    """Write a fresh data directory for a scratch instance. Never touches the live data directory: refuses it, a
    folder inside it, and any non-empty folder. The backup is verified first."""
    live = config.data_dir.resolve()
    target = into.resolve()
    if target == live or live in target.parents or target in live.parents:
        raise CliError("refusing to restore into (or around) the live data directory")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise CliError(f"{into} is not empty (or not a directory): choose a new, empty folder")
    report = backup_mod.verify_backup_file(path)
    if not report.ok:
        raise CliError("the backup did not verify: " + "; ".join(report.problems))
    target.mkdir(parents=True, exist_ok=True)
    dest = target / "oneshelf.db"
    part = target / "oneshelf.db.part"
    try:
        shutil.copyfile(path, part)
        fd = os.open(part, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(part, dest)
        _neutralise_copy(dest)
    except BaseException:
        part.unlink(missing_ok=True)
        dest.unlink(missing_ok=True)
        raise
    return dest


def _neutralise_copy(db: Path) -> None:
    """The copy must not own the live disks (see ``content_repo.neutralise_restored_copy``)."""
    conn = connect(db)
    try:
        content_repo.neutralise_restored_copy(conn, new_id())
    finally:
        conn.close()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m oneshelf.cli", description="OneShelf maintenance commands."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser(
        "reset-owner-pin",
        help="set a new owner PIN (prompts twice, no echo); locks every owner session",
        description="Set a new owner PIN. The PIN is read from the terminal only, never from an argument.",
    )
    sub.add_parser(
        "reset-owner-password",
        help="set a new owner password (prompts twice, no echo); signs the owner out everywhere",
        description="Set a new owner password, once accounts are on. It is read from the terminal only.",
    )
    adopt = sub.add_parser(
        "adopt-root",
        help="take a replacement folder as a storage root (data, cache, content, backup)",
        description="Adopt the configured folder as a storage root. Prints what changes and asks first.",
    )
    adopt.add_argument("kind", choices=["data", "cache", "content", "backup"])
    verify = sub.add_parser(
        "verify-backup",
        help="check a backup file: integrity, schema version, profile/shelf/progress counts",
        description="Opens a copy of the backup (the file itself is not touched) and reports. Exit 1 if it is not restorable.",
    )
    verify.add_argument("path", type=Path)
    restore = sub.add_parser(
        "restore-backup",
        help="write a fresh data directory from a backup, for a scratch instance",
        description="Verifies the backup, then writes DIR/oneshelf.db. DIR must be new or empty and is never the live "
        "data directory. Start a scratch instance with ONESHELF_DATA_DIR=DIR to look at it.",
    )
    restore.add_argument("path", type=Path)
    restore.add_argument("--into", type=Path, required=True, metavar="DIR")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "reset-owner-pin":
        try:
            reset_owner_pin(
                Config.from_env(),
                read_pin=lambda prompt: getpass.getpass(prompt),
                is_tty=lambda: sys.stdin.isatty(),
            )
        except CliError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0
    if args.command == "reset-owner-password":
        try:
            reset_owner_password(
                Config.from_env(),
                read_password=lambda prompt: getpass.getpass(prompt),
                is_tty=lambda: sys.stdin.isatty(),
            )
        except CliError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0
    if args.command == "adopt-root":
        try:
            adopt_root(Config.from_env(), args.kind)
        except CliError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0
    if args.command == "verify-backup":
        return 0 if verify_backup(args.path) else 1
    if args.command == "restore-backup":
        try:
            dest = restore_backup(Config.from_env(), args.path, args.into)
        except CliError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"Restored to {dest}")
        print(
            "Start a scratch instance with: "
            f"ONESHELF_DATA_DIR={dest.parent} ONESHELF_CONTENT_DIR={dest.parent}/content "
            f"ONESHELF_BACKUP_DIR={dest.parent}/backup python -m oneshelf"
        )
        print("(the content and backup folders must not be the live ones; the scratch copy never owns them)")
        return 0
    return 2  # pragma: no cover  (argparse requires a command)


if __name__ == "__main__":
    raise SystemExit(main())
