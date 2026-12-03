# Email inquiry automation — what competitors have, what we lack, and the plan

30-Nov-2026. Plan only, nothing built from this. Two asks from the cofounder:
1. Spring makers: recognise ID, OD and the rest in an enquiry and price it through a formula sheet, without it looking made for one
   client, so the next customer in the trade gets the same. Plus the setup steps needed before personalising it (from the quotation
   template he shared, a sample TallyPrime-style quotation).
2. Payment reminders: "abhi integrate nai hua", he wants to add them.

The owner's ask: look at competitors properly, look at how our module looks, and list the necessary things we forgot.

Sources (their own pages): Zoho Books reminders help; Vyapar payment-reminder pages and guide; Refrens' reminder-software
comparison; TallyPrime receivables, ageing and WhatsApp reminder help; TallyNexa receivables; IndiaMART Lead Manager help and
SAS (IndiaMART CRM); Springs3d (quoting software made for spring makers); Acxess Spring / Spring Creator (instant spring quotes);
Odoo quotation templates.

## 1. What our module does today

Reads every mailbox into one register (an Excel file the office already uses) → a board with five stages (Inquiry, Quoted,
Negotiation, PO, Won) plus optional steps (ask for details, order acknowledgement, proforma + advance) → quote from a rate list or a
cost sheet, AI matching of items, revisions (Rev n) → chase quotations nobody answered (automatic if switched on) → counter offers,
"hold the price", "win them back" → read the PO and compare it with the quote → proforma and one "remind about the advance" letter →
lost reasons, price history, monthly overview, Excel export.

**It stops at the order.** Nothing after it: no invoice, no due date, no payment tracking, no payment reminders, no ageing.

## 2. What the others do, stage by stage

| Stage | Who | What they have | Us |
|---|---|---|---|
| Capture | IndiaMART LMS, SAS, Springs3d | Email, IndiaMART/TradeIndia API, WhatsApp, web form, portal; leads assigned to a salesperson by area/product/turn | Email only (IndiaMART arrives as mail); no assignment |
| Read the ask | Springs3d | AI reads mail, **drawings and photos**, rebuilds the spec, 11 spring families (compression to wire forms) | Text rules only (built, uncommitted); compression geometry only |
| Price | Springs3d, Acxess | Wire weight, **machine time by work centre, setup, scrap, finishing**, margins, **price and lead time per quantity tier**, guardrails/approvals; feasibility checks | Cost sheet: per kg / per piece / per lot / %; one quantity; no lead time; no approval |
| Quote document | Tally, Odoo, Refrens | Company/GST layout, templates per product line, optional items, e-sign/online accept | Tally-style layout (built, uncommitted); no templates per product line; no online accept |
| Quote follow-up | Springs3d, IndiaMART | **Quote viewed** notification, follow up at that moment; 7-touch sequence; reminders with date/time | Chase after N days (no "viewed" signal) |
| Order | SAS, Odoo | Quotation → proforma → sales order from the same record | PO read and compared, acknowledgement, proforma |
| **Invoice & due date** | Tally, Zoho, Vyapar, Refrens | Bill-wise due dates (credit days per party) | **None** |
| **Payment reminders** | Zoho Books | 3 reminders by default: before due, on due, after due; recurring "every N days until X days after due"; templates | **None** |
| | Vyapar | Custom schedule per party (weekly / monthly / on due date); **WhatsApp from your own number** + DLT SMS; **bulk reminders filtered by amount, age, party group**; UPI link in the message | **None** |
| | TallyPrime / TallyNexa | Outstanding by party and **age (0–30, 31–60, 61–90, 90+)**; WhatsApp reminder letters per ageing range; **a call list for the day; every promise to pay and follow-up logged** | **None** |
| | Refrens | Email + WhatsApp reminders, client portal to view and pay | **None** |
| Reports | Springs3d, Tally | Quotes, orders, margins, approvals in one panel; receivables ageing | Monthly overview (inquiries, quotes, won); no money view |

## 3. What we forgot (ranked)

**Must have (the next customers will ask on day one)**
1. **Payments after the order**: invoice no., amount, date, credit days → due date; a "Payments" stage after Won (Due, Overdue, Paid,
   Part-paid). Most of these businesses bill in Tally, so: **import Tally's outstanding** (Bills Receivable export to Excel) plus
   "record by hand" — never a second accounts book.
