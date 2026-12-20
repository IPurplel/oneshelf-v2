# WEBTOON ledger

Status: **P2-1 built 2026-12-19 for access `link` and `catalog` (offline, fixtures); `read` NOT built (O-11 = link-out). Home-server step 0 (V-1) not yet run.** Robots and terms were read from the cloud with
WebFetch (summaries and short quotes, not the exact files; the shell proxy refuses every WEBTOON host). P2-1
step 0 (V-1) re-fetches everything on the home server with the OneShelf UA and replaces this section's
"cloud" facts with the exact files. Owner decision **O-11**: decided link-out by default (provisional).

## 1. Identity and hosts
- Source id `webtoon`, module `backend/oneshelf/sources/webtoon.py`, homepage `https://www.webtoons.com/`.
  Operator: WEBTOON Entertainment / NAVER WEBTOON. Unrated source (O-8). Content type `comic`, reading
  direction `vertical`.
- Hosts (`defaults.WEBTOON_HOSTS`, plan §4.1): `www.webtoons.com` (series and viewer pages), `m.webtoons.com`
  (episode API, `/api/v1/webtoon/{titleNo}/episodes`), image CDN `webtoon-phinf.pstatic.net` and
  `swebtoon-phinf.pstatic.net` (assumed from v1, which allowed `*.pstatic.net`; **unverified** — the exact
  hosts in a viewer page are recorded in step 0; v2 uses exact hosts, never the wildcard).

| class | matches | budget |
|---|---|---|
| `site` | `www.webtoons.com` | 1 req / 3 s, burst 2, concurrency 2 (v1: 20/min) |
| `api` | `m.webtoons.com` path `/api/` | 0.5 req/s, burst 2, concurrency 1 |
| `m-site` | `m.webtoons.com` outside `/api/` (robots.txt, redirects) | 1/3 req/s, burst 2, concurrency 1 |
| `images` | the pstatic image hosts | 2 req/s, burst 4, concurrency 2 (one browser tab loads a whole episode at once) |

## 2. robots.txt per path
Cloud reading, 2026-12-19 (WebFetch of `https://www.webtoons.com/robots.txt` and `https://m.webtoons.com/robots.txt`).
`www.webtoons.com`, `User-agent: *`, as quoted by WebFetch:

```
Disallow: /challenge/report
Disallow: /*/creators/series
Disallow: /*/challenge/saveTitle
Disallow: /member/login
Disallow: /member/logout
Disallow: /*/favorite
Disallow: /*/account
Disallow: /*/settings/account
Disallow: /*/search
Disallow: /*/notice/detail?noticeNo=*&page=
Disallow: /*/notice/list?page=
Allow: /*/notice/list?page=1$
Allow: /*/notice/list?page=2$
Disallow: /*/*/*/list?title_no=*&page=1
```
Viewer pages are disallowed only for `Googlebot-Image` and `Scrapy`, not for `*`. No Crawl-delay, no Sitemap.
`m.webtoons.com`, `User-Agent: *`: `Disallow: /favorite`, `/member/login`, `/member/email-login`,
`/member/logout`. No Crawl-delay. Image hosts: **not fetched**.

| path pattern we request | capability | verdict (cloud) |
|---|---|---|
| `/{lang}/*/search…` | search | **disallowed** → search ABSENT |
| `/{lang}/{genre}/{slug}/list?title_no={n}` (no `page`) | work | allowed |
| `/{lang}/{genre}/{slug}/list?title_no={n}&page=1` | — | **disallowed** → never requested |
| `m.webtoons.com/api/v1/webtoon/{n}/episodes?pageSize=30&cursor={c}` | catalog (access ≥ `catalog`) | allowed |
| `/{lang}/{genre}/{slug}/{episode}/viewer?title_no={n}&episode_no={e}` | pages descriptor (access `read`) | allowed for `*` |
| image hosts `…pstatic.net/…` | pages, covers | not verified |

## 3. Limits and budgets
No published rate limit found. v1 used 20 requests/minute, concurrency 1, and recorded no complaint. Budgets
above stay at v1's HTML rate; the episode API is one request per 30 episodes.

## 4. Required headers
- Images: `Referer: https://www.webtoons.com/` — v1 recorded that the CDN answers 403 without it. This is the
  Referer a browser sends from the viewer page, so it describes the request honestly (ARCHITECTURE §7.2 item 5).
- API: `Accept: application/json`. HTML: `Accept: text/html`.
- Never sent: a browser UA, `Cookie`, `Sec-*`, client hints.

## 5. Terms of use (owner decision O-11)
`https://www.webtoons.com/en/terms` (WebFetch stored copy 2026-12-19):
- §6(b)(iii): users may not "engage in unauthorized “crawling,” “scraping,” or harvesting of content or
  personal information", or use other unauthorized automated means to compile information.
