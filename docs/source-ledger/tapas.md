# Tapas ledger

Status: **implemented offline (P2-2, 2026-12-19); home-server V-2 pending.** Robots and terms read from the cloud with
WebFetch (short quotes; robots from WebFetch's stored copy of 2026-12-19). P2-2 step 0 (V-2) re-fetches on the
home server. Owner decision **O-12** is decided (link-out, provisional, 2026-12-19). The `read` level is **built but disabled**
(`tapas._READ_BUILT = False`) until the owner chooses it: it is not advertised in `access_levels`, a stored `read` runs as
`catalog`, and `page_descriptor`/`fetch_page` make no request.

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
Offline (fixtures, `tests/unit/sources/test_tapas.py`, `tests/integration/test_tapas_api.py`); live: v1 only
(2026-09-20: work from `/info`, 721 episodes paginated oldest first, images from `img.content__img@data-src`).

| access level | capabilities | behaviour |
|---|---|---|
| `link` (default) | work, catalog | `get_work` from `/series/{key}/info`; `list_units` = one external unit (series page), no request |
| `catalog` | work, catalog | episode list via `/series/{key}/episodes?page=N&sort=OLDEST&max_limit=20`; every unit `external` |
| `read` (built, disabled: O-12) | work, catalog, pages | not offered while `_READ_BUILT` is False. When enabled: as `catalog`; free episodes `available`, images fetched; locked ones stay `external` |

`search` and `latest` are never offered (search robots-disallowed). If robots closes the episode list the first
page answers the link unit instead of an error (ARCHITECTURE 7.3). Locked episodes (any of `data-is-wait-or-pay`,
`data-is-wuf`, `data-is-wuf-plus`, `data-is-charging` = `true`) are remembered per process and `page_descriptor`
refuses them with `capability` without any request. Image URLs carry an expiring `__token__=exp=…`; the
descriptor stores only the stable path, and `fetch_page` re-reads the episode page (at the caller's priority)
when the cached signed URL is within 30 s of expiry or absent. Image fetches send `Referer` = the episode page.

## 6a. Fixture provenance
`backend/tests/fixtures/sources/tapas/`:
- `series-info.html`, `episode.html`, `episodes.json`: copied unchanged from
  `OneShelf-Adapters/adapters/official/oneshelf.tapas/tests/fixtures/` ("Groovy, Kinda", series 534, v1 capture
  2026-09; `episodes.json` holds 4 rows, ids 3477-3480).
- `episodes-locked.json`: **synthetic**, derived from `episodes.json` (2026-12-19) by setting
  `data-is-wait-or-pay`, `data-is-wuf`, `data-is-charging` to `true` on rows 3478, 3479, 3480. Replace with a real
  capture in V-2.
- `episodes-empty.json`: synthetic empty page (`body: ""`), the end-of-list answer.
- `robots-tapas.txt`: the cloud reading in section 2 (not the exact file; V-2 replaces it).
  `robots-disallow-episodes.txt`: synthetic.

## 7. Live bench numbers
Offline (MockTransport, fake clock, real governed stack; the network is free, so these are OUR overhead), `tests/integration/test_phase2_speed.py`, run with `-s`, 2026-12-19, 20 runs, p95:
- S-2 (RAM) E29+E30+E31 at `read`, adapter offline after warming: ~15-19 ms (target 150 ms); no upstream request, no disk read.
- S-6 (disk tier, RAM disabled): ~15-19 ms (target 400 ms); no upstream request.
- S-1b local half: cold first page ~30 ms of the 2.5 s budget; the episode HTML is fetched exactly once.

Home server (live): **not run yet** (the cloud environment cannot reach the host). Run the commands in `docs/source-ledger.md` "Phase-2 home-server session" and paste median/p95 here.
Command: `scripts/bench_open.py --source tapas --url https://tapas.io/series/534/info` (S-1b <= 2.5 s median; only at `read`).
Episode-list timings (P2-2) go here too.

## 7a. Home-server checklist (V-2, run by the lead/owner on the LAN)
1. `curl -A OneShelf https://tapas.io/robots.txt` and `https://us-a.tapas.io/robots.txt`: store both exact files;
   check `/series/*/info`, `/series/*/episodes`, `/episode/*` and the image paths stay allowed; note any Crawl-delay.
2. List the image hosts in one episode page (`img.content__img@data-src`); if any host other than `us-a.tapas.io`
   appears, add it to `TAPAS_HOSTS`/`TAPAS_CLASSES["images"]` through the lead.
3. One `/series/534/info`, the first two `/series/534/episodes?page=N` pages (Accept/X-Requested-With/Referer as
   above): confirm title/cover/description selectors and the JSON envelope (`data.body`); record timings.
4. On a series with wait-until-free episodes confirm the four lock flags; save a real locked row as a fixture.
5. Signed-out GET of a mature series: expected not reachable (`/mature` is robots-disallowed and never requested).
6. `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_tapas.py -s` (access `read` test only if the owner
   chose `read`); paste timings into section 7.

## 8. Open items
- **O-12** (owner): access level. **O-8** (owner).
- **V-2** (P2-2 step 0): exact robots of `tapas.io` and the CDN host(s); the lock flags still present; what a
  signed-out GET of a mature series returns.

## 9. Downloads (phase 3)

Never (O-16, not an owner setting): the terms forbid automated readers and archives. `SourceInfo.downloads` is `never`; E47 skips every unit with `source_policy`. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.
