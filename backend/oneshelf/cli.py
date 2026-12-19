"""`python -m oneshelf.cli reset-owner-pin` (stub; P1 implements). argparse with NO pin option (ARCHITECTURE 4.4)."""

from __future__ import annotations

import getpass
import sys
from collections.abc import Callable, Sequence

from oneshelf.config import Config


def reset_owner_pin(
    config: Config,
    *,
    read_pin: Callable[[str], str] = getpass.getpass,
    is_tty: Callable[[], bool] = sys.stdin.isatty,
) -> None:
    raise NotImplementedError("owned by P1")


def main(argv: Sequence[str] | None = None) -> int:
    raise NotImplementedError("owned by P1")


if __name__ == "__main__":
    raise SystemExit(main())
