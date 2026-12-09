# Email Outreach (Prism Sales) — to do

Noted 10 Dec 2026 from Hitarth's competitor review. Nothing here is built yet.

## What Outreach already does (so we don't rebuild it)

- Several sender addresses can be saved (`addons/email/dialog.py`), but **one campaign sends from one address**.
- Sending runs on our server: working hours, days, a **daily cap per address** (default 20),
  a random gap between mails (180–360 s), pause when bounces pass 5 %,
  **one-click unsubscribe**, a copy in the Sent folder (`addons/email/server_box.py`, `server_send.py`).
- Results come back: sent / replied / unsubscribed / out of office / failed (`addons/email/panel.py`).
- AI write-up of the draft.

## 1. Rotate across several addresses / domains

- In a campaign, tick **several connected addresses** instead of one.
- Mode: **Round-robin** (take turns) or **Random**.
- **The customer decides how many per day, per address. Prism does not restrict it** (today's box already
  allows 0 = no limit up to 10,000). Example: 3 addresses, 1,000 mails — they choose e.g. 100/day each.
- **Warn, don't block:** above ~30–50 a day from one address, show a clear warning that Gmail/Outlook may send
  the mails to spam or suspend the account, and let them carry on if they choose.
- Show the finish date as they change the number ("1,000 mails, 3 addresses × 100/day ≈ 4 days").
- All sending runs on our server (the new Outreach update), as today.
- If one address fails to sign in or bounces too much, **pause that address only** and carry on with the rest.
- The results table shows **which address sent each mail**.
- A follow-up to someone goes **from the same address** that wrote to them first (same thread).
- Server work (Parth's repo): a blast holds a list of mailboxes, not one `mailbox_id`.
- Later, **ESP matching**: send to Gmail recipients from a Gmail/Workspace address and to Outlook recipients
  from a Microsoft address (look up the recipient domain's MX record).

## 2. 5–6 versions of the draft (same meaning, different words)

- After the draft is ready (typed or AI), a button **"Make 5 versions"**.
- Each version: different **subject line** and different **wording**, **same meaning, same offer, same facts**,
  same `{name}` placeholders, same links and attachments.
- The owner can read, edit or delete each version before sending; the original stays as version 1.
- At send time, **each mail gets a random version and a random address**, so each version is used about equally.
- Results show **which version** each person got, so later we can show which subject gets the most replies.
- Check the AI didn't change prices, numbers, names or links; if it did, mark that version and don't use it.
- Cost: one AI call per campaign (Haiku), well under ₹1.

## 3. Domain health check (SPF, DKIM, DMARC, PTR)

Plain meanings:
- **SPF** — a line in the domain's DNS saying "these servers may send mail for my domain".
  Without it, Gmail/Outlook treat the mail as suspicious.
- **DKIM** — a digital signature on every mail, proving it really came from that domain and wasn't changed.
- **DMARC** — a DNS line telling Gmail/Outlook what to do if SPF/DKIM fail, and sending reports.
  Gmail and Yahoo **require SPF + DKIM + DMARC** for anyone sending in bulk.
- **PTR (reverse DNS)** — links the **sending server's IP** back to a name. It's set by whoever owns
  the server. Our customers send through Gmail / Microsoft / GoDaddy, whose PTR is already correct,
  so **customers can't and needn't set PTR**. It only matters for someone running their own mail server.

What Prism should do:
- A **"Check my domain"** button per connected address: reads SPF, DKIM, DMARC, MX and checks
  the main blacklists. Shows green / red per item.
- For anything red, show **the exact line to paste** at their domain provider (GoDaddy, Hostinger,
  Cloudflare…) and a short how-to.
- Later: set the records automatically for Cloudflare / GoDaddy if the customer gives Prism access.
- Warn before a campaign starts if an address's domain fails the check.

## 4. Competitor feature list — what we can offer and what it costs us

| Their feature | Can Prism offer? | Our cost |
|---|---|---|
| Unlimited emails | ✅ Yes — mail goes through the customer's own accounts | Server queue only, small |
| Unlimited users | ✅ A licensing decision | None |
| Inbox rotation | ✅ Item 1 | Small (server work) |
| AI automations / smart AI agent | ✅ Partly already (AI write-up, item 2) | Under ₹1 per campaign |
| ESP matching | ✅ After item 1 | None (a DNS lookup) |
| Unified campaign inbox (all replies in one place) | 🟡 Medium build: read replies from every address over IMAP | Small |
| Free email verification | ✅ **Free basic check** for everyone. **Deep check = a separate paid variant** (see item 5) | Basic: none. Deep: paid by the customer |
| 500,000 prospects | 🟡 Leads module finds prospects; a stored database that size needs a data provider | Data licence, expensive |
| 10 client dashboards (agencies) | 🟡 Later | Small |
| Native integrations (CRM etc.) | 🟡 Later, one at a time | Build time |
| Unlimited warm-up accounts | ⚠️ Needs a pool of real inboxes that mail each other; complex and against Gmail's rules if abused. Partner instead of building | If built: ~$300–700/month for a pool of 50–100 inboxes |
| Buy domains / Google / Microsoft / Azure mailboxes | ⚠️ Needs reseller accounts (registrar API, Google Workspace reseller, Microsoft CSP). Start with **links + a setup guide** | Customer pays: domain ≈ $10–15/year, Google mailbox ≈ $7/month, Microsoft ≈ $6/month (check current prices) |

Cash burn summary (our cost per customer):
- Rotation, versions, domain check, ESP matching, unsubscribe, pacing: **near zero**.
- Deep verification: a **paid variant**, so the customer pays per check (we add a margin) — no burn for us.
- Warm-up and selling mailboxes: **don't build now**; they need money up front and reseller setup.

## 5. Email checking — basic free, deep check as a paid variant

Decision (10 Dec 2026): the **deep check is a separate variant** the customer turns on and pays for;
the basic check is free for everyone.

**Basic check (free, runs inside Prism, no outside service):**
- Spelling/format of the address (`ravi@gmail` ✗).
- The domain has a mail server (an MX lookup in DNS).
- Throw-away domains (mailinator etc.) from the open `disposable-email-domains` list.
- Duplicates and role addresses (info@, sales@) flagged.
- Tools: Python `email-validator` + `dnspython` (neither is in Prism yet).

**Deep check (paid variant, runs on our server):**
- How it works: ask the recipient's mail server "would you accept mail for ravi@tata.com?" and hang up
  before sending anything. Answers: **valid / invalid / catch-all (accepts everything, can't tell) / unknown**.
- Do it through a verification service from our server, so the service key never sits in the app.
  Options to compare (prices change, check before choosing):
  - **MillionVerifier** — among the cheapest per check.
  - **ZeroBounce**, **NeverBounce**, **Bouncer**, **Emailable**, **Kickbox** — well known, a bit dearer.
  - **Reacher** — open source, could run on our own server; but needs servers that may send on port 25
    (most cloud hosts block it) and clean IPs, or our IP gets blacklisted. Check its licence for commercial use.
- Recommendation: start with one paid service behind our server; charge the customer per check
  (credits or packs) with a margin; cache results for ~30 days so the same address isn't paid for twice.
- In the app: "Check list" → basic result free; "Deep check (N credits)" button; remove invalid ones
  before sending; show catch-all as "risky".

## Order to build

1. Rotation (item 1) — biggest effect on spam and bans.
2. Versions (item 2).
3. Domain health check (item 3).
4. Basic check (free) + deep check (paid variant); ESP matching.
5. Unified inbox.

## 6. Pricing proposal (10 Dec 2026, draft — owner to decide)

Assumes ₹85 = $1; prices + 18 % GST. Competitor = a well-known email-outreach tool's public plans.

| Plan | Price | Sending addresses | Deep checks / month | Users | Competitor's nearest |
|---|---|---|---|---|---|
| Starter | ₹1,299 ($15) | 2, with rotation; 2 AI versions; 1 follow-up | 50 | 1 | Basic $29 (no rotation) |
| Growth | ₹3,999 ($47) | 15 + Gmail/Outlook matching | 750 | 3 | Plus $89 |
| Pro | ₹8,999 ($106) | Unlimited | 2,000 | Unlimited | Pro $199 |
| Agency | ₹19,999 ($235) | Unlimited + 10 client workspaces (when built) | 5,000 | Unlimited | Scale $499 |

Every plan: unlimited emails (customer's own mailboxes), AI write-up, 5 versions, follow-ups, free basic
list check (unlimited), Check my domain, one-click unsubscribe, sending from our server.
Yearly = 10 months' price for 12 (2 months free): Starter ₹12,990, Growth ₹39,990, Pro ₹89,990, Agency ₹1,99,990.
Extra deep checks: 1,000 for ₹499. Pro shown as ₹8,999 (was ₹11,999).
PDF: ~/Documents/Prism/Prism-Email-Outreach-Plans.pdf

Our cost per customer (worst case = MillionVerifier's small $39 / 10k pack; bulk = $449 / 1M pack):
server ≈ ₹100–400, AI ≈ ₹30–100, payment fee ≈ 2 %.
Gross margin: Starter ≈ 75 %, Growth ≈ 67 % (worst) / 90 % (bulk), Pro ≈ 58 % / 90 %, Agency ≈ 50 % / 88 %.
Buy the 1M pack once ~20 paying customers use deep checks.
Don't advertise what we don't have yet: warm-up, buying domains/mailboxes, integrations, client dashboards.

## 7. Handling the plans from the Prism console — minimum change (10 Dec 2026)

Reuse what the licence server already has; no new console screen.

| Plan difference | Where it lives | Change needed |
|---|---|---|
| Which plan (Starter/Growth/Pro/Agency) | licence `features`: `email` = Starter, plus ONE of `email_growth` / `email_pro` / `email_agency` | 3 new keys + 4 presets in `plans.py` (copied to server `catalogue.py`) |
| Sending addresses, AI versions, follow-ups, Gmail/Outlook matching | one small table in the app, keyed by that plan key | app only |
| Users | licence `seats` (exists) | none |
| Deep checks per month | the existing credit pool: a plan allowance that renews every 30 days, top-up packs | 1 new rate-card action `email_verify` (e.g. 1 credit) + 1 new `/v1/outreach` route |
| Extra deep checks (1,000 for ₹499) | existing top-up packs | add one pack in the console |

Server-side guard later: refuse `email/mailboxes/connect` beyond the plan's address limit (~15 lines in `routes/outreach.py`).
