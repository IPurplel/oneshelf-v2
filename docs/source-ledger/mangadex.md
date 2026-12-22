# MangaDex ledger

Written by P2a from the cloud container, which cannot reach any source. Everything that needs the live
site is marked **not verified** and is carried in section 8 for the home-server pass.

## 1. Identity and hosts
- Adapter id `mangadex`; homepage `https://mangadex.org`; official public API, no key needed for reads.
- Host classes (`settings/defaults.py` `MANGADEX_CLASSES`, charged to every class that matches a request):

| Class | Hosts | Used for |
|---|---|---|
| `api` | `api.mangadex.org` | search, work, feed |
| `athome` | `api.mangadex.org`, path prefix `/at-home/server/` | image-server descriptor (also charged to `api`) |
| `nodes` | `*.mangadex.network`, one bucket per host | page images |
| `uploads` | `uploads.mangadex.org` | covers |
| `report` | `api.mangadex.network`, BACKGROUND priority only | optional image reports (off by default) |

## 2. robots.txt per path
- **Not verified.** The cloud container received a bot-challenge HTML page for `api.mangadex.org/robots.txt`
  (stored as `tests/fixtures/sources/http/robots_challenge.html`). The RobotsGate treats a non-`text/plain`
  body as disallow, so on the home server an unreadable robots.txt blocks every MangaDex request until the
  owner decides (ARCHITECTURE O-5).
- Hosts still to be fetched on the home server: `api.mangadex.org`, `uploads.mangadex.org`, one
  `*.mangadex.network` node, `api.mangadex.network`. `tests/live/test_live_sources.py::test_robots_verdicts`
  prints the verdict for each path we request.
- Crawl-delay: unknown. If present the gate clamps the host's bucket to it (tested on the fake clock).

| Path pattern | Verdict | Capability |
|---|---|---|
| `/manga`, `/manga/{id}`, `/manga/{id}/feed` | not verified | search, work, catalogue |
| `/manga?order[latestUploadedChapter]=desc&hasAvailableChapters=true` (no title) | not verified (same `/manga` path as search) | latest (E43) |
| `/at-home/server/{chapter}` | not verified | pages |
| `/covers/...` on uploads | not verified | covers |
| node image paths | not verified | pages |
| `/report` on api.mangadex.network | not verified | reports (off by default) |

## 3. Limits and budgets
- Official limits: **not verified** (docs unreachable, O-4). The budgets below come from ARCHITECTURE section 7
  and the plan, not from a quoted official figure; they may only be lowered without a lead decision.
- Budgets: api 4/s burst 4 conc 3; athome 40/min burst 3 conc 2; nodes 8/s burst 8 conc 4 per host;
  uploads 8/s burst 8 conc 4; report 2/s burst 1 conc 1.
- 429 and 503 set a class cooldown from `Retry-After` (tested); retries use full-jitter backoff.
- Image reports (`report_images`) are **off by default**; the report rule is an open item, so nothing is
  sent to `api.mangadex.network` until the owner turns it on.

## 4. Required headers
- Sent: our honest User-Agent, `Accept`, and for images nothing else. No Referer is needed for the API.
- Never sent (P-10): browser User-Agent, Cookie, Sec-*, client hints.
- Whether the API requires any extra header: not verified (O-4).

## 5. Capabilities verified
All four capabilities below are implemented and tested against synthetic fixtures only. **Nothing was
opened live.**
- search: `/manga?title=...&includes[]=cover_art&includes[]=author&contentRating[]=...`, 20 per page.
- latest (E43): `/manga?limit=20&offset=...&includes[]=cover_art&includes[]=author&contentRating[]=` (all four)
  `&hasAvailableChapters=true&order[latestUploadedChapter]=desc`, 20 per page, `api` class, no language filter;
  `LatestService` filters per profile afterwards. Paging stops at `defaults.LATEST_MAX_PAGE`. Live behaviour of
  `latestUploadedChapter` ordering: not verified.
