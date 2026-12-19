"""`python -m oneshelf.cli reset-owner-pin` (ARCHITECTURE 4.4). argparse with NO pin option and no env variable.

Console access to the server is owner access: the command prompts twice with ``getpass`` (never echoed), refuses a
non-TTY stdin, writes the new hash and locks every owner session in one transaction. It never prints the PIN.
"""

from __future__ import annotations

import argparse
import getpass
import sqlite3
import sys
from collections.abc import Callable, Sequence

from oneshelf.config import Config
from oneshelf.db.connection import connect, transaction
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles import repo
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
    adopt = sub.add_parser(
        "adopt-root",
        help="take a replacement folder as a storage root (data, cache, content, backup)",
        description="Adopt the configured folder as a storage root. Prints what changes and asks first.",
    )
    adopt.add_argument("kind", choices=["data", "cache", "content", "backup"])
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
    if args.command == "adopt-root":
        try:
            adopt_root(Config.from_env(), args.kind)
        except CliError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0
    return 2  # pragma: no cover  (argparse requires a command)


if __name__ == "__main__":
    raise SystemExit(main())
