# Source ledger

One ledger file per source in `docs/source-ledger/<source>.md`, written by the package that implements the
source (P2a: mangadex, gutenberg; P2b: 3asq, noorbook) and updated by P6 with the live bench numbers. A source
is not "done" until its ledger exists with the sections below filled in. This index is kept current by the
same package. CLAUDE.md "Sources and network" is the rulebook the ledgers record evidence for.

## Index

| Source | Ledger file | Robots verdict | Verified on |
|---|---|---|---|
| MangaDex | `source-ledger/mangadex.md` | not yet verified (O-5) | not yet verified |
| Project Gutenberg | `source-ledger/gutenberg.md` | partial: `/ebooks/search` disallowed, everything we use allowed | 2026-12-19 |
| 3asq (العاشق) | `source-ledger/3asq.md` | not yet verified (checklist in ledger section 8) | not yet verified |
| Noor Book (نور بوك) | `source-ledger/noorbook.md` | not yet verified (checklist in ledger section 8) | not yet verified |

"Robots verdict" is one of: `allowed` (every path we use), `partial` (some capability absent, listed in the
ledger), `blocked` (the source cannot be used). "Verified on" is the date the ledger's robots section was
fetched, in ISO form; a ledger older than the robots TTL policy of the owner is re-verified by P6.

## Template (copy into `source-ledger/<source>.md`)

```markdown
# <Source name> ledger

## 1. Identity and hosts
- Source id (adapter id), homepage, operator if known.
- Every host the adapter may contact (API, site, image/CDN, file host), each with its host class.

## 2. robots.txt per path
- For each host: the date fetched, the exact file (quoted or linked to the stored copy under the fixtures),
  the HTTP status and content type received, our User-Agent token matched (`OneShelf`, else `*`).
- A table: path pattern we request -> allowed or disallowed -> capability that needs it.
- Crawl-delay (value or none). A disallowed capability is recorded here as ABSENT, never worked around.

## 3. Limits and budgets
- The source's published rate limits (link, quote, date) and any observed 429/Retry-After behaviour.
- The host-class budgets declared in `settings/defaults.py` (rate, burst, concurrency, per_host) and why each
  is at or below the published limit.

## 4. Required headers
- Headers the source asks clients to send (honest User-Agent, Referer, Accept, X-Requested-With) and the
  ones we deliberately never send (P-10: browser UA, Cookie, Sec-*, client hints).

## 5. Capabilities verified
- For each capability (search, work, catalog, pages, book_file): what was opened, how many bytes/pages/rows,
  the date, and the fixture it produced. Say "not verified" for anything not opened.

## 6. Fixture provenance
- For every file under `backend/tests/fixtures/sources/<source>/`: where it came from (URL and date, or the
  v1 file it was ported from), what was redacted, and the licence/terms if any.

## 7. Live bench numbers
- Filled in by P6 on the home server: S-1/S-1a/S-6/S-7 medians and p95, HDD commit time, with the date.

## 8. Open items
- Owner decisions or checks still pending (ARCHITECTURE section 15 ids), each with who decides.
```
