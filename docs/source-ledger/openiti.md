# OpenITI ledger

Status: **implemented (P2b-2, 2026-12-20).** Fixtures are real captures. Live numbers pending on the home server
(`tests/live/test_live_openiti.py`).

## 1. Identity and hosts
- Source id `openiti`, package `backend/oneshelf/sources/openiti/`, homepage `https://openiti.org/`. Operator:
  Open Islamicate Texts Initiative / KITAB project. Unrated. Content type `book`, language `ar` (Persian and other
  rows of the metadata are not indexed). Reading direction `rtl`.
- Host (`defaults.OPENITI_HOSTS`): `raw.githubusercontent.com` only. Class `raw`: 0.5 req/s, burst 2, concurrency 2.
- Corpus repository: `github.com/OpenITI/RELEASE` (pinned to tag `v2025.1.9` via `defaults.OPENITI_RELEASE_REF`, verified 2026-12-20 that metadata and data answer under the tag; tags per release; Zenodo
  `doi:10.5281/zenodo.3082463`). The per-period repos `OpenITI/0025AH ... 1450AH` carry the same `data/` tree, but
  the RELEASE repo holds every text under one `data/` root, so no period-to-repo mapping is needed.

## 2. robots.txt
`https://raw.githubusercontent.com/robots.txt` answers **404** (checked with curl, 2026-12-20): under RFC 9309 an
unavailable robots file means no restrictions. Nothing else is read from `github.com` at run time (the adapter only
*links* to `github.com/.../blob/...` as `source_url`).

| path pattern we request | capability | verdict |
|---|---|---|
| `/OpenITI/RELEASE/v2025.1.9/metadata/OpenITI_metadata_2025-1-9.tsv` | catalogue index | allowed (robots 404) |
| `/OpenITI/RELEASE/v2025.1.9/data/{author}/{book}/{version}[.mARkdown\|.completed\|.inProgress]` | book_file | allowed (robots 404) |

`api.github.com` is not used (not reachable for other repositories from the build sandbox, and not needed).

## 3. Limits
No published rate limit for `raw.githubusercontent.com` raw files; GitHub throttles by IP. Our budget is 0.5 req/s
(`OPENITI_CLASSES`). One index build = 1 request (12.1 MB); one book = 1 request (largest text in the release
41 MB; cap `OPENITI_TEXT_MAX_BYTES` = 64 MiB). Honest UA, no cookie, no token.

## 4. Catalogue (step 0 findings, 2026-12-20)
- Release metadata: `metadata/OpenITI_metadata_2025-1-9.tsv` (release 2025.1.9, commit `cfc4157`, 2026-02-09), the
  only file in `RELEASE/metadata/`; **12,092,756 bytes**, TSV, 14,107 rows (13,368 `ara`, 679 `per`, rest other).
  The file name carries the release date: when a new release is published the URL changes
  (`adapter.METADATA_URL`; the adapter accepts `metadata_url=` and an old URL answering 404 makes the index
  `unavailable`). Bump the constant per release (the repo has no stable alias; the GitHub API would be needed to
  list the folder).
- Columns: `version_uri, language, subcorpus, uncorrected_OCR, date, author_ar, author_lat, book, title_ar,
  title_lat, ed_info, id, status, tok_length, char_length, local_path, tags, author_from_uri, ...`. Multi-valued
  cells use ` :: `. `status` is `pri` (primary version) or `sec`.
- `local_path` maps a version URI to its file: `data/{author}/{book}/{version}` plus an extension only for some
  texts (`.mARkdown`, `.inProgress`), e.g. `0310Tabari.Tarikh.Shamela0009783BK1-ara1.mARkdown`. The adapter
  uses `local_path` verbatim, so extensions are always right.
