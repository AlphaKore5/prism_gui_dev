# Analytics — one page for the numbers of every service

Enterprises we serve need to look at how their services are doing, regularly, without opening each
tool. The Analytics screen (rail and Home, order 49) is that page: **Overview** (what stands out
across everything, and each service's first figures) and one tab per service, for the last 7, 30 or
90 days or this month. Every figure says how it moved against the same number of days just before.

## What competitors show, and what we took (read 28 Dec 2026)

| Service | What competitors lead with | Here |
|---|---|---|
| WhatsApp (AiSensy, WATI, Interakt, Gallabox) | funnel sent → delivered → read → replied → converted, cost per campaign, team response, opt-outs, CSV export, weekly summary | figures with movement, chart, campaigns, spend, team, CSV, report |
| Cold e-mail (Instantly, Smartlead, Lemlist) | replies, positive replies, bounces, meetings — **not opens** (Apple Mail inflates them); per inbox | sent, reached, did not go through, per mailbox and list; replies live in Leads. No opens are claimed: we do not track them |
| Leads (Apollo) | ready-made dashboards, funnel, credit use, goals | reach, replies, deals, stage table, lost reasons, this month's limits |
| Agencies (AgencyAnalytics, Swydo, GoHighLevel) | one report per client, emailed weekly under the agency's logo; an all-clients screen flagging drops | **not built here** — see below |

## How it is built (no add-on imports another)

- Each service answers an **intent** named `report.*` (`addons/names.py`: `REPORT_MESSAGING`,
  `REPORT_PROSPECTING`, `REPORT_MAILING`) with one plain **section** (`report_kit.py`: title, status,
  figures with `delta`/`unit`/`good`, a chart, tables, plain-words notes) for the last N days:
  `addons/whatsapp/contract.py`, `addons/leads/contract.py`, `addons/email/contract.py`
  `report_numbers(cfg, days, today=None)`.
- `addons/analytics/` only draws sections. It finds its services by scanning `names.ALL` for `report.*`,
  so **a new service joins by adding one intent, one `Offer` and one handler — nothing in `analytics/`
  changes.** A service this build or licence does not have is simply not there / says so.
- Handlers run on `workers._Worker` (`ReportWorker`), one service after another, and each answer draws
  as it arrives; one failing service says why on its own card and the rest still show.
- Nothing is estimated here. WhatsApp's spend is the estimate its own tab already labels; the page says
  "(estimate)". E-mail has no open or reply figures because the sent record does not have them.

## Keeping what it says

- **Download**: one service as CSV (figures, chart, every table), written with a BOM so Excel opens Hindi
  and Gujarati names.
- **Save report**: one self-contained HTML page for every service with numbers (prints to PDF).
- **E-mail report**: saves it in `Documents/Prism Reports` and opens the composer with it attached,
  through whoever offers `SEND_MAIL`.

## The console: every client on one screen (licence server, 2 Jan 2027)

- The app reports its Analytics figures to the licence server (`POST /v1/analytics/snapshot`, the same seat check as every paid call): after
  the screen loads, and quietly 90 s after start and every six hours while Prism runs, at most once an hour per range
  (`addons/analytics/push.py`). It follows the customer's Pulse on/off choice, and a developer's source checkout never sends.
- **What leaves the computer is `report_kit.for_the_licence_server`: headline figures with how they moved, a chart of counts by day and
  the plain-words notes. Never a table** (campaign, team member, mailbox, subject, deal). The server's schema has no field for one.
- Console → **Client numbers**: every client, when their app was last opened and their numbers last arrived, each service's first three
  figures with movement, and **To look at**: a figure that moved the wrong way (more than 20% down for things that should grow, 30% up for
  failures, 5 points on a rate), a service whose numbers could not be read, no new numbers for 7 days, an app not opened for 14.
  Click a client → Manage → **Service numbers**: every figure, the notes and the chart, as the client's own Prism worked them out.
- Licence server: `app/client_numbers.py`, `app/routes/analytics.py`, table `client_snapshots` (migration `t4a9c2e6b8d1`, additive only).

## Not built yet (and why)

1. **The weekly report e-mailed to each enterprise** (agencies' weekly branded report). The numbers are on the server now; sending needs a
   scheduler and the customer's contact address, and a decision on who signs it.
2. Scheduled weekly e-mail from the desktop app — Prism is not running when it would fire; the server is where this belongs.
3. Revenue attributed to a WhatsApp campaign, goals/targets, a custom dashboard builder (Apollo) — none has data behind it yet.
4. Hindi and Gujarati text for the new screen (falls back to English until `lang/*.json` has it).
