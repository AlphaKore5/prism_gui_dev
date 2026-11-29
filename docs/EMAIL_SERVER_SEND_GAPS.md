# Email Outreach — "Send from the server": what others offer, what we lack, the redesign

29-Nov-2026. The owner, on the Pace and limits card: "i dont think it is rightly designed, copy the architecture from the internet and
check what others offer for these features whereas we are lacking on that".

Sources read (each tool's own help pages):
- GMass settings box — gmass.co/blog/gmass-settings-box, /mail-merge-feature-throttle-your-email-campaign, /choose-specific-days
- Instantly campaign settings — help.instantly.ai/en/articles/6222396-campaign-settings
- lemlist schedules — help.lemlist.com/en/articles/4522667 (schedule), 4494099 (several windows), 10052391 (launch)
- Smartlead campaign API — api.smartlead.ai/core/campaigns (scheduler + sending limits)
- Manyreach cheat-sheet — help.manyreach.com/en/articles/120-campaign-settings-cheat-sheet
- Mailmeteor — mailmeteor.com/docs/campaigns/preview, its Workspace listing
- MailBeast throttling — mailbeast.ai/blog/email-sending-throttling-settings (ramp numbers)

## 1. How the others lay it out

Every one of them splits the same decisions into the same four groups. None of them asks "how many per press".

| Group | GMass | Instantly | lemlist | Smartlead / Manyreach |
|---|---|---|---|---|
| **When** | Now or later; specific days of the week; skip holidays; end time each day | Days, hours, time zone; presets "any day any time" / "office hours" / custom | Schedule = days + start/end hour + time zone; several windows a day; each lead's own time zone; pause for holidays; launch date | `days [1..5]`, `start_hour`, `end_hour`, `timezone`; start date; prospect's time zone |
| **How fast** | Max emails/day ("max" = what the account allows); pause between emails (seconds to minutes) | Daily limit; minimum gap (default **9 min**) + random extra (default **5 min**); prioritise new leads vs follow-ups | Minute delay between leads; per-sender 24 h limit | Max leads/day; min time between emails (sender default 10 min); campaign-wide delay |
| **Safety** | Auto-adds a pause on new accounts and near the account limit; stops on limit bounces; verify before send; suppression by campaign/domain/days | Stop on reply; stop on auto-reply; one-click unsubscribe header; BounceProtect; risky-email filter; provider matching | Stop on reply; unsubscribe handling; review leads before send | Stop on reply (and on a co-worker's reply); per-mailbox caps 20–25 |
| **Extras** | Auto follow-ups (no reply / no open / no click); opens/clicks tracking; A/B; send as reply to last thread; several accounts (MultiSend) with their own limits; test email; create drafts | Open/link tracking (off for deliverability); text-only; A/Z test; account rotation; CC/BCC | Sequences with steps; senders per step | Inbox rotation; follow-up percentage |

The common shape: **one schedule (days + hours + time zone + start date) × one speed (daily limit + gap range in minutes) × safety
switches**, and the screen tells you **when it will finish**.

## 2. Ours, against that

| What | Others | Prism today | Verdict |
|---|---|---|---|
| Start time | Date + time, in a named time zone | "Send later, at" in the PC's clock, no zone shown | Partial |
| Days of the week | Pick days (Mon–Fri etc.) | Not on the card (the server can only skip Sundays) | **Missing** |
| Sending hours | Start / end hour, time zone | Not on the card (the server has it, hidden) | **Missing** |
| Gap between emails | Minutes, as a range (min + random extra) | Seconds; "120.0 s plus up to 0.0 s" | Wrong unit, reads badly |
| Daily limit | Per account, with a safe default and a warning | "Per day 1 from this address (0 sent today)" — the count is this PC's only, not the server's | Partial, misleading count |
| "Each press sends" | Nobody has it | Shown greyed out when sending from the server | **Remove** for the server |
| When it finishes | lemlist/Instantly show the schedule; GMass explains days | Nothing; 40 people at 1 a day = 40 days, not said | **Missing** |
| Summary line | Short | "120 seconds apart. at most 1 a day — …" (lower-case after a full stop, repeats the controls) | Bug |
| Test e-mail / preview per person | Mailmeteor, GMass | None | **Missing** |
| One-click unsubscribe | Instantly header, GMass link | `List-Unsubscribe: mailto` only (no one-click https, RFC 8058) | Partial |
| Stop on bounce rate | GMass, Instantly BounceProtect | Each bounce is suppressed; the send never pauses itself | **Missing** |
| Verify addresses first | GMass, Instantly | No | Missing (Hunter exists in Leads, not here) |
| Follow-ups if no reply | GMass, Instantly, lemlist, Smartlead | No (the server engine can already send steps and stop on reply) | **Missing — engine ready** |
| Stop on reply / auto-reply | All | Server reads the inbox and counts replies; nothing to stop yet without follow-ups | Ready for follow-ups |
| Open / click tracking | All (Instantly advises off) | No | Missing |
| Several accounts sharing a send | GMass MultiSend, Instantly, Smartlead | One account per send | Missing |
| Warm-up ramp for a new account | GMass auto-pause, MailBeast week-by-week (5–10 → 10–20 → 20–30/day) | No | Missing |
| A/B test | GMass, Instantly | No | Missing |
| Progress, pause, stop | All | Yes (Email screen card) | Have |
| Sent-folder copy | GMass (Gmail native) | Yes | Have |
| Attachments | GMass, Mailmeteor | Yes (10 MB) | Have |

## 3. The redesign (what the card becomes when "Send from the server" is on)

Four groups, the others' order. Sending from this computer keeps today's card.

```
Send from Prism's server — keeps going when Prism is closed   [✓]

WHEN     Start   [Now ▾ | 01 Dec 2026 09:00]     Time zone  India (IST) ▾
         Days    [M][T][W][T][F][S][ ]              Hours  09:00 – 19:00
         Preset  Any time · Office hours · Custom

SPEED    Up to [20] a day from harsh@orena.in     (safe for a main business address: 20–30)
         Wait  [3] to [6] minutes between e-mails

SAFETY   [✓] Pause the send if more than [5]% bounce
         [✓] One-click unsubscribe link
         [✓] Copy in the Sent folder
         [ ] Check the addresses first

FOLLOW-UP (optional)  [+ Add a follow-up]  after [3] days if no reply · stops when they reply

▸ 40 people · about 20 a day · finishes Tue 2 Dec around 14:00 IST     [Send me a test]  [Preview as Asha ▾]
```

Defaults copied from the others: office hours Mon–Sat 09:00–19:00 IST, 20 a day, 3–6 minutes apart (Instantly 9 + 5, Manyreach
10, MailBeast 8–20), pause at 5% bounces, unsubscribe on.

## 4. Order to build

- **Phase 1 — the card itself** (server already holds most of it): When (start, days, hours, zone, presets), Speed in minutes as a
  range, the finish estimate, the server's own sent-today count, remove "Each press" for the server, fix the summary sentence, test
  e-mail, preview as one person, bounce auto-pause, one-click unsubscribe (https link served by prism-wa).
- **Phase 2 — follow-ups**: up to 3 follow-ups in the same thread, after N days, only if no reply; stop on reply and on auto-reply.
  The server's sequence engine already does this; it needs the editor and the wiring.
- **Phase 3 — scale**: several accounts sharing one send with their own limits; a warm-up ramp for a new account; address checking;
  open/click tracking (off by default, as Instantly advises); A/B subject test.
