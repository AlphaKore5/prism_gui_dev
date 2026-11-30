# Find buyers — where more buyers can come from (research, 28-Nov-2026)

Asked by the owner: "check these keys' tool lists (treg.to, Monid, Exa) and research how we can find more
buyers from the internet with different keys, scrapers etc.; find others too."

Prices below are the ones the catalogs publish today (28-Nov-2026), per call or per result, in USD. Nothing here
was run live; what is unverified is marked.

## 1. The short answer

Today Find buyers has six channels (`prospector/buyers.py`): company list (Exa), tenders, hiring, news, funding,
asking online — mostly web searches that find *events*, then guess the company. The strongest new sources are the
ones where **the buyer has already declared demand or is visibly switching**, and most of them are a few cents a
call through the keys we already hold (Monid, Exa) or one more (treg):

| Rank | New channel | What it proves | Best source | Cost | India |
|---|---|---|---|---|---|
| 1 | **Importers of what you make** | They buy this product today, from abroad | Tendata via Monid (Trade Data) | $0.016–0.064 a result; row count free | Yes (verify with the free count) |
| 2 | **Government tenders, read directly** | A dated, budgeted requirement | GeM `bidplus.gem.gov.in/all-bids` + CPPP, scraped (Firecrawl) or an Apify parser | scrape cost only | Yes, India-only |
| 3 | **Switchers** (unhappy with a competitor) | They use a rival and complain | G2 / Capterra / Trustpilot / Google Maps reviews (Monid), Reddit + X (Monid/treg) | ~$0.0002–0.002 a call | Partial |
| 4 | **Competitor's audience** | They engage with a rival's posts | LinkedIn post reactions/comments (treg `linkedin/post.reactions`, `post.comments`) | from $0.00045 | Yes |
| 5 | **New companies** | Just incorporated — need everything | MCA company master data (data.gov.in, free bulk) | free | India-only |
| 6 | **Exa Websets** instead of plain Exa search | Every company checked against your criteria, then watched | Exa Websets + Monitors | $0.10/ACU + $5/1k searches; monitor $2/1k | Yes |
| 7 | **New tech adopters** | Just adopted a tool next to yours | PredictLeads `technologies.users` (treg) | $0.04 a result | Weak for SMBs |
| 8 | **Local businesses** | Exists, nearby, reachable | Google Maps via Litescrape (Monid) | $0.00015 a call | Yes |
| 9 | **Inbound from IndiaMART** | Asked *you* | IndiaMART Lead Manager Pull/Push API (the user's own seller account) | free | India-only |

My recommendation for the next build: **1, 2 and 3** (and switch LIST to Websets when the key allows). Reasons are in
§5.

## 2. What each catalog actually offers

### treg.to — 4,270 endpoints, 117 platforms, one key, pay per call (0% markup, $1 free)

The most buyer-focused of the three. It has a ready "lead signals" page (treg.to/leads-signals) whose recipe is
exactly ours: watch signals → read the thread → score companies → find decision makers.

Relevant tools (from treg.to/catalog/companies, /linkedin, /people):

- **Company search / lookalikes:** find companies by industry/size/tech (free–$0.34, auto-routed); similar to a seed
  company (free–$0.049); Lusha lookalikes from 5–100 seeds ($0.025 a result); Descovo plain-English company search
  ($0.02 a result); Openmart business search ($0.0089 a result).
- **Hiring:** indexed job search across companies ($0.000016–0.041); JobsPipe "new postings since last check"
  ($0.002–0.0039); headcount growth by department ($0.049).
- **Money and change:** latest funding rounds (free–$0.06); recent acquisitions (GetLeads, free); company news &
  signals ($0.01–0.04); website change history ($0.04).
- **Intent-ish:** TheirStack "company buying intents" ($0.06) — derived from job posts/tech, **definition not
  verified**; PredictLeads reverse tech lookup ($0.04 a result); Lusha website-visit ranking (own key only).
- **Social listening:** LinkedIn post search, post reactions, post comments, company posts, job search (from
  $0.00045); Reddit search (from $0.0002); X search (from $0.0001); Telegram channel posts; Facebook group posts;
  Meta ads library and LinkedIn ads (who is advertising = who has budget).
- **Registers:** Corpo API official business registers ($0.05) — EU/UK-led, India **not confirmed**.

**Risk:** treg disclosed a production breach on 23-Oct-2026 (attacker went after stored API keys; users told to
rotate keys). Fine for a direct-mode test key; I would not put a pooled production key there yet.

### Monid — 4,282 tools, 110 providers (we already use it: news, Indeed, Reddit, HN, phones)

New and relevant beyond what `prospector/monid_sources.py` uses:

- **Trade Data (Tendata), 14 endpoints:** rank importers/exporters for a product query, HS-code mapping, trade
  trends; free row-count before paying. This is the single best "already buys this" source for an Indian
  manufacturer.
- **Maps & Places, 74 endpoints:** Google Maps search via Litescrape at $0.00015 a call; Google reviews (DataForSEO
  $0.0015). Their own tutorial: "local businesses that still have no website" — a ready SMB lead recipe.
- **Software Reviews / G2 / Capterra / GetApp / Trustpilot / Company Reviews:** who reviews a competitor, and what
  they complain about.
- **LinkedIn (77), Facebook (59: pages, groups, events, ads), Telegram (14), Threads, X via TikHub/EveryInfra.**
- **Jobs (57–81 endpoints):** LinkedIn job search via Apify HarvestAPI covers India. **Naukri is not in the
  catalog** (searched); it would need a Firecrawl scrape.
- **Events:** Eventbrite/Google Events only — weak for B2B. Trade-fair exhibitor lists (IMTEX, Plastindia, Elecrama…)
  live on the fairs' own sites and need a scrape.
- **Fuse, outbound.dev:** "find B2B companies from a sentence" — overlaps Exa; untested.

### Exa — we use search (company category) today

The dashboard needs your sign-in (dashboard.exa.ai sent me to auth.exa.ai), so this is from the public docs and
pricing page:

- **Search:** $4 / $7 / $12 per 1,000 (Lite / Auto / Deep). Contents $1 per 1,000 pages.
- **Websets:** a natural-language query → companies, **each one verified against criteria you write** ("Indian
  manufacturer, 20–500 staff, uses CNC machines"), plus **enrichments** (text/number/date/email/phone per company)
  and **Monitors** (re-run on a schedule, add only new matches). Priced $0.10 per compute unit + $5 per 1,000
  searches; email enrichment $0.02, phone $0.07; monitors $2 per 1,000. A `preview` endpoint shows the criteria it
  would use before paying.
- **Agent runs:** structured answers with a JSON schema; $0.012–1.00 a run by effort.

Websets is the better engine for our LIST channel: today we pull Exa company profiles and then make our own model
judge fit (Groq calls → the rate-limit waits you hit). Websets moves that fit check to Exa and adds the "watch for new
ones" part we planned (signal decay / daily refresh) for free in design terms.

## 3. Sources outside the three catalogs (India first)

| Source | What it is | Access | Notes |
|---|---|---|---|
| **GeM** (`bidplus.gem.gov.in/all-bids`, advance search) | Every central/state/PSU bid | Public pages; Apify actor "India Public Tender, GeM & CPPP eProcurement Parser" | Direct, dated demand. Our TENDER channel today *web-searches* for tenders; reading GeM itself is cleaner. |
| **CPPP** (`eprocure.gov.in`) + state portals (Gujarat nProcure) | Tenders outside GeM | Public pages | Same as above. |
| **MCA company master data** | Every Indian company: CIN, NIC industry code, state, incorporation date, capital, email | data.gov.in bulk catalog (free); MCA V3 portal per company (free); Probe42/FastKYC APIs (paid) | "Companies incorporated in Gujarat last month in NIC 25xx" = fresh buyers. Freshness of the data.gov.in file **not checked**. |
| **IndiaMART Lead Manager API** | The user's own enquiries and BuyLeads | Pull API / Push API from seller.indiamart.com | Not discovery of strangers — it is the user's own inbound. Our Inquiry add-on already reads IndiaMART mail; this is the clean API route. |
| **Volza** | 129,901 Indian importers, shipment records | Paid platform + Trade APIs (enterprise pricing) | Same idea as Tendata; dearer, more India depth. Use Tendata first. |
| **TradeIndia / ExportersIndia / Alibaba RFQ / go4WorldBusiness** | Posted buy requirements | Scrape (Alibaba.com is in Monid) | Explicit demand; quality varies, many traders. Untested. |

## 4. How this fits the code (CONTRIBUTING rules kept)

All of it lands in `prospector/` behind the same shape the existing channels use (`buyers.py` plans queries,
`monid_sources.py` / `buyers_list.py` fetch, the scorer judges, the controller shows cards). No add-on imports
another; no new shared file beyond the channel table.

| Channel (new key) | Fetcher | Card evidence |
|---|---|---|
| `importers` | `monid_sources.py` → Tendata rank-importers for the HS codes the offer reading names | "Imported 14 shipments of HS 8536 in 2026, $210k" |
| `tender` (upgrade) | new `tenders_in.py`: GeM/CPPP list pages via Firecrawl or the Apify actor | Bid no., buyer org, closing date, value |
| `switchers` | `monid_sources.py` → G2/Capterra/Trustpilot/Maps reviews of the competitors the offer reading names, + Reddit/X | The complaint, linked |
| `engagers` | treg `linkedin/post.reactions` + `post.comments` on competitor posts | "Commented on <rival>'s post" |
| `new_companies` | MCA master data file, filtered by NIC code + state + date | CIN, incorporation date |
| `list` (upgrade) | Exa Websets with criteria from `ideal_customer`, plus a Monitor | Criteria met, each with Exa's reason |

The pooled (credit) path needs a matching licence-server op for each, as before; direct mode works first.

## 5. Why these three first

- **Importers and tenders are proof of buying, not guesses.** The 22-Nov P0 run found tenders were the only strong
  declared demand; importers add the same strength for the Indian manufacturers we actually sell to, and they do
  not expire like tenders.
- **Switchers are cheap and high-intent** (pennies a call) and reuse the competitor names the offer reading already
  extracts.
- **They cut model calls.** Each brings structured rows, so the Groq scorer reads fewer, better candidates — fewer
  rate-limit waits than the web-search channels.

## 6. Not verified / open

- Tendata's India depth (run its free row-count on two real products first).
- TheirStack "buying intents" — what it is.
- data.gov.in MCA file freshness; whether MCA V3 allows automated reads.
- GeM's terms for automated reading of `bidplus` pages.
- Exa Websets on Indian SMBs (run `preview` with one real offer).
- treg after its October breach — use a test key only.