2. **Payment reminder ladder**: −3 days, due day, +7, +15, +30 (owner-editable), tone getting firmer, stops the moment a payment is
   recorded; **promise to pay** with a date pauses it until then; email (have) and WhatsApp (our WhatsApp add-on, asked by intent).
3. **Ageing and a "call today" list**: who owes what, in 0–30 / 31–60 / 61–90 / 90+, and who to phone today; a statement of account PDF.
4. **UPI link / QR** in reminders and on the proforma (advance) — the sample quotation has it.

**Should have**
5. AI reading of **drawings, photos and tables** in the enquiry (several springs in one mail → several lines), with the text rules as
   the check; extension and torsion springs.
6. **Quantity tiers**: one quotation shows 100 / 500 / 1,000 / 5,000 prices; **lead time** per tier.
7. **Scrap %, machine time by wire diameter** (slab table) in the formula sheet; a **minimum-margin guardrail** that asks before a
   quote under it goes out.
8. **Feasibility check** for springs: spring index D/d in 4–12, solid height under free length; warn, never block.
9. **Quote viewed**: a tracking link on the PDF → "viewed" on the card → follow up then.
10. **Assign to a salesperson** and "my enquiries".

**Later**
11. IndiaMART API pull (faster than mail), WhatsApp enquiries into the register.
12. Online accept / e-sign of a quotation.
13. Margin and payment-days reports per customer.

## 4. Payment reminders — the design (the cofounder's ask)

```
Won (order confirmed)
  → Invoice recorded  (by hand, or imported from Tally's outstanding: party, bill no, date, amount, due date)
  → reminders on the ladder, per invoice, until Paid
       −3 days   "A friendly reminder that invoice … is due on …"           email (+ WhatsApp if connected)
       due day   "Invoice … is due today. UPI: … / bank: …"
       +7        "Invoice … is 7 days overdue …"
       +15       firmer, statement attached
       +30       final, and the card goes on the owner's "call today" list
  → Paid / part-paid recorded (by hand or from the next Tally import) → reminders stop
  → Promise to pay (date) → reminders pause until that date, then resume
```

- **Where it lives**: inside Email inquiry automation, as the stage after Won, so one card carries enquiry → quote → order → money.
- **Runs when Prism is closed?** The "Send from the server" engine we just built (prism-wa: schedule, pace, stop on reply) can carry
  the ladder, so reminders go on time even with the PC off. Desktop-only is simpler for a first version.
- **Never wrong about money**: a reminder is never sent for an invoice marked paid; the Tally import wins over a hand entry; every
  reminder is logged on the card's timeline.
- **Setup**: default credit days, the ladder (days and wording), channels, UPI ID and bank (already in "Quotation details").

## 5. The spring pack — what was built, and what Springs3d shows we should tweak

Built (branch `feat/inquiry-spec-packs`, uncommitted): the "Quotation details" setup step and the Tally-style PDF (GSTIN, number
format, CGST/SGST or IGST, words, bank, UPI, terms); the spring pack (reads wire, OD, ID, free length, coils, material, ends, finish,
quantity from the mail text; works out weight and spring rate); a formula sheet Prism makes (Costs + Materials); the quote window
fills weight and wording itself. 17 new tests pass.

Does it answer the asks?
- "Recognise ID, OD": **yes for text**, **no for drawings/photos/tables or several springs in one mail** — the common case for spring
  RFQs. Needs item 5.
- "Not personalised, reusable": **partly** — a pack is data, but packs still live in code; move them to a data file so a new trade or a
  customer's tweak needs no release.
- "Analysed using a formula sheet": **partly** — their real sheet likely has slabs (coiling rate by wire size, quantity breaks, scrap).
  Items 6–7. Alternative worth deciding: let Prism fill **their own Excel** (inputs into named cells, read the price cell) instead of
  our two-tab sheet — closest to "their sheet", needs a formula engine for Excel.
- "Setup steps before personalising": **yes** (Quotation details, pack, formula sheet) — but onboarding still needs their **real**
  quotation (the PDF was a sample), their costing sheet, materials list, and 5–10 past enquiries with the prices they sent, to check
  Prism matches before going live.

## 6. Payments — the build plan (decided 30-Nov-2026: payments first, sent from the server, Tally import + by hand)

### What the owner sees