- Indexed: `language == ara`, `uncorrected_OCR != True`; one **representative per `book`** appears in search
  (primary version first, then longest); every indexed version stays a valid key for work/units/book_file.
  Search is FTS5 over normalised title (Arabic + transliterated) and author (Arabic + transliterated + book URI),
  prefix-matched, bm25 title-weighted, 20 per page. Normalisation: NFKD with combining marks dropped (harakat,
  Latin diacritics), alef forms to bare alef, ta marbuta to ha, alef maqsura to ya, tatweel removed, leading `ال`
  of words of 5+ letters removed, typed `ʿ` becomes `c` (OpenITI's ayn). Build in a background thread at BACKGROUND
  priority, atomic swap, rebuilt after `OPENITI_CATALOG_MAX_AGE_S`; until built, calls raise `catalog_building`.
  Index file `{sources_dir}/openiti_catalog.sqlite`; with no `data_dir` the index lives in memory.
- **latest** (added 2026-12-23, so the source shows on Discover): no request; a browse list from the index. The
  release metadata records no date of addition or version date (`date` is the author's death year AH, which
  also leads every version URI), so "latest" is the latest authors first: death year descending, then version URI
  (the corpus's own order); one version per book, the one search shows; no covers (search has none).
  `LATEST_ROW_LIMIT` per page up to `LATEST_MAX_PAGE`; `catalog_building` until the index exists. No index change.

## 5. Text format and EPUB conversion
mARkdown: header `######OpenITI#`, `#META# key :: value` lines, `#META#Header#End#`; `### |`, `### ||` headings
(`### |PARATEXT|` and page-number headings such as `[ص: 85]` ignored); paragraphs start `# `, `~~` continues one;
inline `PageV01P001`, `ms123`, `%` (poetry), `$TAG$`/`@TAG@` removed. Texts without headings (diwans) become one
section. Output: EPUB 3, `mimetype` stored first, `container.xml`, OPF with `dir="rtl"`, `xml:lang="ar"`, spine
`page-progression-direction="rtl"`, nav, `dc:rights` CC BY-NC-SA 4.0; every text node HTML-escaped. XHTML files
are cut at headings once 20k characters are in the file (and at paragraphs after 150k), so a book with thousands of
tiny sections stays a few dozen spine items; every heading remains in the contents. Header block dropped.
A body that is not mARkdown (no magic, NUL bytes, HTML error page) is `unavailable`.

## 6. Licence
OpenITI releases are published under **CC BY-NC-SA 4.0** (`https://kitab-project.org/docs/openITI`, FAQ "What
license is used?", and the Zenodo records of `doi:10.5281/zenodo.3082463`, rights "cc-by-nc-sa-4.0", read
2026-12-20). The RELEASE repo has no LICENSE file (raw `LICENSE`/`LICENSE.md` answer 404) and its README states
no licence; the KITAB page is the authority. Non-commercial, attribution, share-alike: fine for a private household
library; the EPUB carries attribution in `dc:rights` and the source attribution string names OpenITI/KITAB.
Do not redistribute converted files commercially.

## 7. Fixture provenance (`tests/fixtures/sources/openiti/`)
- `metadata_sample.tsv`: header plus 8 real rows of the 2025-1-9 TSV, captured 2026-12-20 with curl from
  `https://raw.githubusercontent.com/OpenITI/RELEASE/v2025.1.9/metadata/OpenITI_metadata_2025-1-9.tsv` (6 Arabic
  rows over 4 books, 1 Persian, 1 OCR row to prove they are skipped).
- `MajlisFiFadlYawmCarafa.mARkdown`: the whole real text (8,492 bytes, 13 `### |` sections, page markers,
  milestones, `~~` continuations), from `.../data/0378IbnIsmacilWarraq/0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa/
  0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa.Shamela0027097-ara1`, captured 2026-12-20.

## 8. Live bench numbers
Not run yet (cloud sandbox). Run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_openiti.py -s` on
the home server and paste index build time, search time and download+convert time here.

## 9. Downloads (phase 3)
Not decided here; the converted EPUB is derived from CC BY-NC-SA text, personal use only.
