"""Off-path full decode of newly cached pages (ARCHITECTURE 8.2 step 6; PERF-BACKEND-011).

One BACKGROUND thread, niced, at most ``VERIFY_PER_S`` images a second. The bytes come from the RAM tier when
they are there (no extra HDD read). A page that does not decode fully is evicted from both tiers, so the next
view refetches it.
"""

from __future__ import annotations

import contextlib
import logging
import os
import queue
import threading
from collections.abc import Callable
from io import BytesIO

from PIL import Image

from oneshelf.core.caches import Caches
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.reader.verify")

_STOP = object()


class Verifier:
    def __init__(
        self,
        caches: Caches,
        *,
        per_second: float = defaults.VERIFY_PER_S,
        sleep: Callable[[float], object] | None = None,
        start: bool = True,
    ) -> None:
        self._caches = caches
        self._interval = 1.0 / per_second if per_second > 0 else 0.0
        self._stopped = threading.Event()
        self._sleep: Callable[[float], object] = sleep or self._stopped.wait  # wakes at close
        self._q: queue.Queue[object] = queue.Queue(maxsize=2000)
        self._idle = threading.Event()
        self._idle.set()
        self._thread: threading.Thread | None = None
        if start:
            self._thread = threading.Thread(target=self._loop, name="reader-verify", daemon=True)
            self._thread.start()

    def enqueue(self, cache_key: str) -> None:
        self._idle.clear()
        with contextlib.suppress(queue.Full):  # verification is best effort
            self._q.put_nowait(cache_key)

    def verify_now(self, cache_key: str) -> bool:
        """Decode one cached page; evict it when it fails. True when the page is fine (or already gone)."""
        got = self._caches.pages.get(cache_key)  # RAM tier first: no file open on a RAM hit
        if got is None:
            return True
        try:
            data = got.data if got.data is not None else got.path.read_bytes()
            with Image.open(BytesIO(data)) as img:
                img.load()
            return True
        except Exception:  # noqa: BLE001  (Pillow raises many types on corrupt data)
            self._caches.pages.evict(cache_key)
            log.warning("evicted a cached page that failed a full decode (%s)", cache_key.split("?")[0])
            return False

    def wait_idle(self, timeout: float = 5.0) -> bool:
        return self._idle.wait(timeout)

    def _loop(self) -> None:
        with contextlib.suppress(OSError, AttributeError):
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)  # this thread only (Linux)
        while True:
            item = self._q.get()
            if item is _STOP:
                return
            try:
                self.verify_now(str(item))
            except Exception:  # noqa: BLE001
                log.debug("verify failed", exc_info=True)
            if self._q.empty():
                self._idle.set()
            elif self._interval:
                self._sleep(self._interval)

    def close(self) -> None:
        self._stopped.set()
        if self._thread is not None:
            self._q.put(_STOP)
            self._thread.join(timeout=2)
            self._thread = None
