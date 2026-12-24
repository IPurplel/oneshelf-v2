# Biodiversity Heritage Library ledger

**Not added.** The catalogue can be read without a key, but robots.txt disallows every file path on the site that
carries a book's pages, so there is no permitted way to read. No adapter, id, host class or defaults block exists.

## 1. Identity and hosts
- Proposed id `bhl`, https://www.biodiversitylibrary.org. Natural history books and journals.
- Only host read: `www.biodiversitylibrary.org`. No host class declared.

## 2. robots.txt per path
- Fetched 2026-12-24 with `curl`, User-Agent `OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)`:
  HTTP 200, `text/plain; charset=utf-8`, 241 lines, sha256 `1b5ad9d5d8b877660d791e63e8cd9c381fdb8568e155fbd38cc930e009c526c7`.
- Our token matches `*`. Its group, verbatim:

```text
User-agent: *
Disallow: /Search.aspx
Disallow: /search.aspx
Disallow: /Search
Disallow: /search
Disallow: /getapikey.aspx
Disallow: /api/httpquery.ashx
Disallow: /api/soap.asmx
Disallow: /api2/httpquery.ashx
Disallow: /api2/soap.asmx
Disallow: /Controls/
Disallow: /controls/
Disallow: /Services/
Disallow: /services/
Disallow: /Handlers/
Disallow: /handlers/
Disallow: /Openurl
Disallow: /openurl
Disallow: /Admin/
Disallow: /admin/
Disallow: /pdf1
Disallow: /pdf2
Disallow: /pdf3
Disallow: /pdf4
Disallow: /namedetail
Disallow: /NameDetail
Disallow: /download
Disallow: /Download
Disallow: /pagethumb
Disallow: /Pagethumb
Disallow: /pageimage
Disallow: /Pageimage
Disallow: /pageocr
Disallow: /Pageocr
Disallow: /pagesummary
Disallow: /Pagesummary
Disallow: /pagetext
Disallow: /Pagetext
Disallow: /itempdf
Disallow: /Itempdf
Disallow: /itemtext
Disallow: /Itemtext
Disallow: /itemimages
Disallow: /Itemimages
Disallow: /Title
Disallow: /title
Disallow: /partpdf
Disallow: /Partpdf
Disallow: /Risdownload
Disallow: /risdownload
Disallow: /Bibtexdownload
Disallow: /bibtexdownload
```

- The same file has a Cloudflare managed block: `Content-Signal: search=yes,ai-train=no,use=reference` for `*`, and
  `Disallow: /` for a list of AI crawlers and agents (among them `ClaudeBot`, `anthropic-ai`, `Claude-Web`,
  `FireCrawl`). None of those names is OneShelf's. Agents working on this repository should not crawl this host.

| Path | Verdict for `*` | Would give |
|---|---|---|
| `/oai` (OAI-PMH) | allowed | catalogue records |
| `/data/TSV/` (exports) | allowed | catalogue files |
| `/pageimage`, `/pagethumb` | disallowed | page images, covers: ABSENT |
| `/itempdf`, `/pdf1`-`/pdf4`, `/partpdf`, `/download` | disallowed | PDF: ABSENT |
| `/itemimages`, `/itemtext`, `/pagetext`, `/pageocr` | disallowed | scans, text: ABSENT |
| `/search`, `/Title` | disallowed | site search, title pages |

- No `Crawl-delay` for `*`.

## 3. Limits and budgets
- None read and none declared. This session made under 20 requests, several seconds apart.

## 4. Required headers
- None known.

## 5. Capabilities verified
- `GET /oai?verb=Identify`, `ListMetadataFormats` (`oai_dc`, `mods`), `ListSets` (`item` = volumes hosted by BHL) and
  `GetRecord` of `item/1000`: HTTP 200 XML, no key.
- `GET /data/TSV/` and `/data/TSV/hosted/`: open listings. `hosted/item.txt` is about 154 MB, `hosted/data.zip` about
  2.4 GB, dated 2026-12-01. No file was downloaded.
- Licence: `/copyright` and `/permissions` answered a Cloudflare JavaScript challenge, so the reuse terms were **not
  read** (we do not get past challenges). `/docs/api3.html` answered the same way. The record of `item/1000` says,
  verbatim: "Public domain. The BHL considers that this work is no longer under copyright protection."
- pages / book_file: not requested (disallowed).

## 6. Fixture provenance
- No fixtures.

## 7. Live bench numbers
- None.

## 8. Open items
- BHL's page scans are believed to be published also on the Internet Archive (`archive.org`) and in an AWS open data
  bucket (`bhl-open-data.s3.us-east-2.amazonaws.com`). **Neither was checked**: the hosts were outside this package's
  network list. If the owner wants BHL books, a new package could verify one of them (robots, terms, file layout) and
  build the index from the `/data/TSV/hosted/` exports, keeping only items whose rights say public domain or CC.
  Whether the existing Internet Archive source already reaches these volumes was not checked either.
