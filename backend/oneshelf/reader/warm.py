"""One-shot RAM warm-up after a restart (stub; P3 implements). Disk -> RAM only, never the network."""

from __future__ import annotations

import threading
from pathlib import Path

from oneshelf.core.caches import Caches


def warm_on_start(db_path: Path, caches: Caches) -> threading.Thread:
    raise NotImplementedError("owned by P3")
