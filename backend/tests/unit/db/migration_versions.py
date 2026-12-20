"""The newest migration on disk, so a test that checks "fully migrated" needs no edit when a phase adds one
(phases merge 3 -> 4 -> 5 and their migrations 0004/0005/0006 arrive in any order on a branch)."""

from oneshelf.db import migrate as migrate_mod


def latest_version() -> int:
    return max(int(p.name[:4]) for p in migrate_mod.MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"))
