# Buyer Radar — live test results (28-Nov-2026)

The owner approved $4 to test where real buyer asks appear, with **Prism itself as the product** (WhatsApp
platform, Leads & outreach, BOQ, Email inquiries). Window: the last 7 days (Play Store: 30 days). I judged every
post myself, so no AI was paid for. Raw data and the spend log: `~/prism-test-logs/buyer_radar_test_28nov/`.

**Spent: about 42 Firecrawl credits ≈ $0.05–0.25** (depends on the Firecrawl plan); Freelancer.com and the
forums were free. Monid and Exa were not used.

## Results per place

| Place | Real buyer asks that fit Prism | Indian | How you answer | Test cost | Verdict |
|---|---|---|---|---|---|
| **Freelancer.com** | **40 in 7 days** (out of 339 matching projects) | 13 (127 of all 339 were INR) | Bid on Freelancer; the poster is hidden, but some name their company | free | **Build first** |
| **Reddit** | **31 in 7 days** (10 searches) | 7 | Reply in the thread | 10 credits | **Build** |
| **Competitor app reviews** (Play Store) | **9 angry reviews in 30 days** (AiSensy 6, Interakt 2, Wati 1, Gallabox 0) | most | Name only; some are businesses ("Deviautoworld Ahmedabad") | 22 credits | **Build, small** (WhatsApp product only) |
| **LinkedIn** (Google-indexed posts) | ~2 in 7 days, already **150–190 comments** each | 1 | Too late by the time we see them | 5 credits | **Skip** unless direct, real-time LinkedIn search |
| **Community job boards** (n8n, Make, Bubble) | ~1 a week; the rest are sellers offering services | – | – | free | **Skip** |
| **GeM** | 44,784 open bids, readable (department, item, qty, closing date) | all | Bid on GeM | 5 credits | **Build later — for Prism's customers who sell goods**, not for selling Prism |

## What the asks look like (examples)

- Freelancer, INR: "Precast concrete BOQ estimation — I have complete PDF drawings…" → exactly Prism BOQ.
- Freelancer, INR: "Google scrape: Indian kurti retailers — clean spreadsheet of shops across India" → exactly Prism Leads.
- Freelancer, INR: "Residential builder lead generation — steady stream of builders and developers" → Prism Leads.
- Freelancer, INR: "Telecalling warm leads for hydraulic cylinders — Shree Balaji Agro Industries" → names the company.
- Reddit r/IndiaBusiness: "What software are you using to handle WhatsApp & IndiaMART enquiries?" (1 reply) → WhatsApp + Email inquiries.
- Reddit r/Office365: "Shared inbox / ticketing for our RFQ quotation team" → Email inquiries.
- Reddit r/b2bmarketing: "International B2B leads for my jute-bag manufacturing business in India" → Leads.
- Play Store, AiSensy 1★ (2 days ago): "after making payment, 10 days no response…" → WhatsApp switcher.

## What this means for the build

1. **Freelancer.com + Reddit give ~70 fitting asks a week** for Prism's four products, ~20 of them Indian, for
   pennies. That is enough to build the Radar on.
2. **Speed matters.** Reddit asks with 1 reply exist; LinkedIn asks are buried within hours. Check every 2–4 hours
   and rank "few replies, fresh" first.
3. **The answer happens on the platform** (a bid, a reply), not by cold email — Freelancer hides the poster. Prism
   should open the post with a ready, specific reply; the user posts it.
4. **Searches must be careful**: one Reddit query with `OR` returned junk. Keep one plain phrase per search.
5. **Leads is the product with the most demand** (≈ 60% of all asks), then WhatsApp, then Email inquiries; BOQ asks
   are few but very specific.

## Not tested

- Direct LinkedIn post search (HarvestAPI via Monid) — needs the Monid key and balance.
- Volume over more than one week; how many of these convert (needs the owner to reply to a few).
