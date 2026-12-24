# BCcampus Open Textbooks (Pressbooks) ledger

**Not added (2026-12-24).** robots.txt allows us, but the site answers our honest client with a Cloudflare
anti-automation challenge (HTTP 403, `cf-mitigated: challenge`). Passing it would need a browser or challenge
solving, which CLAUDE.md "Sources and network" forbids (P-10). No adapter, stub, settings block or fixture exists.

## 1. Identity and hosts
- Proposed source id `bccampus`, `https://pressbooks.bccampus.ca` (BCcampus Pressbooks network). Only host requested.

## 2. robots.txt and responses
Fetched 2026-12-24 from the cloud build environment with `User-Agent: OneShelf/2 (self-hosted reader;
https://github.com/IPurplel/oneshelf-v2)`. `/robots.txt`: HTTP 200, `text/plain; charset=utf-8`. Our token
`OneShelf` has no group of its own, so `*` applies: `Allow: /`, no Crawl-delay. Exact file:

```text
# As a condition of accessing this website, you agree to abide by the following
# content signals:

# (a)  If a Content-Signal = yes, you may collect content for the corresponding
#      use.
# (b)  If a Content-Signal = no, you may not collect content for the
#      corresponding use.
# (c)  If the website operator does not include a Content-Signal for a
#      corresponding use, the website operator neither grants nor restricts
#      permission via Content-Signal with respect to the corresponding use.

# The content signals and their meanings are:

# search:   building a search index and providing search results (e.g., returning
#           hyperlinks and short excerpts from your website's contents). Search does not
#           include providing AI-generated search summaries.
# ai-input: inputting content into one or more AI models (e.g., retrieval
#           augmented generation, grounding, or other real-time taking of content for
#           generative AI search answers).
# ai-train: training or fine-tuning AI models.
# use:      how AI systems may consume the content (immediate, reference, or full).

# ANY RESTRICTIONS EXPRESSED VIA CONTENT SIGNALS ARE EXPRESS RESERVATIONS OF
# RIGHTS UNDER ARTICLE 4 OF THE EUROPEAN UNION DIRECTIVE 2019/790 ON COPYRIGHT
# AND RELATED RIGHTS IN THE DIGITAL SINGLE MARKET.

# BEGIN Cloudflare Managed content


User-agent: *
Content-Signal: search=yes,ai-train=no,use=reference
Allow: /

# Training crawlers
User-agent: Amazonbot
Disallow: /

User-agent: Applebot-Extended
Disallow: /

User-agent: Bytespider
Disallow: /

User-agent: CCBot
Disallow: /

User-agent: ClaudeBot
Disallow: /

User-agent: Diffbot
Disallow: /

User-agent: Google-Extended
Disallow: /

User-agent: GPTBot
Disallow: /

User-agent: omgili
Disallow: /

User-agent: anthropic-ai
Disallow: /

User-agent: Claude-Web
Disallow: /

User-agent: cohere-ai
Disallow: /

User-agent: MistralAI-Training
Disallow: /

User-agent: meta-externalagent
Disallow: /

User-agent: GoogleOther
Disallow: /

User-agent: Baiduspider
Disallow: /

User-agent: PetalBot
Disallow: /

User-agent: AwarioSmartBot
User-agent: AwarioRssBot
Disallow: /

User-agent: Google-CloudVertexBot
Disallow: /

User-agent: QualifiedBot
Disallow: /

User-agent: Cotoyogi
Disallow: /

User-agent: ICC-Crawler
Disallow: /

User-agent: atlassian-bot
Disallow: /

User-agent: FishBot
Disallow: /

User-agent: BorderxBot
Disallow: /

User-agent: NavuBot
Disallow: /

User-agent: SemrushBot-SWA
Disallow: /

User-agent: WARDBot
Disallow: /

User-agent: magpie-crawler
Disallow: /

User-agent: KimiBot
Disallow: /

User-agent: CitibotSiteCrawler
Disallow: /

# END Cloudflare Managed Content
```

| Path | Result | Capability that needs it |
|---|---|---|
| `/robots.txt` | 200 | none |
| `/` | 403, Cloudflare challenge page ("Just a moment...") | work pages, licence notices |
| `/wp-json/` | 403, challenge | API discovery |
| `/wp-json/pressbooks/v2/books?per_page=3` | 403, challenge | search, work, catalog, latest |

Book exports (`/<book>/open/download?type=epub`) were not requested: without the book list and the per-book
licence there is nothing to offer.

## 3. Terms and licence
**Not read.** The site's pages are behind the challenge, so no terms or licence text was obtained and nothing is
claimed about either.

## 4. What was not tried
No browser user agent, headless browser, other transport, proxy, mirror or third-party fetch service.

## 5. Open items
- A challenge can depend on the client's network. The owner may check from the home server with a plain request and
  the honest User-Agent: `curl -sS -o /dev/null -w '%{http_code}\n' -A '<our UA>'
  'https://pressbooks.bccampus.ca/wp-json/pressbooks/v2/books?per_page=1'`. A 200 there would not by itself make
  the source buildable: terms, per-book licences and fixtures are still owed. A 403 settles it.
- Or BCcampus offers an official feed or permits our client.
