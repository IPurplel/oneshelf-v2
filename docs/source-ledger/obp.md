# Open Book Publishers (`obp`) — not added

Checked 2026-12-24 (cloud, curl, User-Agent `OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)`).
No adapter, host class, defaults block or fixtures exist.

## Why
1. **`www.openbookpublishers.com` answers automated clients with a bot challenge.** `GET /robots.txt`, twice, about
   a minute apart: HTTP/2 429, `content-type: text/html; charset=utf-8`, `server: Vercel`,
   `x-vercel-mitigated: challenge`, page "Vercel Security Checkpoint" / "We're verifying your browser". No robots
   file was served, and the licence/terms page was not requested. Passing the challenge needs a browser running its
   script, which P-10 forbids. Not attempted.
2. **The book files are on another host**, `books.openbookpublishers.com`, which the build machine was not allowed
   to reach (never requested, so its robots.txt is unread).

## Thoth API (`api.thoth.pub`)
`/robots.txt` answers 404 (no rules). A few GraphQL queries to `/graphql`; publisher id
`85fd969a-a16c-480b-b641-cb9adf979c3b`. Active monographs, edited books and textbooks: 503, all with a Creative
Commons licence (BY 4.0 201, BY-NC 4.0 202, BY-NC-ND 79 across versions, others 21).

| File location (books with a URL there) | PDF | EPUB |
|---|---|---|
| `books.openbookpublishers.com` | 503 | 418 |
| `www.openbookpublishers.com` | 1 | 1 |
| `library.oapen.org` | 499 | 0 |

Thoth also lists PDFs on `archive.org`, `zenodo.org`, `thoth-arch.lib.cam.ac.uk` and `repository.lboro.ac.uk`.
These were not requested.

## Scholarly books
Academic sites are ruled out since 2026-12-24 (`docs/source-ledger.md` "What belongs"), so this one stays out.

## Overlap with OAPEN (removed on 2026-12-24)
Thoth gives an OAPEN location for 499 of the 503 books, so their PDFs should already be reachable through the
`oapen` source (not checked against a harvested index). What a separate source would add is the EPUBs (418 books),
which are on `books.openbookpublishers.com`, and possibly titles not yet in OAPEN.

## Revisit
Only if the owner allows `books.openbookpublishers.com`, its robots.txt and the publisher's terms (readable
without a challenge) permit these downloads, and the catalogue comes from Thoth alone, with no request to `www`.