- **A "Payments" tab** in Email inquiry automation, beside the board: every unpaid invoice with customer, invoice no, amount, due date
  and days overdue; totals by age (Not due, 0–30, 31–60, 61–90, 90+); a **"Call today"** list (promises that fell due, anything 30+ days
  overdue with no reply); buttons **Import from Tally**, **Add an invoice**.
- **On an invoice**: *Record a payment* (full or part), *Promise to pay* (date → reminders pause until then), *Remind now*, *Pause
  reminders*, *Statement of account (PDF)*; its timeline shows every reminder sent, reply received and payment recorded.
- **On a Won card**: *Add the invoice* (invoice no, date, amount; due date from the customer's credit days), so the enquiry, quote,
  order and money stay one story.

### Where the data comes from

- **Tally**: the owner exports *Bills Receivable* (Date, Ref No., Party's Name, Pending Amount, Due on, Overdue by days) to Excel and
  picks it in Prism. Each row is matched to an invoice by party + Ref No.; a bill that is gone from the export (or has a smaller pending
  amount) is marked paid / part-paid. Tally always wins over a hand entry.
- **E-mail of each party**: Tally's export has none, so it is taken from the register (the address the enquiry came from), and asked
  once for any party Prism cannot match; remembered after that.
- **By hand**: Add an invoice / Record a payment, for anyone not on Tally.
- Stored as `receivables.json` next to the register (same shared folder, same "ordinary files that stay yours" rule). JSON, not
  CSV, because each invoice carries its payments and timeline.
- Phase 1 built 30-Nov-2026 on `feat/inquiry-payments` (worktree `wt-pay`, uncommitted): `addons/inquiry/receivables.py`,
  `payments_page.py`, the fourth view, "Add the invoice" on Won cards, `tests/test_inquiry_payments.py` (27 tests). An import
  that would mark bills paid because they vanished from Tally's list asks first (an export of one group would otherwise "pay"
  everyone else). "Final reminder" wording is used only after earlier reminders were sent.

### How reminders go out (the server)

- Each unpaid invoice becomes one **reminder schedule on prism-wa**, the same engine as "Send from Prism's server": the ladder's dates
  are worked out from the due date (−3, 0, +7, +15, +30 by default), the wording filled with invoice no, amount, due date, UPI ID and
  bank. Sent from the owner's own mailbox, in office hours, paced; a **reply stops it** and puts the invoice on "Call today".
- When the invoice changes on the desktop (paid, part-paid, promise, pause), Prism updates or stops its schedule on the server; the
  server never decides an invoice is paid by itself.
- Engine changes: a schedule keyed by invoice (so an update replaces it, never doubles it), "pause until a date", and steps at fixed
  dates instead of "N days after the first". Licence-server route gated on the Inquiry licence (`inbox`).
- **Architecture**: the server client now inside Email Outreach (`addons/email/server_send.py`) moves to one shared module outside the
  add-ons, so Inquiry and Email both use it without one add-on importing the other (rule 2).

### Phase 2 as built (30-Nov-2026, uncommitted, stacked on the three open Email-send PRs)

- **prism-wa** (`wt-wa-pay`, branch `feat/payment-reminders` off `feat/hosted-email`): `email_pay.py` (sync/list), migration 0031
  (`kind`/`ext_key` on `email_enrolments`, one-active-per-address rule now outreach-only, `email_enrolment_files` for the statement),
  rungs on fixed dates in `email_out` (`ladder_next`: only the latest overdue rung goes, never a burst; re-checked at send time), no
  unsubscribe header on reminders, Sent-folder copy always, "stop" to a mailing never blocks a reminder (a bounce does), a reply stops
  all of that customer's ladders without suppressing the address. 11 tests on real Postgres + Outreach's 37 still pass.
- **Licence server** (`wt-pls-pay`, `feat/payment-reminders` off `feat/outreach-email`): `/v1/payments/<area>/<action>` on the Inquiry
  licence (`inbox`), shares the mailbox-login/test-mail rate limits with `/v1/outreach`; route snapshot updated. 18 route tests pass.
- **App** (`wt-pay`): root `hosted_mail.py` (shared client; Email Outreach still has its own copy until #44 merges and it is moved
  over), `addons/inquiry/payment_server.py` (ladder per invoice, sync plan, read-back), `PaymentSyncWorker`, Reminder settings window
  (on/off, account, hour, usual credit, five rungs: on, days, statement, wording) instead of a 5th setup tab (the spring branch owns
  tab 5). Desktop ladder checked end-to-end through the real engine: 5 reminders on their dates.

### Phase 3 as built (1-Dec-2026, branch `feat/payments-whatsapp-upi` in all three repos)

- **What the customer gets:** on each reminder the owner ticks for WhatsApp, one Meta-approved *utility* message
  `prism_payment_due` from the owner's WhatsApp number. Its header is a picture of a UPI QR for the amount pending, and it has a
  "Pay by UPI" button (the invoice's pay page) plus "Already paid" and "Call me". Every e-mail reminder also says "Pay by UPI: <link>".
- **Plain UPI** (`upi://pay?pa=…&am=…`): no gateway and no fee, so nothing tells Prism when the money arrives. "Already paid",
  "Call me" or any WhatsApp message after a reminder stops that invoice's reminders on both channels and puts it on Call today. Only
  the owner marks it paid, as with an e-mail reply.
- **prism-wa:** `ladder_wa.py`, plus migration 0033: `to_phone`, `wa_step`, `wa_due_at`, `wa_note`, `upi`, `pay_token` on
  `email_enrolments`, and the new table `email_wa_sends`.
  - Each rung can go by e-mail (`"email"`), by WhatsApp (`"wa"`) or both, and the two channels keep separate places in the schedule.
  - Only the latest overdue WhatsApp rung goes. Each one is written down unique per invoice and rung, and the outbox's own key
    (`payladder:<id>:<rung>`) is a second guard against sending twice.
  - `/pay/<token>` and `/pay/<token>.png` are the public pay page and QR. The QR is drawn with segno 1.6.1, pure Python.
  - New routes `email/payments/whatsapp` (status) and `email/payments/whatsapp_setup` (submits the template, uploading a sample QR
    as its header).
  - The server's address is written down at sync, because the separate worker (render.yaml) has no `RENDER_EXTERNAL_URL`.
  - 28 tests.
- **Licence server:** the two routes on `/v1/payments`. Submitting the template is limited per seat, like a mailbox login. 30 route
  tests.
- **App:**
  - Reminder settings has a WhatsApp section: the on switch, the UPI ID (defaults to Quotation details), the name on the QR, a
    "WhatsApp too" column per reminder, and Check / "Send the message to Meta".
  - The invoice panel shows the customer's WhatsApp number (from the register's Phone, or asked once and remembered per customer),
    "Copy pay link" (the pay page, or a plain upi:// link before the server has made one), and any WhatsApp problem.
  - A customer with only a WhatsApp number still gets reminders.
  - 24 tests.
- **Not done:** UPI QR on the statement and proforma PDFs; WhatsApp "Remind now" from the desktop; a Meta payment gateway (Razorpay or
  WhatsApp Pay order_details), which would confirm payment automatically.

### Setup ("Payments", in Inquiry setup)

Default credit days (and per customer), the ladder (days and the five messages, each editable, firmer as it goes), office hours, which
mailbox sends them, and whether to attach the statement from +15. UPI ID and bank come from "Quotation details".

### Phases

1. **Payments tab, invoices, Tally import, by hand, ageing, Call today, statement PDF, "Remind now"** (desktop; mail through the
   existing sending account). Usable on its own.
2. **The ladder on the server** (prism-wa schedules keyed by invoice, pause/stop sync, reply stops it) + the Payments setup step.
3. **WhatsApp reminders** through our WhatsApp add-on (a Meta-approved *utility* template "payment_reminder"), and a UPI QR on the
   statement and proforma.

Not in scope: being an accounts book (no ledgers, no GST returns), collecting money (UPI ID / bank only), interest calculation.

### Tests and checks

Tally exports from at least two Tally versions (column names differ), part payments, a bill renamed in Tally, promise dates, a reply
stopping the ladder, no reminder ever for a paid invoice (a guard test), renders at 1920 and 1366.

## 7. Decisions for the owner

1. Payment reminders: desktop-only first, or on the server from day one?
2. Invoices/payments: Tally import + by hand (recommended), or by hand only?
3. Spring formula sheet: our two-tab sheet with slabs added, or "fill their own Excel"?
4. Order of work: payments (asked now) before the spring tweaks (drawings, tiers), or the other way?
