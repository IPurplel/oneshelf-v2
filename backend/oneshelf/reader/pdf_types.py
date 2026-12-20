"""PDF renderer contract (CONTRACT FILE; P3 consumes, P3b implements) plus FakePdfRenderer for P3's tests."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Literal, Protocol

from PIL import Image, ImageDraw

from oneshelf.sources.base import Priority

# Page shape of the fake PDF (alternating portrait / landscape, so `aspect` differs): width / height.
FAKE_PDF_PAGE_SIZES: tuple[tuple[int, int], ...] = ((400, 600), (600, 400)) * 6
FAKE_PDF_ASPECTS: tuple[float, ...] = tuple(w / h for w, h in FAKE_PDF_PAGE_SIZES)


@dataclass(frozen=True)
class PdfInfo:
    version: str
    page_count: int
    aspects: tuple[float, ...]  # width/height per page


class PdfError(Exception):
    def __init__(
        self, code: Literal["encrypted", "invalid", "too_many_pages", "timeout", "crashed"], detail: str = ""
    ) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class PdfRenderer(Protocol):
    def info(self, path: Path, *, priority: Priority = Priority.VIEW) -> PdfInfo: ...
    def render(self, path: Path, index: int, *, width_px: int, priority: Priority) -> bytes:
        """JPEG bytes; raises PdfError; the caller still runs core.imagecheck on them."""
        ...

    def close(self) -> None: ...


class FakePdfRenderer:
    """No pypdfium2: info comes from the configured aspects, render returns a generated JPEG after a delay."""

    def __init__(
        self,
        aspects: Sequence[float] = FAKE_PDF_ASPECTS,
        *,
        delay_s: float = 0.0,
        version: str = "fake-1",
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._aspects = tuple(aspects)
        self.delay_s = delay_s
        self._version = version
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_error: PdfError | None = None
        self.calls: list[tuple[str, Path, int | None, int | None, Priority | None]] = []
        self.closed = False
        self._memo: dict[tuple[int, int], bytes] = {}

    def fail_next(self, error: PdfError) -> None:
        with self._lock:
            self._next_error = error

    def _take_error(self) -> PdfError | None:
        with self._lock:
            err, self._next_error = self._next_error, None
            return err

    def info(self, path: Path, *, priority: Priority = Priority.VIEW) -> PdfInfo:
        with self._lock:
            self.calls.append(("info", path, None, None, priority))
        if (err := self._take_error()) is not None:
            raise err
        return PdfInfo(self._version, len(self._aspects), self._aspects)

    def render(self, path: Path, index: int, *, width_px: int, priority: Priority) -> bytes:
        with self._lock:
            self.calls.append(("render", path, index, width_px, priority))
        if (err := self._take_error()) is not None:
            raise err
        if not 0 <= index < len(self._aspects):
            raise PdfError("invalid", "page index out of range")
        if self.delay_s:
            self._sleep(self.delay_s)
        key = (index, width_px)
        with self._lock:
            cached = self._memo.get(key)
        if cached is not None:
            return cached
        height = max(1, round(width_px / self._aspects[index]))
        img = Image.new("RGB", (width_px, height), (245, 240, 228))
        ImageDraw.Draw(img).text((12, 12), f"PDF page {index + 1}", fill=(20, 20, 20))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=70)
        data = buf.getvalue()
        with self._lock:
            self._memo[key] = data
        return data

    def close(self) -> None:
        self.closed = True
