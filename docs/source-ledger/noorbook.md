# Noor Book (نور بوك) ledger

Status as of 2026-12-25. The development environment's HTTPS proxy reached the site with the standard
OneShelf client. A live search for الليالي البيضاء returned 15 listings, the first work resolved to
الليالي البيضاء by فيودور دوستويفسكي, and the unit was external.
A 200 for robots.txt over WARP can still be followed by a 403 challenge on search. A dedicated WireGuard profile
is optional (README). Verify it with `bash deploy/noorbook-vpn.sh check`. It does not solve challenges.
The public PDF host still needs verification (O-10). Use `bash deploy/noorbook-warp.sh check` on the Docker
host to check the tunnel and search. An external link opens in the user's browser outside the server tunnel.

## 1. Identity and hosts
- Source id `noorbook`, module `backend/oneshelf/sources/noorbook.py`, homepage `https://www.noor-book.com/`.
  Display name used: "نور بوك · Noor Book" (the site's own Arabic name is to be confirmed in step 0; if it
  differs the lead updates it here and in DESIGN.md section 10). Unrated source (O-8).
- Allowlisted hosts: `www.noor-book.com` (`defaults.NOORBOOK_HOSTS`) plus the PDF file host if O-10 finds one.
  The adapter takes it as `NoorBookAdapter(file_hosts=(...,))`; without it `book_file` is absent, there is no
  `files` host class and every unit is `external`.
- Host classes: `site` (`www.noor-book.com` except `/publice/`; 0.5 req/s, burst 2, concurrency 2), `covers`
  (`/publice/`; 2 req/s, burst 4, concurrency 2), `files` (the file host only, 1 req / 5 s, concurrency 1).

## 2. robots.txt per path
2026-12-23 via the development proxy, HTTP 200, text/plain. The runtime always reads current rules.

| path pattern we request | capability | verdict |
|---|---|---|
| `/?search_for={q}` (and `&page={n}`, unverified) | search | allowed |
| `/كتاب-…-pdf`, `/en/ebook-…-pdf` | work, catalog | allowed |
| `/publice/…` | covers | allowed |
| the PDF link on a book page, and its host's robots | book_file | not verified |

No Crawl-delay observed. The site disallows paths including `/pdfs/`, `/download/` and `/book/internal_download/`. Fixtures: `tests/fixtures/sources/noorbook/robots-{allow-all,disallow-search,crawl-delay}.txt`
(synthetic). A robots.txt that is unreadable (challenge page, 403) disallows the whole host: stop and report.

## 3. Limits and budgets
No published limit. v1 used 30 requests/minute, concurrency 2; v2 declares the stricter `site` 0.5 req/s.

## 4. Required headers
Only `Accept: text/html` on pages. Never sent: browser UA, `Cookie`, `Sec-*`, client hints, any
csrf/crypto token. v1's `impersonate="chrome"`, ECH transport, Playwright reader and the
`read_book` / `read_modal_load_pages_from_to` flow are **not ported** (P-10).

## 5. Capabilities verified
Fixtures in `tests/unit/sources/test_noorbook.py`. See the live observations above.
- search: `div.book-restult` cards, `a.img-a@href` (percent-decoded path = `source_key`), `h3[itemprop=name]`,
  `[itemprop=author] [itemprop=name]`, `img[itemprop=image]@src` (`/publice/…`). A card whose link is
  `/book/review/{id}` (withdrawn for copyright, "غير متاح") is skipped. v1 read only one page; `next_page` is
  returned only when the page has a next link whose query says `page={n+1}`: the real pagination scheme is
  **unverified** (home-server item 4).
- work: JSON-LD `Book` (`name`, `author.name`, `inLanguage`, `image`), else `og:*`; description from
  `[itemprop=description]` else `og:description`. The page-count field (`numberOfPages`) has no slot in `WorkMeta`.
- catalog: exactly one `one_shot` unit. `available` only when a file host is configured **and** the book page
  links a `.pdf` on that host; otherwise `external` with the book page URL.
