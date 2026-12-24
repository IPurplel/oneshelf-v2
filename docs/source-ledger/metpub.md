# MetPublications (Metropolitan Museum of Art) ledger

**Not added.** The host answers our client with a bot challenge, so neither its rules nor its pages can be read.

## 1. Identity and hosts

- Proposed source id `metpub`; homepage `https://www.metmuseum.org/met-publications`.
- Only host requested: `www.metmuseum.org`.

## 2. robots.txt per path

Fetched 2026-12-24 (cloud, curl) with `User-Agent: OneShelf/2 (self-hosted reader;
https://github.com/IPurplel/oneshelf-v2)`.

| Request | Answer |
|---|---|
| `GET /robots.txt` | HTTP 429, `server: Vercel`, `x-vercel-mitigated: challenge`, HTML "Vercel Security Checkpoint" |
| `GET /met-publications` | HTTP 429, the same checkpoint page (25,207 bytes) |
| `GET /robots.txt`, again after 90 seconds | the same |

The robots file was never received, so there is no verdict for any path. The listing request was sent in the same
command as the first robots request, before its answer had been read. Nothing else was requested.

The checkpoint asks the client to run JavaScript to prove it is a browser. Passing it would mean a headless browser,
a browser User-Agent or solving its token, all forbidden (CLAUDE.md "Sources and network", P-10). No other route
(proxy or scraping service, mirror, stored copy) was tried.

## 3. to 7. Limits, headers, capabilities, fixtures, bench

None: terms of use not read, nothing verified, no fixtures, no adapter.

## 8. Open items

- Owner: the source stays out unless the Met offers a way for automated clients (for example written permission with
  an allowed path), or the challenge is gone from a later, honest request from the home server. Either way, robots.txt
  and the MetPublications terms must be read and recorded here before any code.
