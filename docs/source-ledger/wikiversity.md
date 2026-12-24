# Wikiversity ledger (`arwikiversity`, `enwikiversity`)

Two thin members of the wiki family (`sources/wikisource/`). Everything not said here (capabilities, index
build, disks, resume, EPUB, the shared one-request-at-a-time lock) is as in `wikisource.md` sections 3 to 5 and 10.

## 1. Identity and hosts
| source id / export db | language, direction | export of 2026-12-01 (one part, compressed) | index built |
|---|---|---|---|
| `arwikiversity` | ar, rtl | `p1p33496`, 6,054,569 bytes | 2.1 MB, 695 works (622 listed), 826 pages |
| `enwikiversity` | en, ltr | `p1p333140`, 196,392,341 bytes | 154 MB, 7,947 works (7,835 listed), 46,409 pages |

Only host contacted: `dumps.wikimedia.org`, class `dumps` (0.2 req/s, burst 1, concurrency 1).
`ar.wikiversity.org` and `en.wikiversity.org` appear only in links shown to the reader.

## 2. robots.txt
`https://dumps.wikimedia.org/robots.txt`, read 2026-12-24 (cloud, curl), answered `HTTP/1.1 404 Not Found`:

    <html>
    <head><title>404 Not Found</title></head>
    <body>
    <center><h1>404 Not Found</h1></center>
    <hr><center>nginx/1.22.1</center>
    </body>
    </html>

No rules. Paths requested: `/other/mediawiki_content_current/<db>/`, then `<run>/xml/bzip2/SHA256SUMS` and the
part files named there.

## 3. Licence (read 2026-12-24)
Export readme (`/other/mediawiki_content_current/readme.html`): "This textual data is provided with a Creative
Commons Attribution-Share-Alike 4.0 License."

`/legal.html`: "Except as discussed below, all original textual content is licensed under the GNU Free
Documentation License (GFDL) and the Creative Commons Attribution-Share-Alike 4.0 License. Some text may be
available only under the Creative Commons license; see our Terms of Use for details. Text written by some authors
may be released under additional licenses or into the public domain." and "these dumps may contain some copyright
infringements which have not yet been noticed and removed. Your use of this material is AT YOUR OWN RISK."

Credit: `attribution`, `dc:rights`, `dc:source` and the EPUB's closing line. Images are not read.

## 4. What belongs
General learning resources (mathematics, science, engineering, languages, humanities); some pages are religious.
Mixed collection, judged by what it holds: it belongs.

## 5. Units and limits
- One work per main-namespace page without `/`, with its sub-pages, as Wikibooks. School, Portal, Topic and
  Collection namespaces (navigation) are not read. Sub-pages named `Sidebar` are left out of English books.
- `ARWIKIVERSITY_*`: 512 MiB free, 128 MiB export, 1 GiB XML. `ENWIKIVERSITY_*`: 3 GiB free, 1 GiB export,
  8 GiB XML (decompressed size not measured separately; all page text of the 2026-12 export is 879 MB).

## 6. Fixtures
`tests/fixtures/sources/wikisource/export_{ar,en}wikiversity.xml`: trimmed from the real exports of 2026-12-01
(downloaded 2026-12-24, SHA-256 checked against `SHA256SUMS`): a few pages, text cut short, contributor data
removed.

## 7. Checked on 2026-12-24, and known limits
Both real exports were indexed with the adapter (served from the downloaded files through `FakeSourceHttp`), and
searches and EPUBs were tried. The adapter's own download over the network was not run
(`tests/live/test_live_wikiversity.py`). Seen or expected from the family's rules:
- `<math>` is shown as one line of plain text (`wikisource/mathtext.py`: x², √(a), a⁄b), not as a drawn formula. Large
  matrices and diagrams are hard to read that way. Code blocks keep their lines and indentation.
- Text that a lesson pulls in through templates or `{{:Page}}` is not expanded, so courses built that way (for
  example the Osnabrück mathematics courses, as far as their markup goes) are likely thin.
- The attributes of `<inputbox>` show as text on some English course pages.
- Very large resources ("Motivation and emotion", about 3,000 EPUB sections, 15 MB) are cut at
  `WIKISOURCE_BOOK_MAX_SECTIONS` pages.

## 9. Downloads (phase 3)
Allowed: CC BY-SA 4.0.
