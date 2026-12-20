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
.venv/bin/python devtools/webchat/server.py
```

Windows:

```bash
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python devtools\webchat\server.py
```

The page opens at http://127.0.0.1:8765/. Keep the terminal window open while testing.
To stop it, press Ctrl+C. Next time, run only the last line.

## 2. Fill in your details (once)

Press the buttons in the first message. Type keys and passwords **in the boxes**, never in the chat line.

| Button | What to give |
|---|---|
| Add Prism key | Your own Prism licence key. It uses one device seat and your credits. |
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

While the page is open, Prism also checks mail every 20 minutes and tells you. You can change the time on the Email Inquiries screen.

## 4. Email outreach

Put **only your own addresses** in the list. Sending is real.

| You do | Prism does |
|---|---|
| Type `mail my customers about our new catalogue` | Asks for the list |
| Upload a CSV with `email,name` (the **Attach list** button) | Counts the addresses |
| Type `yes` (or **Write the sample mail**) | Writes one sample mail |
| Press **Attach a file** (optional) | Sends that file with every mail |
| Press **Change it**, then type what to change | Rewrites the sample |
| Type `yes` (or **Good, make 5 versions**) | Shows 5 versions |
| Type `yes` (or **Approve all**) | First time: asks daily limit and gap |
| Type `yes` | Sends |
| Press **How far?** or **Stop** | Progress, or stops after the current mail |

## 5. WhatsApp and leads (not tested yet)

These are built but nobody has run them with a real key. Please report what happens.

| You type | Prism does |
|---|---|
| `show whatsapp chats` | Lists chats from the last 24 hours, with a suggested reply you approve before it goes |
| `find buyers in Vadodara` | Asks first (it uses credits), then lists search results. Email addresses are found in the Prism app, not here |

## 6. Look and do things yourself

Click a name in the left menu (Email Inquiries, Email Outreach, Settings…) to see the lists and use the buttons without chatting.
BOQ, Gerber, STEP, History, Artifacts and Prism Today are locked: they are not on the web yet.

## 7. Good to know

- Your data is in the `PrismChat` folder in your home folder, separate from the installed Prism. The mail password is saved there.
- To start fresh, stop the server and delete that folder.
- One person per computer. It is not a hosted website.
- If a quantity looks doubtful ("2 dozen", "1.5 thousand"), Prism asks you instead of guessing.

## 8. Reporting a problem

Send: what you typed, what Prism answered (a screenshot), what you expected, and the last lines in the terminal.
Remove customer names and never include your key or password.
