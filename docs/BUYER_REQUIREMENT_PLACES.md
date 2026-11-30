# Where people post requirements — and how Find buyers can reach them (research, 28-Nov-2026)

The owner's question: "if I had to find buyers for a product on the whole internet — there are many places people
post requirements but don't get an answer — I want these to work." Prism itself is the test case. Research only;
nothing paid was run. Companion to `BUYER_SOURCES_RESEARCH.md` (the data providers).

## 1. What the research showed

1. **A general web search for "looking for X" finds sellers, not buyers.** Searching for BOQ software, WhatsApp
   automation and lead tools returned vendor pages, reels and ads, almost no buyer asks. This is why our current
   "Asked online" channel finds ~0 buyers (same result as the 22-Nov P0 run).
2. **The asks are real, but they live *inside* platforms**, and they are recent. Found in minutes, for Prism's own
   products:
   - Reddit r/StartUpIndia — "Looking for a free or budget-friendly WhatsApp automation tool…"
   - Reddit r/WhatsappBusinessAPI — "Handling 200–300 WhatsApp leads/day – looking for a fast chat-first WhatsApp API tool"
   - Reddit r/CRM — "CRM tools for WhatsApp marketing instead of email?"
   - LinkedIn — "Looking for recommendations for the best CRM for a real-estate firm"; "Made in India CRM solutions"
   - n8n community **Jobs** board — "Looking to hire an n8n expert to build a lead-management automation workflow"
     (1.5k views); "n8n freelancer to build WhatsApp automations for local service businesses"
3. **Answered fast or never.** The LinkedIn CRM ask already had a vendor reply with a link. The value is *speed and
   relevance*: see an ask within hours, reply with something specific. Asks with **0 replies after a day** are the
   "requirement nobody met" the owner described — reply count is a field we can read and rank on.

So Find buyers should stop *searching the web* for asks and instead **watch the places where asks are posted**,
read each new one, and rank by fit × freshness × (few replies).

## 2. The places, by kind

### A. Explicit requirement boards (the buyer says "I need…")

| Place | What gets posted | Can we read it? | India |
|---|---|---|---|
| **GeM / CPPP / state e-procurement** | Government bids with BOQ, value, closing date; CPPP also publishes **bid awards** | Public pages; CPPP status search has a captcha (respect it); Apify actors "India Tenders Scraper (CPPP, GeM, state)" read the public lists (awards not yet) | Yes |
| **TradeIndia buy leads, ExportersIndia buyers** | "Need 500 pressure sensors", product + country + date | List is public; **buyer contact is behind sign-in / paid plan** | Yes |
| **IndiaMART BuyLeads** | Same, larger | Only inside a paid seller account; the Lead Manager Pull/Push API delivers the seller's own leads | Yes |
| **Sulekha** | Local service requirements, verified by phone, sold to listed businesses | Only as a paying listed business; leads arrive by API/webhook/email on some plans | Yes |
| **Alibaba.com RFQ** | Global sourcing requests | Scrape (Alibaba is in Monid) | Partly |
| **Freelancer.com** | Projects: "WhatsApp chatbot", "lead list", "quantity takeoff", "PCB design" | **Official public API** (developers.freelancer.com), plus Apify/Anysite scrapers | Many Indian posters |
| **Upwork** | Same | RSS was **shut 20-Aug-2024**; official API needs Upwork's approval (not checked) | Many |
| **Tool-community job boards** (n8n, Make, Bubble, Webflow… most run Discourse) | "Hire someone to build lead/WhatsApp automation" | Discourse serves public `.json` for categories (e.g. `community.n8n.io/c/jobs/13`) — free, no scraping | Yes |
| Bark.com | Service requests | **Left India** (support ended 28 Feb) | No |

### B. Asks for recommendations (the buyer is choosing)

| Place | Can we read it? | Notes |
|---|---|---|
| **Reddit** (r/StartUpIndia, r/IndiaBusiness, r/smallbusiness, r/sales, r/coldemail, r/CRM, r/WhatsappBusinessAPI, r/estimators, r/construction) | Via Monid / treg / ScrapeCreators (1–2 credits a search); Reddit's own API needs approval for commercial use | Best signal-to-noise found. Reply count and age are in the data. |
| **LinkedIn posts** ("looking for recommendations…") | No official API; ScrapeCreators finds them through Google; HarvestAPI (Monid/treg) searches posts directly | High value, vendors pile in fast. |
| **Quora** | Search-indexed only, no API | Mostly old "what is the best…" questions; low intent. Skip. |
| **Facebook groups** (Indian SME, contractor, D2C founder groups) | Public groups only, via Monid/treg `group.posts`; private groups need membership | Rich in India, but hard to reach legitimately. |
| **Telegram public groups/channels** | Monid `telegram` tools | Many Indian business groups are public. |
| **WhatsApp groups / communities** | **No** — closed, and automated reading breaks WhatsApp's terms | Do not build. |
| **Hacker News "Ask HN", Indie Hackers, Product Hunt** | Free APIs | Global tech founders; weak for Indian SMBs. |

