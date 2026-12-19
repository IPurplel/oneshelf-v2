# Tapas ledger

Status: **draft (phase-2 lead, 2026-12-19). Not implemented.** Robots and terms read from the cloud with
WebFetch (short quotes; robots from WebFetch's stored copy of 2026-12-19). P2-2 step 0 (V-2) re-fetches on the
home server. Owner decision **O-12** (access level) is open.

## 1. Identity and hosts
- Source id `tapas`, module `backend/oneshelf/sources/tapas.py`, homepage `https://tapas.io/`. Operator: Tapas
  Entertainment. Unrated source (O-8). Content type `comic`, direction `vertical`.
- Hosts (`defaults.TAPAS_HOSTS`): `tapas.io` (series info, episode list XHR, episode pages), `us-a.tapas.io`
  (image CDN seen in v1's `episodes.json`; other CDN hosts **unverified**, recorded in step 0).

| class | matches | budget |
|---|---|---|
| `site` | `tapas.io` | 1 req / 3 s, burst 2, concurrency 2 (v1: 20/min) |
| `images` | `us-a.tapas.io` | 2 req/s, burst 4, concurrency 2 |

## 2. robots.txt per path
Cloud reading (WebFetch, `https://tapas.io/robots.txt`, stored copy 2026-12-19), `User-agent: *`:

```
Allow: /
Disallow: /mature
Disallow: /profile
Disallow: /dashboard
Disallow: /activities
Disallow: /rss/
Disallow: /*/disabled
Disallow: /series/*/disabled
Disallow: /account/
Disallow: /anon.*
Disallow: /search
Disallow: */subscribers
Disallow: */tippers
Disallow: */reading-list
```
Named search-engine bots get similar groups; `Googlebot-Image` and `Scrapy` are disallowed from `/episode/`.
One `Sitemap: https://tapas.io/sitemap.xml`. No Crawl-delay. CDN robots: **not fetched**.

| path pattern we request | capability | verdict (cloud) |
|---|---|---|
| `/search…` | search | **disallowed** → search ABSENT |
| `/mature…` | — | **disallowed** → mature series ABSENT (they also need an account) |
| `/series/{id}/info` | work | allowed |
| `/series/{id}/episodes?page={p}&sort=OLDEST&max_limit=20` | catalog (access ≥ `catalog`) | allowed |
| `/episode/{id}` | pages descriptor (access `read`) | allowed for `*` |
| `us-a.tapas.io/…` | pages, covers | not verified |

## 3. Limits and budgets
No published rate limit found; v1 used 20/min, concurrency 1, with no complaint recorded.

## 4. Required headers
- Episode list XHR: `Accept: application/json`, `X-Requested-With: XMLHttpRequest`, `Referer` = the series page
  (what the site's own page sends). Episode images: `Referer` = the episode page.
- Never sent: browser UA, `Cookie`, `Sec-*`, client hints.

## 5. Terms of use (owner decision O-12)
`https://help.tapas.io/hc/en-us/articles/115005545248-Terms-of-Service` (WebFetch stored copy 2026-12-16),
"General Use":
- item 4: "You agree not to use or launch any automated system, including without limitation, "robots,""
  "spiders," "offline readers," … (WebFetch's reading: aimed at faking pageviews, subscribers or likes);
- item 5: operators of public search engines may use spiders to copy content for search indexes, "but not
  caches or archives of such Content."
Consequence: an in-app reader that fetches and caches episode images is at odds with items 4–5. Levels as
WEBTOON; recommendation `link`. Episodes marked wait-or-pay / wait-until-free / charging (`data-is-wait-or-pay`,
`data-is-wuf`, `data-is-wuf-plus`, `data-is-charging` in v1's fixture) are `external` at every level and never
fetched; nothing touches coins, Ink or a login.

## 6. Capabilities verified
Nothing in v2 yet. v1 (2026-09-20, live): work from `/info`, catalogue (721 episodes paginated to completion,
oldest first), reader (images from `img.content__img@data-src`).

## 6a. Fixture provenance (planned)
`backend/tests/fixtures/sources/tapas/`: `series-info.html`, `episode.html`, `episodes.json` copied unchanged
from `OneShelf-Adapters/adapters/official/oneshelf.tapas/tests/fixtures/` ("Groovy, Kinda", series 534, 2026-09);
a locked-episode row and robots files added by P2-2 with dates.

## 7. Live bench numbers
P2-8: S-1b (only at access `read`), episode-list timings.

## 8. Open items
- **O-12** (owner): access level. **O-8** (owner).
- **V-2** (P2-2 step 0): exact robots of `tapas.io` and the CDN host(s); the lock flags still present; what a
  signed-out GET of a mature series returns.
