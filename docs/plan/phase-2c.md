# Phase 2c — Pepper&Carrot, Al Diwan, Rawiya

Owner approval 2026-12-20 (project thread): add Pepper&Carrot, Al Diwan (public-domain classical poetry only) and
Rawiya (only if its terms allow), all readable inside OneShelf. Same rules as phase 2b (`docs/plan/phase-2b.md`
§0 adapter contract; CLAUDE.md "Sources and network").

## 0. P2c-0 contracts (lead, done)
Stubs `sources/{peppercarrot,aldiwan,rawiya}.py`, registry, `_CAPS`, `SOURCE_ORDER`, settings and downloads
defaults, `hooks.ts` order. **Exception to the usual rule:** each package owns its own marked block in
`settings/defaults.py` (`# >>> P2c-N … # <<< P2c-N`) and may change hosts, classes and add constants there (the
lead's first values are guesses from research). A class name change must also be made in `_CAPS` (one line each,
also owned). Nothing else in contracts.

## 1. File ownership
| Package | Owns |
|---|---|
| P2c-1 Pepper&Carrot | `sources/peppercarrot.py`, its defaults block, tests `test_peppercarrot*.py`, fixtures `peppercarrot/**`, live test, ledger `peppercarrot.md` |
| P2c-2 Al Diwan | `sources/aldiwan.py` (or package), its block, tests `test_aldiwan*.py`, fixtures `aldiwan/**`, live test, ledger `aldiwan.md` |
| P2c-3 Rawiya | `sources/rawiya.py` (or package), its block, tests `test_rawiya*.py`, fixtures `rawiya/**`, live test, ledger `rawiya.md` |

## 2. Packages
- **P2c-1 Pepper&Carrot** (`comic`, capability `pages`, LTR, languages from the site's translations, Arabic
  first). Work = the series (one work per language track is fine: `list_units(key, language)` returns episodes in
  that language, `ar` and `en` at least); unit = episode; pages = the episode's page images in that language
  (low-res web JPG, not the huge sources). Find the cleanest machine-readable listing first (the site may publish
  JSON/episode lists or a predictable file layout). Attribution text (CC BY 4.0, David Revoy) kept in SourceInfo.
- **P2c-2 Al Diwan** (`book`, `book_file` EPUB built on the server). Work = a poet **of a pre-modern era only**
  (Jahili, Islamic/Mukhadram, Umayyad, Abbasid, Andalusian, Mamluk, Ottoman; verify the site's era labels and
  hard-filter in the adapter, also for pasted URLs); unit = a poem; `fetch_book` builds a small RTL EPUB from the
  poem page (verses as lines, escaped). Honour `Crawl-delay: 3` (verify). Search over poets.
- **P2c-3 Rawiya** — **gate first:** read the site's terms/about/copyright pages. If they forbid automated
  reading, copying or caching, or the site needs login/JS to read, STOP and report (no code). Otherwise: work =
  novel, unit = chapter (`/read/N` or as found), `fetch_book` builds a one-chapter RTL EPUB from the inline text;
  never follow external links (MediaFire etc.). Downloads default off (rights stay with authors).

## 3. Outcome (2026-12-20)
- **P2c-1 Pepper&Carrot:** shipped (`ar`, `en`; robots allows `/0_sources/`, covers avoid the disallowed `/cache/`).
- **P2c-2 Al Diwan:** built on branch `p2c-aldiwan` but **not wired in**. Its Terms of Service §9 forbid intensive
  crawling, data extraction and copying the database without written permission, and §5/§7 say an old text is not
  automatically free of rights. On-demand reading inside OneShelf is the owner's decision (or the site's written
  permission); until then the source is absent.
- **P2c-3 Rawiya:** not built. Its publishing guidelines (`/guidelines`, updated 2026-10-16) say authors keep all
  rights and grant the platform permission to show a work "to readers here only" («هنا فقط»), and the footer says all
  rights reserved; later chapters load client-side. That does not allow showing the chapters in another app, so
  the owner's condition ("only if its terms allow") is not met. See `docs/source-ledger/rawiya.md`.
