# Prism on the web: testing guide

This is a test copy of Prism that runs in your browser, on your own computer only.
You chat with it. It does the sales work, and **nothing is sent until you say yes**.

## 1. Set it up (once)

You need Python 3.12 and Git.

```bash
git clone --recurse-submodules -b feat/prism-chat-web https://github.com/AlphaKore5/prism_gui_dev.git prism-web
cd prism-web
```

Mac or Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python devtools/webchat/front.py
```

Windows:

```bash
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python devtools\webchat\front.py
```

Reels also need FFmpeg (Mac: `brew install ffmpeg`).

The page opens at http://127.0.0.1:8765/ and asks for your Prism key. Only what your plan includes is open. Keep the terminal window open while testing.
To stop it, press Ctrl+C. Next time, run only the last line.

## 2. Fill in your details (once)

Press the buttons in the first message. Type keys and passwords **in the boxes**, never in the chat line.

| Button | What to give |
|---|---|
| (first screen) | Your own Prism licence key. It uses one device seat and your credits. |
| Connect mailbox | Email address and **app password** (for Gmail: Google Account → Security → App passwords). Use a test mailbox. |
| Company name | Name, signature, payment terms, delivery time. These print on quotations. |
| Upload price list | Try `devtools/webchat/samples/price-list.csv`. |

## 3. Email inquiry

First send a mail to your test mailbox from another address:

> Subject: Enquiry
> Please quote BR-12 - 200 nos.

| You type | Prism does |
|---|---|
| `any enquiries?` | Reads the new mail and says who wrote |
| `who is it from?` | Name and email address |
| `what is he asking for?` | The items, in the customer's words, then asks to make a quotation |
| `yes` | Shows the quotation PDF |
| `make the qty 250` · `change rate to 300` · `give 5% discount` · `delivery 7 days` | Changes it and shows it again |
| `yes` | Sends it to the customer |
| `no` | Sends nothing |
| `this is not an enquiry` | Removes it from your list (the mail stays in your mailbox) |

Prism checks mail every 20 minutes, even with the page closed, and tells you when you come back (it has to stay running). You can change the time in Email Inquiries → Setup.

**The Email Inquiries page** is the desktop's own screen drawn as a web page (`inq_web.py`, `mirror.py`), so every button does what it does on the desktop. Three things differ: nothing is sent without your yes, your files are kept with your Prism account instead of a folder you choose, and "Win this back" is written by Prism's AI instead of your Chrome.

To try it with sample customers and pretend sending: `python devtools/webchat/selfcheck_inq_page.py demo`, then http://127.0.0.1:8772/inquiries.

## 4. Email outreach

Everything is also on its own page: click **Email Outreach** in the left menu, or type "open outreach reminders".

- The mail you are writing saves itself and is there when you come back, until you send it or press **Clear all**.
- Drop a list or a file anywhere on the page, or paste names and addresses copied from a sheet.
- **Send** opens a review first: who gets it, what looks wrong, and the mail as each person will see it.
- What is wrong is written under its own box. Something you remove can be put back for six seconds.
- **Find** (Ctrl or ⌘ + K) opens any page, sent mail or person. Press `?` for the shortcuts.
- To check this on pretend mail: `python devtools/webchat/selfcheck_mail_page.py`

Tabs: Overview, New email, Deadline reminders, Sending accounts, Sent. To run only this page: `python devtools/webchat/outreach.py` (port 8771).

### Leads (page `/leads`)

The app's own Leads screen, drawn as a web page (`mirror.py`, `mirror.html`, `wa-static/mirror.js`). Its buttons, rules, prices and questions
are the app's own code, so a button added to the app shows here too. Everything saved is the same data the app reads.
In the chat: "open my deals", "open leads companies". To run only this page: `python devtools/webchat/leadgen.py` (port 8773).
To try it with sample people and pretend lookups: `python devtools/webchat/selfcheck_leads_page.py demo`, then http://127.0.0.1:8776.
Nothing is sent until you read the question and press "Yes, send" (on a quotation the button says "Send quotation"). Reminders ask once, when you switch them on; after that each one goes by itself.

Put **only your own addresses** in the list. Sending is real.

| You do | Prism does |
|---|---|
| Type `mail my customers about our new catalogue` | Asks for the list |
| Upload a CSV (the **Attach list** button) | Counts the email addresses and mobile numbers. If it has both, asks: by email or on WhatsApp |
| Type `yes` (or **Write the sample mail**) | Writes one sample mail |
| Press **Attach a file** (optional) | Sends that file with every mail (or opens the WhatsApp message with it) |
| Press **Change it**, then type what to change | Rewrites the sample |
| Type `yes` (or **Good, make 5 versions**) | Shows 5 versions |
| Type `yes` (or **Approve all**) | First time: asks daily limit and gap |
| Type `yes` | Sends. Every connected address and every version is used about equally, mixed at random |
| Press **How far?** or **Stop** | Progress, or stops after the current mail |

### One list of people, shared by every screen

Leads, Email Outreach, WhatsApp and Email Inquiries now share one list (**People** in the left menu; `people.py`, `reach.py`).
It fills itself from what the screens save. The chat and the screens see the same people.

| You type or press | Prism does |
|---|---|
| `send these 20 people a mail about our new valves` | Takes the last people found (in the chat or on the Leads screen), writes a sample, sends after your yes |
| `mail my leads in Vadodara about ...` · `mail <name of a Leads list> about ...` | The same for those people |
| `whatsapp these people` | Asks if they agreed to get messages, saves them in WhatsApp under a tag, then: approved message, cost, your yes |
| `whatsapp these numbers: Ravi 98250 11111, ...` · `whatsapp a csv` | The same for any list you paste or upload. Each blank of the message is asked for: the same words for everyone, their name, or a column of your CSV |
| `whatsapp this attachment to the csv` · `broadcast this` | Uses the CSV and file you gave. Messages Meta approved for that kind of file are marked 📎. If there is none, Prism writes one with the file and, after your yes, sends it to Meta for approval |
| **In office hours, with follow-ups** (when a bulk mail is ready) | Hands the mail to Email Outreach's own server sender: its hours, its daily limit, up to 2 follow-ups to those who do not answer. All is shown before your yes |
| **Find e-mails** · **Find numbers** | Shows the cost first, then uses the Leads screen's own search |
| `who is Hiren Mehta` | Everything that happened with that person |
| **From Leads** (on New email, and on WhatsApp contacts) | Brings the leads to that screen |

- People you removed or marked "Do Not Contact" in Leads are never offered, and the Email Outreach page leaves them out too.
- WhatsApp campaigns started on the WhatsApp screen show in each person's history within ten minutes; ones set for later are on the Calendar.
- When someone you wrote to answers, they come **first**, with a ★ and the mail you had sent. If it is not an enquiry, you can read it, reply, or make it an enquiry.
- To check this on pretend data: `python devtools/webchat/selfcheck_people.py`

**Please test with a real key, on your own addresses and number:**

1. Search for a few people in the chat, then on the Leads screen. Say "mail these people about ..." after each: it must be the right people.
2. Press **Find e-mails**. The credits used must not be more than the number shown.
3. Mail yourself at another address, then answer it: once with "please quote ...", once with a plain question. Both must come first, with the ★.
4. Answer from a second address at the same company (not Gmail). It must also get the ★.
5. "WhatsApp these people" with your own number: say yes to the consent question, choose a message, send. Then answer, and look at **Today's work**.
6. Close Prism and start it again. "Mail these people" must still mean the same people.
7. Mark one lead "Do Not Contact". It must disappear from People and from every send.

## 5. WhatsApp and leads (not tested with a real key)

These are built but nobody has run them with a real key. Please report what happens.

| You type | Prism does |
|---|---|
| `show whatsapp chats` | Lists chats from the last 24 hours, with a suggested reply you approve before it goes |
| `send a broadcast` | Lists approved messages (without blanks), shows people and cost, sends to all contacts after your yes |
| `find 50 panel builders in Vadodara` | Shows who, where and the cost, and after your yes runs the Leads screen's own search. The people are saved in Leads, and nobody you already have comes back |
| `find email of Rahul Shah at acme.com` | Asks first, finds the address, saves the person in Leads, offers to add them to your mail list |

## Reels and posts (not tested with a real key)

| You type | Prism does |
|---|---|
| `make a reel about our new brackets offer, call us on ...` | Shows the words of the reel |
| `yes` | Makes the video. Press **Is it ready?**, then play or download it |
| `write a post about our new catalogue` | Writes the text of a post (no picture) |

## 6. Look and do things yourself

Click a name in the left menu (Email Inquiries, Email Outreach, Settings…) to see the lists and use the buttons without chatting.
Approvals, then "What may go without asking": choose for quotations and follow-ups whether Prism asks you first.

BOQ: click it and attach a DXF drawing. Prism measures it, prices it from your price list and gives you the Excel.\nType a missing rate on the card. DWG, Gerber, STEP, History and Artifacts are not on the web yet.

## Today's work (the list on the right)

One list for the chat, the list on the right and the manual screens. It uses no AI.

- **Verify** prepares the quotation, **Read it** shows a reminder before it goes. **Open** goes to that exact enquiry or chat.
- Type `what is pending?`, `status`, `pause everything` or `start again`.
- If you chose reminders at setup, they go by themselves: one at a time, in office hours, never on Sunday, and only
  after the mail has been read. Each waits 10 minutes first, with a **Stop** button. Everything else waits for your yes.
- The chat and a mail you began in it are still there after a restart. Finished reels are kept in `chat/studio`.
- To check it on pretend mail: `python devtools/webchat/selfcheck_work.py`

## Settings, daily work, posts, approvals (28 Dec, not tried with a real key)

**Type these:**
- Settings: `change delivery time to 10 days` (Undo is offered), `change my quotation template`, `add another email account`, `change the bank details`, `we have a new whatsapp number`, `settings`.
- Daily work: `find 20 panel builders in Vadodara every day`, `stop daily leads`, `check my mail every 10 minutes`, `my daily work`.
- Posts: `3 posts a week`, `add our foundation day on 12 June`, `write a post about our new valves`.
- Looking: `approvals`, `calendar`, `weekly report`, `report for last month`.

**Please test with a real key:**
1. The daily search: nothing is spent before "Yes, every day". It then runs once that day, between 9 and 20 by the server's clock. The people are in Leads.
2. Press "Pause everything": no search, no post and no reminder goes by itself. (New mail is still read.)
3. Quotation template: the button opens Email Inquiries at Setup → 5 · Quotation details.
4. Choose "The big ones" for festival posts. Five days before a festival a draft waits in Today's work. Read it, change it, approve it.
5. "Make the picture": it uses credits, and the logo from Setup must be on it.
6. "Make a reel": it must use the brand colour.
7. Close the page for more than 4 hours, then open it: "While you were away" must match what really happened.
8. Compare the report's numbers with the enquiry register.

**Limits:** nothing is posted to Instagram or LinkedIn; you download and post. Festival dates are India's, for 2026 and 2027; Eid can move by a day.

## 7. Good to know

- Your data is in the `PrismChat` folder in your home folder, separate from the installed Prism. Each key has its own folder. Mail passwords are saved locked (encrypted).
- **Anyone who has a key can open that key's mail and leads.** Do not share it.
- To start fresh, stop the server and delete that folder.
- It answers only this computer. It is not a hosted website yet.
- If a quantity looks doubtful ("2 dozen", "1.5 thousand"), Prism asks you instead of guessing.

## 8. Reporting a problem

Send: what you typed, what Prism answered (a screenshot), what you expected, and the last lines in the terminal.
Remove customer names and never include your key or password.

## WhatsApp dashboard (web)

The **WhatsApp** item in the left menu opens the full WhatsApp dashboard: Inbox, Contacts, Templates,
Campaigns, Automations (flows, AI agents, automatic messages, welcome and away), Ads, Shop, Forms,
Analytics and Settings. It is a real web page that makes the same calls as the desktop add-on.

- Prism Today can open any part of it: type "open whatsapp campaigns", "show my orders",
  "open whatsapp business hours".
- To try it without a real number, start the server with `PRISM_WHATSAPP_DEMO=1` (sample data,
  works only when running from source).
- A campaign shows who gets it and the cost, and sends only when you press Send. Deleting asks first.

Easier to use:

- **Find** (Ctrl or ⌘ + K) opens any page, person, template or flow. Press **?** for all the shortcuts.
- Every page and chat has its own address: Back, Forward and a reload land where you were.
- A delete shows **Undo** for six seconds; nothing is deleted before that. (Webhooks, stores, ad lists and repeating campaigns go at once.)
- Leaving a flow, form or message you have not saved asks first.
- A campaign ends with a **Review** step: who, when and the cost, before anything is sent.
- On a phone the pages are in a bar at the bottom, and each contact is a card.
- Flows and unpublished forms save themselves. A published form and a new template are kept in the browser until you press Save or Submit.
- What is wrong is written under the field it is about.
- **Resolve** can be undone for six seconds. If the customer writes in that time, the chat stays open.
- Contacts: **Save this view** keeps a filter, search, sorting and columns under a name (in this browser only). **Columns** has compact rows for every table.
- Plans are in Settings, Plan and usage. The button at the top comes only when a limit is 90% used.

To check all of this on sample data: `python devtools/webchat/selfcheck_wa_page.py`

### WhatsApp on its own

To open only the WhatsApp dashboard, without the Prism Today chat:

```bash
.venv/bin/python devtools/webchat/whatsapp.py        # Windows: .venv\Scripts\python devtools\webchat\whatsapp.py
```

It opens http://127.0.0.1:8770/, asks for the Prism key, then shows the WhatsApp dashboard.
It talks to the real Prism server, so messages and campaigns really go out: test on your own number first.

## Keeping the data in a database
Set `DATABASE_URL` and `PRISM_CHAT_SECRET`: see [MOVING.md](MOVING.md). Without them everything stays in the folder on this computer, as before.
