# Buyer Radar — follow-up research from the test (28-Nov-2026)

Builds on `BUYER_RADAR_TEST_RESULTS.md`. The test raised four questions; this answers them. Research only (web
reading, ~20 Firecrawl credits), nothing built.

## 1. The most important finding: two buyers sit in every request

Data from the 40 Freelancer.com projects that fit Prism (`~/prism-test-logs/buyer_radar_test_28nov/`):

| | The poster | The bidders |
|---|---|---|
| Who | A business that needs one job done | Freelancers and agencies competing to do it |
| How many | 40 projects in 7 days | **2,206 bids** on those 40 (median 30 per project, max 319) |
| Money | Median budget **₹12,500 one-off** (INR posts); **$30** (USD posts) | They earn from many such jobs every month |
| What they want | The result (a lead list, a WhatsApp bot, a BOQ) | A tool that does the work faster and cheaper |
| Fits Prism's ₹4,999/month? | Rarely — they buy a job, not software | **Yes** — this is a monthly tool buyer |

So the same request is worth three different things:

1. **The bidders are Prism's real subscription buyers.** Agencies doing lead lists, WhatsApp automations and BOQs
   for clients need exactly Prism's Leads, WhatsApp and BOQ modules. The n8n/Make "For hire" posts we called
   "sellers, skip" in the test are this same crowd — they are buyers *of Prism*.
2. **For an agency, Buyer Radar itself is the product they pay for.** Vollna ($24–62/month, $149+ with
   auto-bidding), UpHunt ($27–89) and GigRadar (managed, $1,500–4,000/month) sell exactly "see the right job first,
   reply with a good proposal" — for Upwork only.
3. **The poster can be served as a done-for-you job** (Alphakore delivers the lead list / bot / BOQ using Prism,
   ₹12,500 median). Service revenue, and a way in.

## 2. More places like Freelancer.com

| Place | Readable? | Verdict |
|---|---|---|
| **Freelancer.com** | Public API, free; poster hidden | Keep — best volume, many INR posts |
| **Upwork** | RSS shut Aug-2024; GraphQL API has **no job search** (Upwork support said so); tools use browser extensions or member accounts | Later, and only through the user's own logged-in browser |
| **PeoplePerHour** | Public project pages; an unofficial MCP server exists | Maybe later (UK-heavy) |
| **Truelancer** (India) | Public list; buyer hidden; budgets $5–80, odd jobs | Skip |
| **Fiverr** | Buyers no longer post briefs publicly (AI "Mira" briefs) | Skip |

## 3. Rules — what we may read, and how replies must work

- **Reddit:** the official Data API is free only for non-commercial use; commercial use is an enterprise contract.
  The tools that survived (Syften, F5Bot) crawl the public web; others depend on the API. Using a reseller
  (ScrapeCreators/Monid) is a grey area. **Safest for Prism:** read through the user's own browser, at human pace —
  Prism is a desktop app that already drives a browser, which is exactly how Redreach, Devi AI and Vollna's
  extensions work.
- **Freelancer.com:** reading active projects through the public API is fine. Bidding needs the user's own
  account; **no auto-bidding** — draft the proposal, the user sends it.
- **Facebook groups:** Devi AI ($49/month) monitors private groups the user belongs to; automated reading of
  Facebook is against its terms, so treat as **risky / not now**.
- **Replies everywhere:** subreddits ban promotion from new accounts; the tools that last draft the reply and let
  the person post it. Prism should never post on its own.

## 4. Who already sells this (prices)

| Tool | What | Price / month |
|---|---|---|
| F5Bot | Keyword email alerts: Reddit, HN, Lobsters | Free; $14–58 |
| Syften | Fast keyword alerts across Reddit, HN, X, Indie Hackers… | $19.95–29.95+ |
| Redreach | Reddit intent scoring, reply drafts, Google-ranking threads, DMs | $19–79 |
| Popsy / Subreddit Signals / RedShip | AI intent scoring on Reddit | $19–49 |
| ReplyGuy | Finds Reddit/X mentions and writes replies | $39 |
| Octolens | B2B listening across many platforms | $159 |
| Devi AI | Facebook groups (incl. private) + 8 platforms | $49 |
| Vollna / UpHunt | Upwork job alerts, AI scoring, proposals, auto-bid | $24–149+ |
| GummySearch | Reddit audience research | **Closed** (data deleted 1-Dec-2026) |

**The gap nobody fills:** every one is US-first and single-channel. None covers **Freelancer.com + Reddit +
competitor reviews + Indian sources (IndiaMART enquiries, GeM)**, and none ends in a CRM + WhatsApp/email
follow-up. Prism already has the CRM, outreach and WhatsApp; the Radar is the missing front door.

## 5. What to build, in light of this

1. **Buyer Radar for Prism's own users** (agencies, manufacturers, service firms): Freelancer.com + Reddit +
   competitor reviews, read on a schedule (Reddit through the user's browser), ranked "fresh, few replies, fits",
   with a drafted reply/proposal the user sends. Priced inside Pro — the market charges $19–62 for less.
2. **Use it for Alphakore's own sales first:** point the Radar at the *bidders* — agencies on Freelancer
   (2,206 bids/week on our four topics alone) and the "for hire" automation builders on n8n/Make/Reddit — and offer
   them Prism as the tool that does the job.
3. **Optional service line:** answer posters ourselves as a done-for-you job (₹12,500 median), delivered with Prism.

## 5a. Owner's decision (28-Nov-2026): on demand, not hourly

"I don't want to waste time… very realistic… do it when the user needs it to be searched, and maybe once every
3 days." So:

- **A "Find buyers" press runs one search** over the last 3–7 days (Freelancer projects stay open about a week;
  Reddit asks stay answerable for days).
- **Optional automatic run every 3 days**, off by default; it only adds posts not seen before.
- Ranking stays "fits + few replies + newest first" — a 2-day-old ask with 1 reply is still worth answering.
- Cost per run ≈ $0.05–0.15 (≈10 Reddit searches + competitor reviews; Freelancer is free) → about **$0.5–1.5 a
  month** per user at one run every 3 days. No hourly polling, no always-on server.

**Decision (28-Nov-2026): Buyer Radar is for Prism's customers first** — a feature they use to find their own
buyers. Alphakore's own sales use comes later.

## 6. Still open

- Can the Freelancer bidders be identified and contacted (bidder profiles are public on project pages — not checked)?
- One week of data only; repeat for 3–4 weeks before trusting the numbers.
- Real conversion: needs a handful of actual replies/proposals.
