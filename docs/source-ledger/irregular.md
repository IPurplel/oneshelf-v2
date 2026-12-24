# Irregular Webcomic! ledger

**Not added.** The site's HTML pages, the home page and the strip pages among them, answer our User-Agent with a
Cloudflare challenge. We do not get past challenges, and we do not rebuild what a blocked page would give from the
addresses that still answer. No adapter, id, host class or defaults block exists.

## 1. Identity and hosts
- Proposed id `irregular`, https://www.irregularwebcomic.net. A webcomic by David Morgan-Mar.
- Only host read: `www.irregularwebcomic.net`. No host class declared.

## 2. robots.txt per path
- Fetched 2026-12-24 with `curl`, User-Agent `OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)`:
  HTTP 200, `text/plain; charset=utf-8`, 2676 bytes, sha256 `3073d1e371afb3271c7666148766fedc5145f7d8440f7114062db79b7bd58add`.
- Our token matches `*`. Its group, verbatim:

```text
User-agent: *
Content-Signal: search=yes,ai-train=no,use=reference
Allow: /
```

- The same Cloudflare managed block has `Disallow: /` for a list of crawlers, `ClaudeBot`, `anthropic-ai` and
  `Claude-Web` among them. None of them is OneShelf's name. Agents working on this repository should not crawl
  this host.
- No `Crawl-delay` in the file as fetched (the work package expected 10 s). This session still waited over 10 s
  between page requests.

## 3. What answered
| Path | Answer on 2026-12-24 |
|---|---|
| `/robots.txt` | 200 |
| `/` | 403, `cf-mitigated: challenge` |
| `/1.html` (a strip page) | 403, `cf-mitigated: challenge` |
| `/rss.xml` | 200, `application/xml`, the newest strips by number (#3520 and before), no strip titles |
| `/comics/irreg0001.jpg` | 200, `image/jpeg` |

## 4. Licence
- The work package gives CC BY-NC-SA 4.0. **Not verified**: the licence is stated on the site's pages, which were
  not read, and nothing about it was seen in the answers above.

## 5. Capabilities verified
- None. Without the pages there is no permitted strip list with titles and dates, and no licence text to record.

## 6. Fixture provenance
- No fixtures.

## 7. Live bench numbers
- None.

## 8. Open items
- Owner: the images and the feed answer without a challenge, so an adapter could in principle number strips from
  the feed and load the image files directly. It was not built: the site has put its pages behind a bot check, and
  the licence could not be read. It can be looked at again if the challenge is lifted, or if the author agrees and
  confirms the licence.
