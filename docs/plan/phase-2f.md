# Phase 2f — toward 30 sources (Arabic first, English second)

Owner ask 2026-12-23 (project thread): the library has too few sites; reach 30, Arabic first, English second, no
weak filler. Research: project files `research/round5/` (BRIEF.md and six detail files) and
`research/round4/books-other.md`, `comics.md`. Same rules as phase 2d (`docs/plan/phase-2d.md` §0–§1: stubs,
owned defaults blocks, file ownership) and the adapter contract in `docs/plan/phase-2b.md` §0. Models:
`sources/standardebooks.py` (EPUB file), `sources/aco.py` / `sources/dadd.py` (PDF), `sources/wikisource/`
(dump + local index + server-built EPUB), `sources/peppercarrot.py` (comic pages), `sources/fadedpage/` (local
index from a listing).

## 0. P2f-0 contracts (lead, done)
Stubs `sources/{enwikisource,arwikibooks,enwikibooks,islamhouse,storybooks,letsread,aozora,ebookslibres,
wolnelektury,ganjoor,grisebouille}.py`, registry entries, `_CAPS`, `SOURCE_ORDER`, settings and downloads
defaults, `hooks.ts` order and `sourceOrder.test.ts`. Each package owns its `# >>> P2f-N` block in
`settings/defaults.py` and may change hosts, classes and add constants there; a class-name change must also be
made in the tests' class tables. A stub may become a package (`sources/<id>/__init__.py`). Nothing else in shared
contracts; if one is wrong, stop and report.

## 1. File ownership
As phase 2d §1. **P2f-1** also owns `sources/wikisource/**`, its tests and fixtures, and the ledger
`docs/source-ledger/wikisource.md`; the three new wiki ids are thin modules that build the shared adapter.

## 2. Packages
- **P2f-1 wiki family** (its Wikibooks were taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, server-built EPUB). Generalise `sources/wikisource/` to a `WikiProject`
  description (dump name such as `enwikisource`, language, direction, display site, licence credit, Page
  namespace names, hidden namespace prefixes, verse templates, which namespaces are works, index limits) and
  register `enwikisource`, `arwikibooks`, `enwikibooks` (same export family
  `dumps.wikimedia.org/other/mediawiki_content_current/<db>/`). The Arabic `wikisource` id, its keys, its index
  directory and its behaviour must not change (existing tests stay green; no forced rebuild). Wikibooks: a book
  is a top page plus its sub-pages (already how Wikisource works are grouped). English Wikisource is ~3.5 GB
  compressed: stream it, keep memory bounded, set its own limits (transclusion copy total, index size) in the
  defaults block, and build in the background at low priority. Wikimedia allows 3 connections per address: all
  wiki ids together download one file at a time (a shared lock). EPUB `lang`/`dir` per project.
- **P2f-2 islamhouse** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, PDF). Official API `https://api3.islamhouse.com/v3/<key>/main/books/...`
  (public key from the project's own docs; it is not a secret, keep it in the defaults block). Arabic books first
  (`/ar/ar/`), English (`/en/en/`). PDF from `d1.islamhouse.com`; skip items without a PDF. Terms (GitHub
  IslamHouse-API hub): reuse allowed if the text is unaltered and the source cited — show the attribution and the
  item's source URL. No published rate limit: keep the guessed budget.
- **P2f-3 storybooks** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, EPUB built from story text + images). Global Storybooks Arabic
  (`global-asp.github.io/storybooks-arabic/`) and English. Prefer the project's own data in its public GitHub
  repositories (raw.githubusercontent.com) over HTML pages. Licence per story in the work metadata; vowelled text
  kept as is; RTL for Arabic.
- **P2f-4 letsread** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, EPUB). Public JSON on `letsreadasia.org/api/` (book preview with `epubUrl`,
  `pdfUrl`, `license`); find the catalogue listing endpoint. English first, plus the other languages the API
  lists (map to ISO codes). Licence per book. If no listing endpoint is allowed and usable, stop and report.
- **P2f-5 aozora** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, server-built EPUB, Japanese). Official catalogue CSV (list_person_all_extended,
  CC BY 4.0) into a local index; only works whose copyright has expired (the CSV flag). Text from the XHTML file
  (Shift_JIS or UTF-8), sanitized, ruby kept as `<ruby>`; horizontal text.
- **P2f-6 ebookslibres** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, EPUB). OPDS `/opds/index.php` into a local index (robots Crawl-delay 10:
  harvest slowly in the background). Leave out books marked "auteur contemporain" (private use only).
- **P2f-7 wolnelektury** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, EPUB). REST `/api/books/` (one list call; cache with a TTL), EPUB link per
  book. Never `/szukaj/` or `/katalog/` (robots).
- **P2f-8 ganjoor** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, server-built EPUB, Persian, RTL). REST `api.ganjoor.net` (check its robots and the
  endpoints for poets, books/categories and poems). Work = a poet's book (category); one EPUB of its poems with
  verse lines (hemistichs side by side as Wikisource verse is rendered).
- **P2f-9 grisebouille** (`comic`, `pages`, LTR). Series from `/series` and `/serie/<name>`; units = posts of a
  comic series; pages = the post's comic images (alt text kept if the contract allows). French, and English posts
  under `/en/` where they exist. Political satire with some crude language: say so in the ledger (the owner can
  hide a source per profile).

Every package: TDD against recorded fixtures through `FakeSourceHttp`; one `live` test; ledger with robots verdict
per path (quote), terms quote, limits, fixture provenance, and its row in `docs/source-ledger.md`. Run the backend
gates before reporting.

## 3. Outcome
All nine packages built (2026-12-23); 30 remote sources in `SOURCE_ORDER`. The owner allowed seven hosts for the
cloud build (IslamHouse x2, Let's Read, Aozora, Ebooks libres, Ganjoor, Grise Bouille), so fixtures are real except
the wiki family (synthetic exports in the real format) and Ebooks libres (the host reset every TLS handshake: fully
synthetic, robots unread — its live test on the home server decides). Wiki ids gained `latest` from main's
Discover change. Review: 0 critical, 4 important, 6 minor, all fixed. Live tests for every new id still need a run
on the home server (no DNS in the cloud sandbox).
