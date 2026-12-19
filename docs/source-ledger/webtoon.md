# WEBTOON ledger

Status: **draft (phase-2 lead, 2026-12-19). Not implemented.** Robots and terms were read from the cloud with
WebFetch (summaries and short quotes, not the exact files; the shell proxy refuses every WEBTOON host). P2-1
step 0 (V-1) re-fetches everything on the home server with the OneShelf UA and replaces this section's
"cloud" facts with the exact files. Owner decision **O-11** (access level) is open.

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

## 6a. Fixture provenance (planned)
`backend/tests/fixtures/sources/webtoon/`: `list.html`, `viewer.html`, `episodes.json` copied unchanged from
`OneShelf-Adapters/adapters/official/oneshelf.webtoon/tests/fixtures/` (captures of Tower of God, 2026-09);
step-0 captures (one locked episode entry, robots files) added by P2-1 with dates.

## 7. Live bench numbers
P2-8: S-1b (only at access `read`), episode-list timings.

## 8. Open items
- **O-11** (owner): access level. **O-8** (owner): hidden sources per profile.
- **V-1** (P2-1 step 0): exact robots files incl. the image hosts; the episode-API field(s) that mark paid or
  locked episodes; the canonical work URL form; age-gate behaviour for a signed-out GET.
