# Project Gutenberg ledger

Written by P2a from the cloud container. Only the robots fact below was observed; everything else is
implemented against fixtures.

## 1. Identity and hosts
- Adapter id `gutenberg`; homepage `https://www.gutenberg.org`; operator Project Gutenberg.
- One host class `gutenberg` on `www.gutenberg.org`: 0.5 req/s, burst 1, concurrency 2 (same rate; the second slot is reserved for VIEW/INTERACTIVE, so the weekly catalogue download cannot block a book open).
- `gutendex.com` is never used: its robots.txt disallows `/books/` (`http/robots_gutendex.txt`).

## 2. robots.txt per path
- `https://www.gutenberg.org/robots.txt`, fetched **2026-12-19**: `User-agent: *`, `Disallow: /ebooks/search`,
  and a Sitemap line. Stored as `tests/fixtures/sources/http/robots_gutenberg.txt`; only the Disallow
  directive is verified, the Sitemap URL in the fixture is a guess. Crawl-delay: none.
- HTTP status and content type of that fetch were not recorded.

| Path pattern | Verdict | Capability |
|---|---|---|
| `/cache/epub/feeds/pg_catalog.csv.gz` | allowed | catalogue index |
| `/ebooks/{n}.opds` | allowed | EPUB link lookup |
| `/ebooks/{n}.epub3.images`, `.images`, `.epub` | allowed | book file |
| `/ebooks/search...` | **disallowed** | not used; search is local (FTS5), so no capability is lost |

## 3. Limits and budgets
- Published rate limit: not read (O-6). Budget 0.5 req/s burst 1 conc 1 is deliberately conservative: the
  adapter makes one catalogue download per week (`GUTENBERG_CATALOG_MAX_AGE_S`) and one OPDS plus one EPUB
  request per book.

## 4. Required headers
- Honest User-Agent and `Accept` only. None of the P-10 headers are sent.

## 5. Capabilities verified
Implemented and tested on fixtures only; nothing opened live.
- search: local SQLite FTS5 index (`unicode61 remove_diacritics 2`, bm25), by title, author, number or URL,
  language filter, 20 per page.
- latest: served from the same local index (`ORDER BY num DESC`, 20 per page, up to `LATEST_MAX_PAGE`); no
  request is made. Before the index exists it answers `catalog_building` like search.
- catalogue: one `one_shot` unit per book.
- book file: OPDS entry parsed for the EPUB link (prefers `.epub3.images`, then `.images`, then any EPUB),
  streamed to disk with a size cap.
- The index is built in a background thread from `pg_catalog.csv.gz` and swapped in atomically; until then
  search answers `catalog_building` (retry after 30 s).

## 6. Fixture provenance
- `gutenberg/pg_catalog_sample.csv`: 22 hand-written rows (20 Text) in the real column layout, CRLF endings.
- `gutenberg/ebook-84.opds.xml`: copied from the v1 test fixtures (a capture of the Frankenstein OPDS entry).
- `http/robots_gutenberg.txt`: see section 2. `http/robots_gutendex.txt`: reconstructed from the known
  `/books/` Disallow.

## 7. Live bench numbers
Filled in by P6 on the home server: index build time and size, search latency, EPUB download time.

## 8. Open items
- **O-6** the robot-access policy page wording has not been read; quote it here on the home server.
- Replace the guessed Sitemap line in the robots fixture with the real file.
- First live index build: record size, row count and time (`tests/live/test_live_sources.py`).

## 9. Downloads (phase 3)

Allowed (O-16). The EPUB is public domain and is stored as the original file; fetched at BACKGROUND priority within the existing host-class budget. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.