- book_file / fetch_book: provisional detection rule ("first `<a href>` to a `.pdf` path on a configured file
  host"). The real link pattern is unknown until O-10 is recorded. `fetch_book` downloads at most
  `PDF_MAX_BYTES` on the `files` class, deletes anything that does not start with `%PDF-`, answers
  `unavailable` ("not a PDF") and stops offering the book until the next `list_units`. Never retried.
- status: `("unavailable", "tls"|"connect")` after such a transport failure; nothing is sent while down; the next
  real request after 10 minutes re-checks.

## 6. Fixture provenance
Under `backend/tests/fixtures/sources/noorbook/`, copied unchanged from v1 on 2026-12-19:

| file | origin |
|---|---|
| `book.html` | `OneShelf-Adapters/adapters/official/oneshelf.noorbook/tests/fixtures/book.html` (synthetic in v1: placeholder `book_hash`, JSON-LD "White Nights") |
| `search.html` | `oneshelf/backend/plugins/official/oneshelf.noorbook/tests/fixtures/search.html` (a captured search page for "الليالي البيضاء", 3 cards; one is the withdrawn `/book/review/` kind) |
| `robots-*.txt` | written for these tests (synthetic) |

A book page with a download link is **built inline in the tests** (v1 never saw one); replace it with a real
page saved on the home server once O-10 is known.
Rights (v1 `rights.yaml`): `free_to_read`, `local_copy: reader_cache_only`, attribution required, no licence
for redistribution found, no terms page reviewed. Consequence: any PDF lives only in the evictable `books`
cache; **Noor Book is excluded from permanent downloads (phase 3)** unless the owner decides otherwise.

## 7. Live bench numbers
Filled in by P6 (`bench_open.py --source noorbook`, target S-7, only if O-10 makes the source readable).

## 8. Open items and home-server checklist (O-7, O-9, O-10)
Run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_arabic_sources.py -s` (add
`ONESHELF_NOORBOOK_FILE_HOST=<host>` once a file host is known) and record with date:
1. `https://www.noor-book.com/robots.txt` with the OneShelf UA over plain httpx: status, content type, **exact
   body**, `Crawl-delay`, and the verdict for each path in section 2. A disallowed path -> ARCHITECTURE 7.3
   fallback for it, tell the lead.
2. **O-7**: does a plain `SourceHttp` GET of the home page and of one book page succeed (plain TLS)? On failure
   record the class (`last_transport_error`: `tls` / `connect` / `timeout`). The adapter then reports
   `status() = ("unavailable", …)` and the lead takes O-7 to the owner. **No impersonation, no ECH, no browser
   is added by this package.**
3. **O-10**: on three book pages, is there a download link to a PDF that a plain GET reaches without CAPTCHA,
   login, cookies or a JavaScript-computed token, allowed by robots on the page and on the file host? Record the
   link markup (save the page as a fixture) and the file host. Found -> a lead PR adds the host to
   `NOORBOOK_HOSTS` / `NOORBOOK_CLASSES["files"]` (contract files) and the registry passes it as `file_hosts`;
   adjust `_download_link` to the real markup. Not found -> nothing changes: units stay `external`.
4. Search pagination: does a broad query show a next link, and what is its URL scheme?
5. A public PDF link downloaded with a plain request: first bytes `%PDF-`, size, time; render page 1 with P3b's
   renderer once merged.

## 9. Downloads (phase 3)

Off by default (O-16): v1 recorded rights `reader_cache_only`, so permanent copies need the owner's switch in Settings (E55 `source_downloads`). When on, PDFs are stored as the original file and fetched at BACKGROUND priority within the existing budget. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.

## Live check 2026-12-22
From the owner's network (three machines) `www.noor-book.com` was reset at TLS 7/7 times and plain
HTTP returned the Saudi IP authority block page (WireFilter). The owner reports it opens at other times. The
source fails fast (`unavailable`) and re-checks robots.txt after `ROBOTS_UNREACHABLE_RETRY_S`. No VPN/proxy.

## Live check 2026-12-29
From the home server, with the app's own client. Direct: the connection is reset before robots.txt. Over WARP and over a
dedicated WireGuard exit (NL): robots.txt answers 200, search and a book page answer 403 with `cf-mitigated: challenge`.
The challenge is not answered (P-10). The search screen says so and opens the same search in the reader's browser
(`SourceInfo.search_url`).
