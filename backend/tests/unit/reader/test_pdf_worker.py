"""Worker child process: protocol, limits, hostile files (P-11)."""

from __future__ import annotations

import resource
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from oneshelf.core.imagecheck import check_image
from oneshelf.reader import pdf_worker
from oneshelf.settings import defaults

FIX = Path(__file__).parent.parent.parent / "fixtures" / "pdf"


class Worker:
    def __init__(self, env_extra: dict[str, str] | None = None) -> None:
        env = {"PATH": "/usr/bin"} | (env_extra or {})
        self.proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "-I", "-m", "oneshelf.reader.pdf_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )

    def call(self, **req: Any) -> tuple[dict[str, Any], bytes]:
        assert self.proc.stdin and self.proc.stdout
        pdf_worker.write_request(self.proc.stdin, req)
        return pdf_worker.read_response(self.proc.stdout)

    def close(self) -> None:
        self.proc.kill()
        self.proc.wait()
        for f in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if f:
                f.close()


@pytest.fixture
def worker() -> Iterator[Worker]:
    w = Worker()
    yield w
    w.close()


def info(w: Worker, name: str) -> dict[str, Any]:
    head, _ = w.call(op="info", path=str(FIX / name))
    return head


def render(
    w: Worker, name: str, index: int = 0, width: int = defaults.PDF_RENDER_WIDTH
) -> tuple[dict[str, Any], bytes]:
    return w.call(op="render", path=str(FIX / name), index=index, width=width)


def test_info_text_pdf(worker: Worker) -> None:
    head = info(worker, "text.pdf")
    assert head["ok"] and head["page_count"] == 3
    assert head["aspects"] == pytest.approx([612 / 792] * 3)
    assert len(head["sha256_12"]) == 12


def test_info_mixed_sizes(worker: Worker) -> None:
    head = info(worker, "mixed.pdf")
    assert head["aspects"] == pytest.approx([612 / 792, 792 / 612, 0.1, 420 / 595])


def test_render_is_jpeg_with_render_width(worker: Worker) -> None:
    head, body = render(worker, "text.pdf", 1)
    assert head["ok"]
    img = check_image(body, max_bytes=10**7)
    assert img.media_type == "image/jpeg" and img.width == defaults.PDF_RENDER_WIDTH
    assert img.height == pytest.approx(img.width * 792 / 612, abs=2)


def test_render_arabic_and_scan_pages(worker: Worker) -> None:
    for name in ("arabic.pdf", "scan.pdf"):
        for i in (0, 1):
            head, body = render(worker, name, i, 800)
            assert head["ok"], head
            assert check_image(body, max_bytes=10**7).width == 800


def test_height_is_capped(worker: Worker) -> None:
    _, body = render(worker, "mixed.pdf", 2)
    img = check_image(body, max_bytes=10**7)
    assert img.height <= defaults.PDF_MAX_HEIGHT_PX
    assert img.width < defaults.PDF_RENDER_WIDTH  # width shrinks to keep the aspect
    assert img.width / img.height == pytest.approx(0.1, rel=0.02)


def test_huge_media_box_is_bounded(worker: Worker) -> None:
    _, body = render(worker, "huge_mediabox.pdf")
    img = check_image(body, max_bytes=10**7)
    assert img.width <= defaults.PDF_RENDER_WIDTH and img.height <= defaults.PDF_MAX_HEIGHT_PX


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("encrypted.pdf", "encrypted"),
        ("truncated.pdf", "invalid"),
        ("zero_pages.pdf", "invalid"),
        ("not_a_pdf.pdf", "invalid"),
        ("missing.pdf", "invalid"),
    ],
)
def test_bad_files_are_refused_by_info_and_render(worker: Worker, name: str, code: str) -> None:
    assert info(worker, name)["code"] == code
    head, body = render(worker, name)
    assert head["ok"] is False and head["code"] == code and body == b""


def test_page_out_of_range_is_invalid(worker: Worker) -> None:
    head, _ = render(worker, "text.pdf", 3)
    assert head["code"] == "invalid"


def test_too_many_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    w = Worker({"ONESHELF_PDF_WORKER_TEST_MODE": "1", "ONESHELF_PDF_WORKER_MAX_PAGES": "2"})
    try:
        assert info(w, "text.pdf")["code"] == "too_many_pages"
    finally:
        w.close()


def test_javascript_action_is_not_executed_and_output_is_identical(worker: Worker) -> None:
    _, with_js = render(worker, "js_form.pdf", 0, 600)
    _, no_js = render(worker, "form_nojs.pdf", 0, 600)
    assert with_js == no_js
    # (alert / getURL would need a socket or a subprocess; the test-mode worker raises on both, and survives)
    t = Worker({"ONESHELF_PDF_WORKER_TEST_MODE": "1"})
    try:
        head, body = render(t, "js_form.pdf", 0, 600)
        assert head["ok"] and body == with_js
        head, _ = t.call(op="probe")
        assert (
            head.pop("cpu_s") >= 0
        )  # every response reports the worker's CPU time (the pool recycles on it)
        assert head == {"ok": True, "socket_blocked": True, "subprocess_blocked": True}
    finally:
        t.close()


def test_rlimits_equal_the_defaults(worker: Worker) -> None:
    head, _ = worker.call(op="limits")
    assert head["as"] == defaults.PDF_WORKER_MEM_BYTES
    assert head["cpu"] == defaults.PDF_WORKER_CPU_S
    assert head["core"] == 0
    assert head["nofile"] <= 32
    assert resource.getrlimit(resource.RLIMIT_AS)[0] != defaults.PDF_WORKER_MEM_BYTES  # not the test process


def test_unknown_op_and_garbage_request_do_not_kill_the_worker(worker: Worker) -> None:
    head, _ = worker.call(op="rm -rf")
    assert head["ok"] is False and head["code"] == "invalid"
    assert worker.proc.stdin
    worker.proc.stdin.write(b"\x00\x00\x00\x05notjs")
    worker.proc.stdin.flush()
    assert worker.proc.stdout
    head, _ = pdf_worker.read_response(worker.proc.stdout)
    assert head["ok"] is False
    assert info(worker, "text.pdf")["ok"]
