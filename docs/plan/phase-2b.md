# Phase 2b — Arabic-first legal book sources (Internet Archive, OpenITI, ACO)

Owner request 2026-12-20: add more legal reading sources, Arabic first, **every one readable inside OneShelf**
(no link-out-only source). Research: project file `research/new-sources-2026-12.md`. Same rules as phase 2
(CLAUDE.md "Sources and network"): robots enforced at runtime, honest UA, plain httpx through
`oneshelf.sources.http`, fixtures only, no network in tests.

## 0. P2b-0 contracts (lead, done before the packages)

- `settings/defaults.py`: `ARCHIVE_*`, `OPENITI_*`, `ACO_*` hosts, class budgets (also the caps),
  `SOURCE_DEFAULT_SETTINGS` (all `{}`), `SOURCE_ORDER` (`… safahat, aco, openiti, archive, gutenberg …`).
- `sources/governor.py` `_CAPS`; `sources/registry.py` binds the three through `_bound(...)`.
- Stubs `sources/{archive,openiti,aco}.py` (StubAdapter with the final `SourceInfo` and `host_classes`).
- `frontend/src/features/search/hooks.ts` `sourceOrder`.
- Tests: `tests/unit/sources/test_phase2b_contracts.py`; order/rated tables in phase-2 tests.

Contract every adapter keeps: `kinds=("book",)`, capabilities `search, work, catalog, book_file` (no `pages`),
one `one_shot` unit per work, `rating_scheme=None`, `bind_http`/`bind_stack`, `_call` with the 600 s
down-marker exactly like `standardebooks.py`, `latest` → `SourceError("capability")`, page methods →
`SourceError("capability")`, `fetch_book` streams through `http.download` with `on_progress=self.book_progress`,
checks magic bytes (`%PDF-` / `PK\x03\x04`), deletes `dest` on any failure, caps at
`min(max_bytes, PDF_MAX_BYTES|BOOK_MAX_BYTES)`. Every URL taken from a response is host- and path-checked.

## 1. File ownership

| Package | Owns |
|---|---|
| P2b-1 Internet Archive | `oneshelf/sources/archive.py`; `tests/unit/sources/test_archive.py`; `tests/integration/test_archive_api.py`; `tests/fixtures/sources/archive/**`; `tests/live/test_live_archive.py`; `docs/source-ledger/archive.md` |
| P2b-2 OpenITI | `oneshelf/sources/openiti/**` (replaces `openiti.py`; package allowed); `tests/unit/sources/test_openiti*.py`; `tests/integration/test_openiti_api.py`; `tests/fixtures/sources/openiti/**`; `tests/live/test_live_openiti.py`; `docs/source-ledger/openiti.md` |
| P2b-3 ACO | `oneshelf/sources/aco.py`; `tests/unit/sources/test_aco.py`; `tests/integration/test_aco_api.py`; `tests/fixtures/sources/aco/**`; `tests/live/test_live_aco.py`; `docs/source-ledger/aco.md` |
| Lead | everything else (contracts, `docs/source-ledger.md` index, ARCHITECTURE, ROADMAP) |

A package that needs a contract change stops and reports it.

## 2. Packages

### P2b-1 Internet Archive (`archive`, book_format `pdf`)
- Search: `GET https://archive.org/advancedsearch.php?q=…&fl[]=identifier&fl[]=title&fl[]=creator&fl[]=language&fl[]=licenseurl&fl[]=description&rows={ARCHIVE_SEARCH_ROWS}&page={p}&output=json`.
  Query = `({user terms}) AND mediatype:texts AND (licenseurl:*creativecommons.org* OR licenseurl:*publicdomain*)
  AND NOT collection:({ARCHIVE_EXCLUDED_COLLECTIONS})`, plus `AND language:(ara OR eng)` from the profile's
  `languages` via `ARCHIVE_LANGUAGES` (unknown languages ignored; none left → no language clause). User terms are
  escaped for Lucene (no field syntax from the user). `next_page` from `numFound`, capped at `ARCHIVE_MAX_PAGE`.
