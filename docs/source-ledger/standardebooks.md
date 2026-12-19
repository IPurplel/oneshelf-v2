# Standard Ebooks ledger

Status: **draft (phase-2 lead, 2026-12-19). Not implemented.** Robots and policy pages read from the cloud with
WebFetch (robots from its stored copy of 2026-12-19). P2-5 step 0 (V-5) re-fetches on the home server and
captures the HTML fixtures. Owner decision **O-14** (website instead of the members-only feed) is open.

## 1. Identity and hosts
- Source id `standardebooks`, module `backend/oneshelf/sources/standardebooks.py`, homepage
  `https://standardebooks.org/`. Operator: Standard Ebooks L3C (volunteer project). Unrated. Content type
  `book`, language `en`. Editions are CC0 public domain.
- Host (`defaults.STANDARDEBOOKS_HOSTS`): `standardebooks.org` only.

| class | matches | budget |
|---|---|---|
| `site` | `standardebooks.org` except `/images/` | 0.5 req/s, burst 2, concurrency 2 |
| `images` | path `/images/` (covers) | 2 req/s, burst 4, concurrency 2 |

## 2. robots.txt per path
`https://standardebooks.org/robots.txt` (WebFetch stored copy 2026-12-19): `User-agent: *` disallows only
`/honeypot` (commented as a trap for badly-behaved bots). A second group for SEO crawlers and some AI user
agents (SemrushBot, AhrefsBot, chatgpt-user, claude-user, claude-web, Perplexity-User, …) disallows
`/ebooks/*/downloads/*` and `/ebooks/*/text*`. Sitemap `https://standardebooks.org/sitemap`. No Crawl-delay.
OneShelf matches `*`.

| path pattern we request | capability | verdict (cloud) |
|---|---|---|
| `/ebooks?query={q}&page={p}&per-page=24` | search | allowed |
| `/ebooks/{author}/{title}` | work, catalog | allowed |
| `/ebooks/{author}/{title}/downloads/{file}.epub` | book_file | allowed for `*` (disallowed only for the SEO/AI group) |
| `/images/covers/…/cover@2x.jpg` | covers | allowed |
| `/feeds/opds…`, `/feeds/atom…` (except new releases) | — | not used: members-only (§5) |

## 3. Limits and budgets
No published rate limit for the website. One search = one page request; one book = one ebook page + one EPUB.

## 4. Required headers
`Accept: text/html` for pages, `application/epub+zip` for the file. Never a browser UA or `Cookie`.

## 5. Feed policy and terms (O-14)
- `https://standardebooks.org/feeds`: only the **New Releases** Atom/RSS feeds are free for everyone; the OPDS
  feed and the full Atom/RSS feeds need Patrons Circle membership (or producer / corporate-sponsor access);
  patrons sign in with their email and an empty password.
- `https://standardebooks.org/bulk-downloads`: "Access to our bulk downloads is a benefit of Patrons circle
  membership."
- Content produced by Standard Ebooks is CC0 (public-domain dedication). No statement about automated use of
  the website was found; the robots file singles out SEO/AI agents for the download paths, which leaves ordinary
  agents allowed.
- v1 searched `/feeds/opds/all?query=` (open then); that path is now members-only, so v2 uses the public website
  the way a visitor's browser does, one request per user action, and stores no credential (recommended answer
  to O-14). The free New Releases feed could feed a later "new on Standard Ebooks" row (phase 6 Discover).

## 6. Capabilities verified
Nothing in v2 yet. Cloud (WebFetch, 2026-12-19) of `/ebooks?query=sherlock`: result links
`/ebooks/{author-slug}/{title-slug}`, covers `/images/covers/{author}_{title}/{hash}/cover@2x.jpg`, a per-page
selector (12/24/48); the paging parameter could not be read (search results suggest `?page=N&per-page=48`).
v1's note: the website's download link "answers with a thank-you page instead of the book" — to be re-checked
(V-5).

## 6a. Fixture provenance (planned)
v1's OPDS fixtures are not usable for the website path. P2-5 captures `search.html`, `search-page2.html`,
`ebook.html`, the download response (or thank-you page) and robots in step 0; until then tests use synthetic
markup, marked as such here.

## 7. Live bench numbers
P2-8: S-8 (download time + first spine item), S-9 search.

## 8. Open items
- **O-14** (owner): website path instead of the members-only feed.
- **V-5** (P2-5 step 0): search paging parameters, the compatible-EPUB link and what a cookie-less GET of it
  returns; if a script, token or cookie is needed, `book_file` is absent and units are external.