- §4(b): a limited licence to access and view Digital Content "solely for your personal, non-commercial use";
  §4(c) no copying or redistribution, no DRM circumvention.
Consequence: reading episodes inside OneShelf means fetching and caching their images, which the terms forbid.
Proposed levels (plan §2): `link` (default; one series page per pasted URL, "open on WEBTOON"), `catalog`
(+ episode list from the API, every episode external), `read` (+ images proxied). Recommendation: `link`.
Only free episodes a signed-out visitor can open are ever fetched; Fast Pass / Daily Pass / locked episodes are
`external` at every level; age-gated series answer "unavailable" (no login).

## 6. Capabilities verified
Nothing in v2 yet. v1 (2026-09-20, live): work (title, cover), catalogue (>300 episodes via the episode API in
reading order, season/episode numbering, v1 issues I-21/I-22), reader (images from `img._images@data-url`, no
browser needed). v1 had no runtime robots check.

## 6a. Fixture provenance
`backend/tests/fixtures/sources/webtoon/`: `list.html`, `viewer.html`, `episodes.json` copied unchanged from
`OneShelf-Adapters/adapters/official/oneshelf.webtoon/tests/fixtures/` (captures of Tower of God, 2026-09);
`list.html`, `viewer.html` (kept for a future `read`; unused now), `episodes.json` are v1 captures (2026-09). Synthetic,
hand-written files (not live captures): `episodes-2.json` (second page; episode 647 carries `isFree: false`, a
**guessed** locked marker), `episodes-3.json`, `episodes-empty.json`, and the three `robots-*.txt` (trimmed from
the cloud reading in section 2). Step 0 replaces the guesses with real captures.

## 6b. As built (P2-1)
- Work key `{lang}:{titleNo}`. `resolve_url` accepts `www.`/`m.webtoons.com` list and viewer URLs and remembers the
  pasted series path (in memory, bounded). Without a pasted URL `get_work` uses `/{lang}/episodeList?titleNo={n}`
  (v1's form; its redirect is **unverified**, V-1). `&page=` is never sent.
- `link`: one external `one_shot` unit "series", no request. `catalog`/`read`: episode API, cursor from
  `result.nextCursor` (first cursor `0`), all units `external`; robots-disallowed `/api/` falls back to the link unit.
- `read` behaves as `catalog` (`_READ_BUILT = False`); `page_descriptor`/`fetch_page` raise `capability`.
- Locked marker is provisional: `isFree == false` or a true `isLocked`/`locked`/`fastPass`/`dailyPass`/`paid`.

## 6c. Home-server checklist (V-1, step 0; run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_webtoon.py -s`)
0. Fetch exact robots.txt of `www.`, `m.webtoons.com` and the image hosts; replace section 2's cloud facts.
1. Verdicts for the five URLs the live test checks (series list, `&page=1`, search, episode API, viewer).
2. Series page via the pasted path and via `/{lang}/episodeList?titleNo=`: which works, what og/h1 it carries.
3. First two episode-API pages: confirm `result.nextCursor` is numeric and the first cursor `0` is accepted; record
   the field that marks Fast Pass / Daily Pass / locked episodes and fix `_locked` and `episodes-2.json`.
4. An age-gated series, signed out: record the response and fix the age-gate marker in `get_work`.
5. Cover host seen on a series page is in `WEBTOON_HOSTS`; the Referer need on covers.

## 7. Live bench numbers
At access `read`: **not applicable yet.** `read` is not built (owner decision O-11; `_READ_BUILT = False`), so S-1b, S-2 and S-6
have no WEBTOON numbers. `test_webtoon_read_is_not_built_so_it_has_no_page_numbers` fails the day `read` lands, as the
reminder to copy the Tapas speed tests. Link/catalog timings (episode list over `api`, 0.5 req/s) are recorded here after V-1.

Home server (live): **not run yet** (the cloud environment cannot reach the host). Run the commands in `docs/source-ledger.md` "Phase-2 home-server session" and paste median/p95 here.
Command: `scripts/bench_open.py --source webtoon --url <series url>` (refuses unless the owner set `access=read`).

## 8. Open items
- **O-11** (owner): access level. **O-8** (owner): hidden sources per profile.
- **V-1** (P2-1 step 0): exact robots files incl. the image hosts; the episode-API field(s) that mark paid or
  locked episodes; the canonical work URL form; age-gate behaviour for a signed-out GET.

## 9. Downloads (phase 3)

Never (O-16, not an owner setting): the terms forbid offline readers and archives. `SourceInfo.downloads` is `never`; E47 skips every unit with `source_policy`. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.