### C. Unhappy users of a competitor (switching)

| Place | Can we read it? |
|---|---|
| G2, Capterra, GetApp, Trustpilot reviews | Monid / treg |
| **Play Store / App Store reviews of competitor apps** (AiSensy, Wati, Interakt, Gallabox have apps) | Monid App Stores (57 endpoints) |
| Google Maps reviews (for local-service competitors) | Monid / DataForSEO |
| Reddit/X complaints ("AiSensy pricing", "Wati support") | Monid / treg |

### D. Hiring as a requirement (they are paying a person to do what you sell)

| Prism product | Job title that means "needs Prism" | Where |
|---|---|---|
| BOQ | Quantity surveyor, estimation engineer, billing engineer | LinkedIn Jobs (HarvestAPI via Monid), Indeed IN; **Naukri not in any catalog** — Firecrawl scrape |
| Leads & outreach | Lead-generation executive, telecaller, BDE, inside sales | Same, plus Apna / WorkIndia (blue-collar boards, scrape) |
| WhatsApp platform | WhatsApp marketing executive, CRM executive | Same |
| Email inquiry automation | Sales coordinator, inquiry/order desk | Same |

### E. People who *receive* requirements (Prism-specific)

For Prism's Email-inquiry and WhatsApp products, the buyer is **the seller drowning in enquiries**: every
manufacturer listed on IndiaMART / TradeIndia in a category, every business listed on Sulekha / JustDial. Their
listings are public, so a category page is a ready list of Prism buyers.

## 3. Prism as the test case — where each product's buyers ask

| Prism product | Strongest places |
|---|---|
| **WhatsApp platform** | Reddit WhatsApp/startup subs; Play Store reviews of AiSensy/Wati/Interakt; LinkedIn "WhatsApp API provider" asks; n8n/Make job boards; Freelancer "WhatsApp chatbot" projects |
| **Leads & outreach** | LinkedIn "lead gen tool" asks; r/sales, r/coldemail; companies hiring telecallers/BDEs; Freelancer "lead list / data scraping" projects |
| **BOQ** | Tender bidders (every CPWD/PWD/GeM works tender carries a BOQ; CPPP awards name the bidders); QS/estimator hiring; Freelancer/Upwork "quantity takeoff" projects (many from US contractors); civil-engineer LinkedIn/Facebook groups |
| **Email inquiries** | IndiaMART/TradeIndia sellers in high-enquiry categories; "sales coordinator" hiring |
| **STEP / Gerber / BOM** | Freelancer "PCB design / CAD" projects; PCB-fab and mechanical-design hiring |

## 4. What to build (proposal, nothing started)

1. **A "watched places" engine instead of one-off searches.** Each place is a small reader: Reddit (subreddit list
   + keywords), LinkedIn post search, Freelancer API, Discourse job boards, GeM/CPPP lists, competitor app/G2
   reviews. It runs on a schedule (Prism already has scheduled jobs), keeps what it has seen, and only shows **new**
   asks.
2. **Read every ask with the model once**: is it a buyer (not a seller or a tutorial)? what do they need? does it
   fit the offer? Keep the reason.
3. **Rank by fit × freshness × replies** ("2 h old, 0 replies" on top), and show the original post with a link.
4. **The action is a reply, not a cold email**: open the post, with a short draft answer written from the offer.
   Never auto-post: the user replies as themself (platform rules, and it works better).
5. Reuse what exists: offer reading, scorer, learning loop (`buyers_learn.py`), cards, Accept → People.

Order: Reddit + Freelancer + Discourse job boards first (free or pennies, public, clear terms), then LinkedIn
posts and competitor reviews, then GeM/CPPP.

## 5. Open / not verified

- Upwork API access terms; Reddit commercial-use terms through a reseller (Monid/treg) vs. Reddit's own rules.
- Whether CPPP award pages can be read without the captcha.
- TradeIndia/ExportersIndia paid plans: what a seller account unlocks, and the price.
- Volume: how many fitting asks a week each place gives for one real offer (needs a measured run).
