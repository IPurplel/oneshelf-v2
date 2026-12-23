"""One-shot SVG render worker (see ``oneshelf.core.svg_raster``).

``python -I -m oneshelf.core.svg_worker <width>``: SVG bytes on stdin, PNG bytes on stdout, exit 0; anything else
exits non-zero with nothing on stdout. Resource limits are applied before the first untrusted byte is read, the
document is checked again here, and resvg runs with no resources directory and no network.
"""

from __future__ import annotations

import sys


def _apply_limits() -> None:
    import resource
    import signal

    from oneshelf.settings import defaults

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (defaults.SVG_WORKER_MEM_BYTES, defaults.SVG_WORKER_MEM_BYTES))
    cpu = defaults.SVG_WORKER_CPU_S
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # the worker writes no file
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)


def main(argv: list[str]) -> int:
    _apply_limits()
    from oneshelf.core.svg_raster import unsafe_svg_reason
    from oneshelf.settings import defaults

    try:
        width = int(argv[1])
    except (IndexError, ValueError):
        return 2
    if not 1 <= width <= defaults.SVG_RASTER_MAX_WIDTH:
        return 2
    data = sys.stdin.buffer.read(defaults.SVG_MAX_BYTES + 1)
    if len(data) > defaults.SVG_MAX_BYTES or unsafe_svg_reason(data) is not None:
        return 3
    import resvg_py

    try:
        png = bytes(resvg_py.svg_to_bytes(svg_string=data.decode("utf-8"), width=width))
    except (ValueError, MemoryError):
        return 4
    sys.stdout.buffer.write(png)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