- Key = IA identifier (`^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$`). `resolve_url`: `https://archive.org/details/{id}[/…]`.
- Work: `GET https://archive.org/metadata/{id}` → title, creator (str or list), description (HTML → text),
  language, cover `https://archive.org/services/img/{id}`. **Licence re-checked here**: an item whose
  `licenseurl` does not match `ARCHIVE_LICENSE_PATTERNS`, that is in an excluded collection, or has
  `access-restricted-item: "true"` → `SourceError("not_found")` (pasted URLs cannot bypass the filter).
- Unit: available when `files` has a PDF (`format` "Text PDF" or "Image Container PDF", or name ends `.pdf`,
  original preferred, smallest-size tie-break not needed), else `external` (none are expected to show).
- `book_file` → `https://archive.org/download/{id}/{quoted file name}`; download follows the redirect to
  `ia*.us.archive.org` (governed by `files`).
- Reading direction: `rtl` when the item language is Arabic.

### P2b-2 OpenITI (`openiti`, book_format `epub`)
- Step 0: find, on GitHub (`raw.githubusercontent.com` only — robots 404 = allowed), the release **metadata
  file** (CSV/TSV listing every text version with its URI, title, author, death date, and the path of the
  mARkdown file in the per-period repos `OpenITI/0025AH … OpenITI/1450AH`) and a sample text. Record both in the
  ledger with provenance, and the licence statement (CC BY-NC-SA 4.0 per KITAB, verify).
- Catalogue: like Gutenberg, a local search index built at BACKGROUND from the metadata file into the source's
  own cache dir (no DB table needed; if one is needed, stop and report), refreshed after
  `OPENITI_CATALOG_MAX_AGE_S`. Search is local (Arabic normalisation: alef forms, ta marbuta/ha, ya/alif
  maqsura, tatweel and diacritics stripped), over title and author (Arabic and transliterated).
  While the index is building, search answers `SourceError("catalog_building")`.
- Key = OpenITI version URI (e.g. `0310Tabari.Tarikh.Shamela0009783-ara1`).
- Work from the index; one unit; `book_file` → the raw URL of the mARkdown file.
- `fetch_book` downloads the text (cap `OPENITI_TEXT_MAX_BYTES`) and writes a valid **EPUB** to `dest`
  (mimetype stored first, container.xml, OPF with `dir="rtl"`/`page-progression-direction="rtl"`, nav, one XHTML
  per `### |` section, text HTML-escaped, mARkdown markup stripped to paragraphs/headings, header metadata block
  dropped). Pure-Python (`zipfile`), streamed section by section; tested on a fixture.

### P2b-3 Arabic Collections Online (`aco`, book_format `pdf`)
- Search: `GET https://aco.dlib.nyu.edu/search?q={q}&page={p}` → `.item-list .item`: key from the
  `/book/{id}/1` link (`^[a-z]+_aco\d{6}$`), English title, Arabic title (`[dir=rtl] .md_title`), author,
  date, provider; `next_page` from `a[rel=next]`. Listing title = Arabic title when present.
- `resolve_url`: `https://aco.dlib.nyu.edu/book/{id}[/n]`.
- Work: the book page `https://aco.dlib.nyu.edu/book/{id}/1` (step 0: capture it; if it lacks metadata, a
  single-result search by id) → titles, author, subject, PDF links.
- Unit available when a low-resolution PDF link exists (`mc.dlib.nyu.edu/files/books/{id}/{id}_lo.pdf`,
  host/path checked; `http://` upgraded to `https://` only if step 0 shows https answers, otherwise stop and
  report — the egress policy may refuse plain http).
- Reading direction `rtl`.

## 3. Exit

All backend gates green (`ruff`, `ruff format --check`, `mypy`, `pytest`), each ledger filled (robots verdict
per host with date and how it was read), live tests marked `live`, PR into `main` approved by the owner.
