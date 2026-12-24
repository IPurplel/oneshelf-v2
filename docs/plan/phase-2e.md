# Phase 2e — OpenStax and حكايات ض (DADD)

Round 4 leftovers (`research/round4/SUMMARY.md` in project files). Both were held back only because a file host
answered `/robots.txt` with 401/403; since PR #11 `sources/robots.py` treats a 4xx answer (other than 429) as
"no rules published" (RFC 9309 2.3.1.3). Owner gave full authority for the project on 2026-12-22. Same rules as
phase 2d (`docs/plan/phase-2d.md` §0–§1: stubs, owned defaults blocks, file ownership), adapter contract in
`docs/plan/phase-2b.md` §0. Model: `sources/aco.py` (PDF book, one unit).

## Packages
- **P2e-1 openstax** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, PDF, English). Catalogue JSON
  `https://openstax.org/apps/cms/api/v2/pages/?type=books.Book&fields=…&limit=250&format=json`
  (check robots for each path you use: `/apps/cms/api/spike` is disallowed). PDF from the
  `high_resolution_pdf_url`/`pdf_url` on `assets.openstax.org` (prefer the smaller normal PDF; respect
  PDF_MAX_BYTES). Licence per book from the catalogue; list only CC-licensed, live books. Small catalogue (~110):
  cache it in memory with a TTL constant; search by title/subject over it. Update `docs/source-ledger/openstax.md`
  (now built) and its index row.
- **P2e-2 dadd** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, PDF, Arabic first; English where the story has it). Catalogue from
  `https://dadd-initiative.org/assets/js/stories1-data.js` and `stories2-data.js` (`window.DADD_STORIES_N = {…}`:
  parse the JSON after `=` as data, never execute). Work = a story; one unit per available language (ar, en)
  or one unit if only Arabic. PDFs and covers on `daddwebmedia.blob.core.windows.net`. Licence per story (CC BY-SA
  4.0 or BY-NC-SA 4.0) shown in attribution/work metadata. Search over the cached catalogue. New ledger
  `docs/source-ledger/dadd.md` and index row.