- work: `/manga/{id}`.
- catalogue (feed): `/manga/{id}/feed`, 500 per page, all four content ratings plus `includeExternalUrl=1`
  so the stored catalogue is complete and the filter is applied on read. Whether the feed honours or
  ignores `contentRating[]`: not verified (O-4).
- pages: `/at-home/server/{chapter}` descriptor (hash is the version), node image fetch, retry on another
  node when one fails, a changed hash becomes `not_found`.
- `availableTranslatedLanguage[]` any-of versus all-of semantics for several languages: not verified.
  `_SEND_MULTI_LANGUAGE_FILTER = True` in `mangadex.py` sends them; results are filtered locally either way.
  Flip the flag if the live API turns out to be all-of.

## 6. Fixture provenance
All files under `backend/tests/fixtures/sources/mangadex/` are **synthetic**, hand-written to the response
shape captured by v1 on 2026-09-18 (field names and nesting only; titles and ids are invented):
`search_p1.json`, `search_p3.json`, `latest_p1.json` (synthetic: one item of each of the four ratings, total 45), `work.json`, `feed_p1.json`, `feed_p2.json`, `feed_p3.json`,
`at-home_a.json`, `at-home_b.json`, `at-home_newhash.json`, `at-home_uploads.json`.
`http/robots_challenge.html` is the bot-challenge page received from the cloud container.

## 7. Live bench numbers
Filled in by P6 on the home server (`ONESHELF_LIVE=1 uv run pytest -m live tests/live`).

## 8. Open items
- **O-4** official limits, report rule, required headers, feed `contentRating[]` behaviour, language
  filter semantics. Decides: P2a on the home server, then lead for any budget change.
- **O-5** robots verdicts for the four hosts above; if unreadable the gate disallows and the lead asks the owner.
- Fixtures are synthetic; replace with redacted live captures after the first home-server run.
- Owner decision: enable `report_images` or keep it off.

## 9. Downloads (phase 3)

Allowed (O-16). Chapter images are fetched at BACKGROUND priority through `SourceHttp`, preemptible, within the `at-home`/`api` budgets above; stored as CBZ. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.

## Live check 2026-12-22 (home server, CT 108)
- `api.mangadex.org/robots.txt` (200 text/plain) has `Disallow: /at-home/`. The at-home endpoint is how chapter
  page URLs are obtained, so **MangaDex reading is absent** under the robots rule (search, covers, chapter lists
  work). Not worked around. `uploads.mangadex.org/robots.txt` is the 200 HTML app page (= no robots file).
- `includeExternalUrl=1` on `/manga/{id}/feed` returns only externally hosted chapters; the parameter is removed.

## 2026-12-22 — owner-approved robots exception for the official reader API

- `api.mangadex.org/robots.txt` (34 bytes): `User-agent: *` / `Disallow: /at-home/`. MangaDex's API docs (Acceptable Usage Policy, "2-limitations", "retrieving-chapter", read from the home network 2026-12-22) tell reader apps to call `GET /at-home/server/{chapterId}` for page links and to POST every volunteer-node image load to `api.mangadex.network/report`.
- The owner approved one exception on a decision card ("Approve the MangaDex reading exception in OneShelf's code?", 2026-12-22): `defaults.ROBOTS_OWNER_EXCEPTIONS` = `https://api.mangadex.org/at-home/server/`, `https://api.mangadex.network/report`. Every other path keeps the robots rule; an unreadable robots.txt still blocks.
- Image reports are now on (`registry.py`: `report_images=True`), closing O-4.
- Conditions we follow from the docs: credit MangaDex and the scanlation group; no ads or paid access; honour a group's removal request; about 5 req/s on the API (we use 4/s) and 40/min for at-home; honest User-Agent, no Via header; images proxied, not hotlinked; base URL used as returned and refreshed after a failure; no auth headers on image requests.
- Not read: mangadex.org/about/terms (JavaScript-only page; the site's robots.txt disallows /terms).
