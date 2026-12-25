"""Live, read-only diagnostic for a household server. Download samples only into temporary storage."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from oneshelf.config import Config
from oneshelf.core.imagecheck import check_image
from oneshelf.reader.epub import parse_book
from oneshelf.reader.pdf import PoolPdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceAdapter, SourceError, Ticket
from oneshelf.sources.registry import build_registry


def check(adapter: SourceAdapter) -> str:
    sid = adapter.info.id
    if sid == "safahat":
        query = "جريمة قتل في بيكاديلي"
        lang = "ar"
    else:
        sample = defaults.COLLECTIONS[sid]["works"][0]
        query, lang = sample["title"], sample["lang"]
    results = adapter.search(query, 1, languages=[lang])
    if not results.items:
        raise SourceError("not_found", "No search results")
    key = results.items[0].source_key
    work = adapter.get_work(key)
    ticket = Ticket(Priority.VIEW)
    units = adapter.list_units(work.source_key, lang, ticket=ticket).units
    if not units or units[0].availability != "available" or units[0].external_url:
        raise SourceError("unavailable", "No internal reading unit")
    unit = units[0].source_key
    if "pages" in adapter.info.capabilities:
        desc = adapter.page_descriptor(unit, ticket=ticket)
        for index in sorted({0, desc.count - 1}):
            page = adapter.fetch_page(unit, desc, index, ticket=ticket)
            check_image(page.data, max_bytes=defaults.PAGE_MAX_BYTES)
        return f"{len(units)} units, {desc.count} images"
    with TemporaryDirectory() as tmp:
        ref = adapter.book_file(unit, ticket=ticket)
        dest = Path(tmp) / ("sample." + ref.format)
        adapter.fetch_book(ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=ticket)
        if ref.format == "pdf":
            renderer = PoolPdfRenderer(workers=1)
            try:
                count = renderer.info(dest).page_count
                renderer.render(dest, 0, width_px=360, priority=Priority.VIEW)
            finally:
                renderer.close()
        else:
            with ZipFile(dest) as z:
                count = len(parse_book(z)["spine"])
        if not count:
            raise SourceError("parse_error", "Empty file")
        return f"{len(units)} units, {ref.format} ({count})"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="*", help="collection ids (default all)")
    parser.add_argument("--route", choices=["configured", "direct", "warp"], default="configured")
    args = parser.parse_args()
    ids = [*defaults.COLLECTIONS, "safahat"]
    selected = args.sources or ids
    if set(selected) - set(ids):
        parser.error("Valid ids: " + ", ".join(ids))
    cfg = Config.from_env()
    if args.route != "configured":
        cfg = replace(
            cfg,
            warp_auto=False,
            warp_sources=tuple(selected) if args.route == "warp" else (),
            http_trust_env=False,
        )
    registry = build_registry(cfg)
    failures = 0
    try:
        for sid in selected:
            route = "warp" if sid in cfg.warp_sources else "auto" if cfg.warp_auto else "direct"
            try:
                result = check(registry.get(sid))
            except Exception as exc:
                failures += 1
                result = f"FAIL {type(exc).__name__} {str(exc)[:140]}"
            print(sid, route, result, flush=True)
    finally:
        registry.close()
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
