# Let's Read ledger

Status: **not built (P2f-4, 2026-12-23): gate. robots.txt, terms and the API could not be read from the build
session, and no catalogue listing endpoint is known.** `sources/letsread.py` is still the P2f-0 stub.

## 1. Identity and hosts
- Source id `letsread`, homepage `https://www.letsreadasia.org/`. Operator: The Asia Foundation.

## 2. robots.txt per path
| host | verdict from this build session |
|---|---|
| `letsreadasia.org` | NOT read: cloud proxy rejected the connection; Firecrawl fetch refused by auto mode |
| `www.letsreadasia.org` | NOT read: same |
| `storage.googleapis.com` | 404 `NoSuchBucket` (curl, 2026-12-23): no rules published |

The round-5 research (`research/round5/arabic-kids-comics.md`, not re-verified) says: no robots file; `www`
answers `/robots.txt` with a "Page Not Found" HTML page; the bare host redirects `/robots.txt` to `www`.
If so, `RobotsGate` treats the bare origin as disallow-all (cross-origin redirect), so only
`https://www.letsreadasia.org/` URLs could be used.

## 3. Terms (from the same research, not re-verified)
"Access to the storybooks on the Platform is free and does not require registration or login." No clause on
automated access and no numeric rate limit found. Uploads get CC BY 4.0 unless a different licence is stated.

## 4. Endpoints (from the same research, not re-verified; no response was recorded)
- `/api/v5/book/preview/language/{languageId}/book/{masterBookId}`: pages, `epubUrl`, `pdfUrl`, `license`.
- `/api/language/by_type`, `/api/home/query`, `/api/tag/total-books-and-tags`.
- The catalogue listing/search endpoint is **not identified**. Without it there is no `search` capability.

## 5. Fixture provenance
None. No fixtures were recorded or invented.

## 6. To build it
From a network that can reach the host: read robots.txt for both hosts, find the listing endpoint the site's own
catalogue page calls, and save one listing, one language list and one book preview response under
`backend/tests/fixtures/sources/letsread/`, and confirm the host of `epubUrl`.
