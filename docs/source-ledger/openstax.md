# OpenStax ledger: blocked, adapter not built

## 1. Identity and hosts
- Source id `openstax`, https://openstax.org/ (OpenStax, Rice University).
- `openstax.org`: catalogue JSON. `assets.openstax.org`: every PDF and cover in that catalogue.

## 2. robots.txt per path
Checked 2026-12-22 (cloud, Firecrawl).

- `https://openstax.org/robots.txt`: 200 `text/plain`. `User-agent: *` disallows `/accounts`, `/admin`, `/l/`,
  `/r/`, `/confirmation/`, `/adoption-confirmation`, `/general`, `/contents`, `/extras`, `/errata`, `/resources`,
  `/apps/archive`, `/apps/archive-preview`, `/apps/cms/api/spike`. No Crawl-delay.
- `https://assets.openstax.org/robots.txt`: **403** `application/xml`, body `<Code>AccessDenied</Code>` (seen again
  with the plain `basic` fetch, and during the round-4 research). The robots gate (`sources/robots.py`) treats
  401/403 as disallow-all. No path on this host was requested.
- Note: the first fetch of that robots.txt ran with Firecrawl's default proxy mode, which reported
  `proxyUsed: stealth` (not requested, still 403). Later calls set `proxy: basic`.

| Path | Verdict | Capability |
|---|---|---|
| `openstax.org/apps/cms/api/books?format=json` (redirects to `/apps/cms/api/v2/pages/30/`) | allowed | search, work, catalog |
| `assets.openstax.org/oscms-prodcms/media/documents/*.pdf` | **disallowed** (robots 403) | book_file: **ABSENT** |

## 3. Limits and budgets
No published limit looked for. The `OPENSTAX_CLASSES` budgets in `settings/defaults.py` are unused contract guesses.

## 4. Required headers
None beyond the honest User-Agent.

## 5. Capabilities verified
Catalogue read once: 111 books; `pdf_url` and `high_resolution_pdf_url` are filled for 107, all on
`assets.openstax.org`; no other PDF host appears. Nothing else was opened.

## 6. Fixture provenance
No fixtures: no adapter.

## 7. Live bench numbers
None.

## 8. Open items
- Without the PDFs the source cannot read books in OneShelf, so it was not built. Revisit if
  `assets.openstax.org/robots.txt` becomes readable (200 allowing the path, or 404) or OpenStax gives written
  permission and the owner records a decision.
