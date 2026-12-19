"""Sandboxed PDF render worker process (P-11, ARCHITECTURE 8.3a).

Started as ``python -I -m oneshelf.reader.pdf_worker`` by ``PoolPdfRenderer``. Order matters: resource limits are
applied first, only then is pypdfium2 imported and the first untrusted byte read. The process never opens a
socket, never writes a file, and never initialises PDFium's form environment, so no JavaScript or form action
can run; PDFium only rasterises what a page draws.

Protocol on stdin/stdout (fd 1 is moved to a private descriptor and fd 1 itself pointed at stderr, so a stray
print can never corrupt a frame). Request: ``u32 length`` + JSON ``{op, path, index, width}``. Response:
``u32 length`` + JSON header ``{ok, ...}`` + ``u32 length`` + body (JPEG bytes for ``render``, else empty).
Nothing is unpickled.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import time
from typing import IO, Any

MAX_REQUEST_BYTES = 64 * 1024
MAX_HEADER_BYTES = 8 * 1024 * 1024
MAX_BODY_BYTES = 64 * 1024 * 1024
_DOC_CACHE = 2  # open documents kept between jobs (a reader renders many pages of one book)


# ---------------------------------------------------------------- framing (also used by the pool)
def _read_exact(stream: IO[bytes], n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            raise EOFError("worker stream closed")
        buf += chunk
    return bytes(buf)


def _read_frame(stream: IO[bytes], limit: int) -> bytes:
    (n,) = struct.unpack(">I", _read_exact(stream, 4))
    if n > limit:
        raise ValueError("frame too large")
    return _read_exact(stream, n)


def write_request(stream: IO[bytes], req: dict[str, Any]) -> None:
    data = json.dumps(req).encode()
    stream.write(struct.pack(">I", len(data)) + data)
    stream.flush()


def read_response(stream: IO[bytes]) -> tuple[dict[str, Any], bytes]:
    head = json.loads(_read_frame(stream, MAX_HEADER_BYTES))
    body = _read_frame(stream, MAX_BODY_BYTES)
    if not isinstance(head, dict):
        raise ValueError("bad response header")
    return head, body


def _write_response(stream: IO[bytes], head: dict[str, Any], body: bytes = b"") -> None:
    h = json.dumps(head).encode()
    stream.write(struct.pack(">I", len(h)) + h + struct.pack(">I", len(body)) + body)
    stream.flush()


# ---------------------------------------------------------------- worker side
def _apply_limits(defaults: Any) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (defaults.PDF_WORKER_MEM_BYTES, defaults.PDF_WORKER_MEM_BYTES))
    cpu = defaults.PDF_WORKER_CPU_S
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # no file may grow: the worker writes nothing
    import signal

    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)  # a write then fails with EFBIG instead of killing us


def _block_side_effects() -> None:
    """Test mode only: make sockets and subprocesses raise so a test can prove the worker never needs them."""
    import os as _os
    import socket
    import subprocess

    def deny(*_a: Any, **_k: Any) -> Any:
        raise PermissionError("blocked in the PDF worker")

    socket.socket = deny  # type: ignore[misc,assignment]
    socket.create_connection = deny
    subprocess.Popen = deny  # type: ignore[misc,assignment]
    _os.system = deny
    _os.popen = deny


class _Refusal(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class _Worker:
    def __init__(self, defaults: Any, pdfium: Any, test_mode: bool) -> None:
        self.d = defaults
        self.pdfium = pdfium
        self.max_pages = defaults.PDF_MAX_PAGES
        if test_mode and os.environ.get("ONESHELF_PDF_WORKER_MAX_PAGES"):
            self.max_pages = int(os.environ["ONESHELF_PDF_WORKER_MAX_PAGES"])
        self.test_mode = test_mode
        self.docs: dict[tuple[str, int, int], Any] = {}

    def _open(self, path: Any) -> Any:
        if not isinstance(path, str) or not path:
            raise _Refusal("invalid", "bad path")
        try:
            st = os.stat(path)
            if not os.path.isfile(path):
                raise _Refusal("invalid", "not a regular file")
            if st.st_size > self.d.PDF_MAX_BYTES:
                raise _Refusal("invalid", "file over the size cap")
            key = (path, st.st_size, st.st_mtime_ns)
            if key in self.docs:
                return self.docs[key]
            with open(path, "rb") as f:
                if b"%PDF-" not in f.read(1024):
                    raise _Refusal("invalid", "no %PDF- header")
        except OSError as e:
            raise _Refusal("invalid", f"unreadable: {e.strerror}") from e
        try:
            doc = self.pdfium.PdfDocument(
                path
            )  # read-only; no PdfDocument.init_forms(): no form/JS environment
        except self.pdfium.PdfiumError as e:
            if getattr(e, "err_code", None) == 4:  # FPDF_ERR_PASSWORD
                raise _Refusal("encrypted", "password required") from e
            raise _Refusal("invalid", "cannot be opened") from e
        n = len(doc)
        if n == 0:
            doc.close()
            raise _Refusal("invalid", "no pages")
        if n > self.max_pages:
            doc.close()
            raise _Refusal("too_many_pages", f"{n} pages")
        while len(self.docs) >= _DOC_CACHE:
            self.docs.pop(next(iter(self.docs))).close()
        self.docs[key] = doc
        return doc

    def info(self, path: Any) -> dict[str, Any]:
        import hashlib

        doc = self._open(path)
        aspects = []
        for i in range(len(doc)):
            w, h = doc.get_page_size(i)
            if not (w > 0 and h > 0):
                raise _Refusal("invalid", f"page {i} has no size")
            aspects.append(w / h)
        sha = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                sha.update(chunk)
        return {"ok": True, "page_count": len(aspects), "aspects": aspects, "sha256_12": sha.hexdigest()[:12]}

    def render(self, path: Any, index: Any, width: Any) -> bytes:
        from io import BytesIO

        if not isinstance(index, int) or not isinstance(width, int) or isinstance(index, bool):
            raise _Refusal("invalid", "bad index or width")
        if not 16 <= width <= 8192:
            raise _Refusal("invalid", "width out of range")
        doc = self._open(path)
        if not 0 <= index < len(doc):
            raise _Refusal("invalid", "page index out of range")
        page = doc[index]
        try:
            pw, ph = page.get_size()
            if not (pw > 0 and ph > 0):
                raise _Refusal("invalid", "page has no size")
            scale = width / pw
            if ph * scale > self.d.PDF_MAX_HEIGHT_PX:
                scale = self.d.PDF_MAX_HEIGHT_PX / ph
            bitmap = page.render(scale=scale)
            img = bitmap.to_pil().convert("RGB")
        finally:
            page.close()
        out = BytesIO()
        img.save(out, "JPEG", quality=self.d.PDF_JPEG_QUALITY)
        return out.getvalue()

    def probe(self) -> dict[str, Any]:
        import socket
        import subprocess

        def blocked(fn: Any) -> bool:
            try:
                fn()
            except PermissionError:
                return True
            except Exception:  # noqa: BLE001
                return False
            return False

        return {
            "ok": True,
            "socket_blocked": blocked(lambda: socket.socket()),
            "subprocess_blocked": blocked(lambda: subprocess.Popen(["true"])),  # noqa: S607
        }

    def limits(self) -> dict[str, Any]:
        import resource

        g = resource.getrlimit
        return {
            "ok": True,
            "as": g(resource.RLIMIT_AS)[0],
            "cpu": g(resource.RLIMIT_CPU)[0],
            "core": g(resource.RLIMIT_CORE)[0],
            "nofile": g(resource.RLIMIT_NOFILE)[0],
        }

    def handle(self, req: Any) -> tuple[dict[str, Any], bytes]:
        if not isinstance(req, dict):
            raise _Refusal("invalid", "request must be an object")
        op = req.get("op")
        if op == "info":
            return self.info(req.get("path")), b""
        if op == "render":
            return {"ok": True}, self.render(req.get("path"), req.get("index"), req.get("width"))
        if op == "limits":
            return self.limits(), b""
        if op == "probe" and self.test_mode:
            return self.probe(), b""
        raise _Refusal("invalid", "unknown op")


def main() -> int:
    # fd 1 becomes private to the frame protocol; anything else that prints lands on stderr
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    inp = sys.stdin.buffer

    from oneshelf.settings import defaults  # light module: constants only

    _apply_limits(defaults)  # before pypdfium2 (and so before any untrusted byte) is touched
    test_mode = os.environ.get("ONESHELF_PDF_WORKER_TEST_MODE") == "1"
    import pypdfium2 as pdfium
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = defaults.IMAGE_MAX_PIXELS
    if test_mode:
        _block_side_effects()
    worker = _Worker(defaults, pdfium, test_mode)

    while True:
        try:
            raw = _read_frame(inp, MAX_REQUEST_BYTES)
        except EOFError:
            return 0
        except ValueError:
            _write_response(out, {"ok": False, "code": "invalid", "detail": "request too large"})
            return 1  # the stream is out of sync; the pool replaces us
        try:
            head, body = worker.handle(json.loads(raw))
        except _Refusal as r:
            head, body = {"ok": False, "code": r.code, "detail": r.detail}, b""
        except json.JSONDecodeError:
            head, body = {"ok": False, "code": "invalid", "detail": "bad json"}, b""
        except MemoryError:
            _write_response(out, {"ok": False, "code": "invalid", "detail": "out of memory", "exit": True})
            return 1
        except Exception as e:  # noqa: BLE001  PDFium/Pillow failures on hostile input
            head, body = {"ok": False, "code": "invalid", "detail": type(e).__name__}, b""
        head["cpu_s"] = time.process_time()  # the pool recycles this worker before RLIMIT_CPU can kill it
        _write_response(out, head, body)


if __name__ == "__main__":
    sys.exit(main())
