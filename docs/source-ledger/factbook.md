# The World Factbook (archive) ledger

## 1. Identity and hosts
- Source id `factbook`, "The World Factbook (archive) · كتاب حقائق العالم (أرشيف)", English, left-to-right.
- Data: https://github.com/factbook/factbook.json, one JSON file per country profile in a folder per region,
  named by GEC (former FIPS) codes, not ISO (`europe/gm.json` is Germany).
- One host: `codeload.github.com` (host class `codeload`). `github.com` and `raw.githubusercontent.com` URLs
  appear only as links to the source and as pasted URLs the adapter reads locally.
- **Frozen archive**: the README says the CIA closed The World Factbook in February 2026. No `latest` list; the
  work description and the EPUB's title page say the figures are not updated.
- Pinned commit `144d6977b2b01ac1cbd220de754c0a005616760b` (`FACTBOOK_REF`; `master` on 2026-12-23). The index
  records its commit: at the pinned commit it is never built twice (except by an owner's rebuild).

## 2. robots.txt per path
- `https://codeload.github.com/robots.txt`: 404 (no rules), as recorded for Standard Ebooks on 2026-12-23
  (`standardebooks.md`). Not re-read for this source: the build session's GitHub proxy answers that path with
  its own 403. The app's robots gate reads the real file before the first request.

| Path we request | Verdict | Capability |
|---|---|---|
| `/factbook/factbook.json/tar.gz/<commit>` | allowed (no robots.txt) | search, work, catalog, book_file |

## 3. Limits, licence and terms
- No published rate limit found. Our own budget: 0.2 req/s, burst 2, concurrency 2. One tarball per index
  build (2.7 MB; cap `FACTBOOK_TARBALL_MAX_BYTES` 32 MiB, all files unpacked 128 MiB, one profile 1 MiB). It is
  read as a stream; nothing is unpacked to disk.
- Repository licence, `LICENSE.md`: "CC0 1.0 Universal".
- `README.md`, verbatim: "The World Factbook [1][2] published by the Central Intelligence Agency (CIA)
  offers free country profiles in the public domain (that is, no copyright(s), no rights reserved, no license)."
- `README.md`, "License / Public Domain Dedication": "The datasets and scripts are dedicated to the public
  domain. Use as you please with no restrictions whatsoever."
- `README.md`, "Breaking News": "The End!  Believe it or not - on the order of the new US administration the CIA
  nuked / wiped out completely the World Factbook in Feb 2026". The README is the repository owner's word; the
  CIA page it links was not opened.

## 4. Required headers
- Honest OneShelf User-Agent only. No Referer, Cookie, `Sec-*` or client hints. No key or login.

## 5. Capabilities verified
- 2026-12-23, offline against the tarball of the pinned commit: 261 country profiles indexed, 261 EPUBs built
  (largest 35 KB) and opened with the reader's EPUB parser. The index is about 3 MB.
- search: country names (conventional short form and long form, accents optional) and the exact GEC code.
  Profiles with no usable short name use the long or union name; oceans, the world and `um` use a fixed English
  name.
- work / catalog: one work per profile, one unit. book_file: built on the server from the index, no request.
  Sections are chapters, fields are headings and paragraphs; markup inside values is reduced to text.
- No covers. No `latest`.

## 6. Fixture provenance (`backend/tests/fixtures/sources/factbook/`)
- `europe/gm.json`, `africa/iv.json`, `africa/ct.json`, `oceans/zh.json`, `europe/ee.json`: from the files of the
  same path at the pinned commit (tarball downloaded 2026-12-23), trimmed to a few sections and fields, long
  background text cut. CC0-1.0. Tests pack them into a tarball in memory.

## 7. Live bench numbers
- Not measured.

## 8. Open items
- Run a first index build on the home server (robots gate and the codeload download through the app).

## 9. Downloads (phase 3)
- Allowed: public domain.
