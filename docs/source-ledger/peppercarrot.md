# Pepper&Carrot (`peppercarrot`) — source ledger

Adapter: `backend/oneshelf/sources/peppercarrot.py`. Kind `comic`, capability `pages`, LTR. Phase 2c (P2c-1).
Researched 2026-12-20 through Firecrawl (www.peppercarrot.com is not reachable with curl from the build sandbox;
home-server confirmation of rates and headers is still to do, see "Open").

## Licence and attribution
CC BY 4.0, David Revoy (and the translators credited on each episode page). SourceInfo.attribution:
"Pepper&Carrot by David Revoy — CC BY 4.0". Downloads default on (open licence).

## Hosts and robots
Single host `www.peppercarrot.com` for the listing, episode pages and images (no CDN; verified in the HTML).
robots.txt (fetched 2026-12-20; the AI-crawler list in the file is fully commented out):

```
User-agent: *
Disallow: /cache/
Disallow: /extras/temp/
Disallow: index-maintainance.html
```

| Path | Verdict | Use |
|---|---|---|
| `/{lang}/webcomics/peppercarrot.html` | allowed | episode listing |
| `/{lang}/webcomic/epNN_Slug.html` | allowed | episode page (page image URLs) |
| `/0_sources/epNN_Slug/low-res/{lang}_Pepper-and-Carrot_by-David-Revoy_ENNPMM.jpg` | allowed | page images and covers |
| `/cache/*` | **disallowed** | listing thumbnails live here: never fetched (covers use `/0_sources/`) |
| `/extras/temp/*` | disallowed | not used |

No `Crawl-delay`, no published rate limit. Our budgets (defaults block P2c-1): `site` 0.5 req/s burst 2
concurrency 2 (HTML, excludes `/0_sources/`); `images` 1 req/s burst 3 concurrency 2 (`/0_sources/`). Own choice,
modest for a small volunteer-hosted site.

## Machine-readable listing
None found. The cleanest data is the server-rendered listing page `/{lang}/webcomics/peppercarrot.html`:
`figure.thumbnail.translated|notranslation` with `figcaption a` (localised title, href) and
`span.caption-smaller` ("Published on YYYY-MM-DD."). Only `translated` figures are listed per language (Arabic:
8 of 39 episodes on 2026-12-20, English: 39). An untranslated episode page still answers 200 with English
(`en_…`) images and a notification; the adapter refuses it (`unavailable`) when the image language prefix differs
from the track language.

## Latest (2026-12-23)
`latest` returns the works themselves, one per track in `PEPPERCARROT_LANGS` order (Arabic first), on page 1
only, with the same fields as search (cover = the first episode's header). It reads the same listing page per track
as search (two requests, `INTERACTIVE` unless a ticket is passed); no new path, no new fixture.

## Pages
Episode page: `img.comicpage` (page 00, the title header) and plain `<img>` per page afterwards, all
`https://www.peppercarrot.com/0_sources/<slug>/low-res/<lang>_Pepper-and-Carrot_by-David-Revoy_E<NN>P<MM>.jpg`
(P00 header, P01…). Low-res web JPGs are used; `hi-res/` and `zip/` are never fetched. The adapter keeps only
`/0_sources/<this slug>/low-res/…jpg` paths and refuses every other path or host in `fetch_page` / `fetch_cover`.
Languages offered: `ar`, `en` (site menu has ~65 codes; others can be added to `PEPPERCARROT_LANGS` once their
file-name prefix is verified).

## Keys
Work `source_key` = language code. Unit `source_key` = `{lang}/{episode slug}` (e.g. `ar/ep07_The-Wish`).
`resolve_url` accepts `/{lang}/webcomic/epNN_….html` (also `__hd` / `__sbs` variants) and the listing page.

## Fixtures (`backend/tests/fixtures/sources/peppercarrot/`), captured 2026-12-20 via Firecrawl, trimmed
- `robots.txt` — https://www.peppercarrot.com/robots.txt (comment list omitted)
- `list-ar.html` — /ar/webcomics/peppercarrot.html (6 of the figures kept; Arabic text preserved)
- `list-en.html` — /en/webcomics/peppercarrot.html (3 figures)
- `episode-ar-ep07.html` — /ar/webcomic/ep07_The-Wish.html (title + page images)
- `episode-en-ep39.html` — /en/webcomic/ep39_The-Tavern.html (13 pages)
- `episode-ar-ep39-untranslated.html` — /ar/webcomic/ep39_The-Tavern.html (English fallback images)
Images in tests are `tests/fixtures/images/valid.jpg`.

## Open (home server)
Confirm response headers/limits live (`ONESHELF_LIVE=1 pytest -m live tests/live/test_live_peppercarrot.py`),
typical first-page time with `scripts/bench_open.py`, and the real image size of low-res pages vs `PAGE_MAX_BYTES`.
