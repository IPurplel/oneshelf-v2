# WHO Eastern Mediterranean (EMRO) e-library ledger

**Status: not built (2026-12-24).** No book listing was found on an allowed host.

## 1. Identity and hosts
- Proposed source id `whoemro`. Research link: `https://www.emro.who.int/ar/e-library-ar`.
- `applications.emro.who.int`: file host, allowed by the cloud network settings.
- `www.emro.who.int`: the e-library pages, **not allowed** (agent proxy answered `CONNECT` with 403). No other route
  was tried.

## 2. robots.txt per path
- `https://applications.emro.who.int/robots.txt`, fetched 2026-12-24 with our User-Agent: **HTTP 404**, `text/html`
  (the server's "404 - File or directory not found" page). No rules published.
- `www.emro.who.int/robots.txt`: **not read** (host not allowed). The work package says it disallows `/api/` and
  `/cache/`; that is not verified here.

## 3. Limits and budgets
None declared; nothing was built.

## 4. Required headers
Not applicable. Only the honest `OneShelf/2` User-Agent was sent.

## 5. Capabilities verified
None. What was requested from `applications.emro.who.int` on 2026-12-24:

| Path | Result |
|---|---|
| `/` | 301 to `/Dashboards` |
| `/Dashboards` | 301 (adds a trailing slash; not followed) |
| `/docs/` | 403 (no directory listing) |
| `/sitemap.xml` | 404 |

A web search limited to that host found single PDF files under `/docs/`, not a catalogue of the Arabic books or their
licences. A hand-picked list of file links would not be a source (no titles, licence or updates from the publisher).

Licence: **not read**. The per-book statements (reported as mostly CC BY-NC-SA 3.0 IGO) and the site terms were not
opened, so nothing is quoted here.

## 6. Fixture provenance
No fixtures.

## 7. Live bench numbers
None.

## 8. Open items
- Owner: allow `www.emro.who.int` in the cloud environment's network settings; then read its robots.txt and terms,
  and check that the listing gives a licence for each book before building.
