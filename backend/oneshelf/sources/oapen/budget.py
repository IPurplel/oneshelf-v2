"""The requests made to the OAPEN host today, in one small file that survives a restart.

The site allows 1000 requests per address per day and then refuses reading too. The harvest (one request a page) and
the covers (two each, the link redirects) share what is left above ``OAPEN_DAILY_READING_RESERVE``; only opening a
book may use the reserve, and it is never refused here. Written by the harvest and cover threads, and by a book
download; never on a path that serves cached data. A file that does not exist yet starts from ``earlier``: the harvest
requests already counted for the day before this file held the count.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.oapen")

_REDIRECTED = 2  # a bitstream link answers with one redirect


class RequestBudget:
    def __init__(
        self,
        path: Path,
        *,
        clock: Callable[[], float] = time.time,
        earlier: Callable[[str], int] = lambda day: 0,
    ) -> None:
        self.path = path
        self._earlier = earlier
        self._clock = clock
        self._lock = threading.Lock()

    def take_harvest(self) -> bool:
        return self._take("harvest", 1, defaults.OAPEN_DAILY_HARVEST_REQUESTS, 1)

    def take_cover(self) -> bool:
        return self._take("covers", 1, defaults.OAPEN_DAILY_COVER_FETCHES, _REDIRECTED)

    def charge_book(self) -> None:
        with self._lock:
            state = self._load()
            state["total"] += _REDIRECTED
            try:
                self._save(state)
            except OSError as e:  # bookkeeping only: never a reason to refuse a book
                log.warning("could not count an OAPEN book request: %s", e)

    def _take(self, kind: str, amount: int, cap: int, requests: int) -> bool:
        ceiling = defaults.OAPEN_DAILY_REQUEST_LIMIT - defaults.OAPEN_DAILY_READING_RESERVE
        with self._lock:
            state = self._load()
            if state[kind] + amount > cap or state["total"] + requests > ceiling:
                return False
            state[kind] += amount
            state["total"] += requests
            self._save(state)
            return True

    def _load(self) -> dict[str, int]:
        today = datetime.fromtimestamp(self._clock(), UTC).date()
        day = today.toordinal()
        used = 0
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if raw["day"] == day:
                return {k: int(raw[k]) for k in ("day", "total", "harvest", "covers")}
        except FileNotFoundError:
            used = self._earlier(today.isoformat())
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return {"day": day, "total": used, "harvest": used, "covers": 0}

    def _save(self, state: dict[str, int]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, self.path)
