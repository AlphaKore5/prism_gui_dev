# The database, and moving the site to another account

With a database, everything a customer has is kept there: setup answers, mailbox, leads, people, enquiries, quotations,
sent mail, chat, reels, and who is logged in. The server can then be deleted and made again anywhere.
WhatsApp chats, contacts and campaigns are not in it: they stay on Prism's own WhatsApp server.

## Two settings carry everything
| Setting | What it is |
|---|---|
| `DATABASE_URL` | The address of the PostgreSQL database (Render, Neon, Supabase or any other). It has the password in it. |
| `PRISM_CHAT_SECRET` | A long sentence you make up, 20 letters or more. It locks everything in the database. |

**Keep a copy of both in a password manager. Without the secret nobody can read the data, not even us.**
Never put them in the code or a chat. Do not change the secret later: the site will refuse to start.

## First time
1. Make a PostgreSQL database, in the same region as the website. Free and without an end date: **Neon** (neon.com), region Singapore; press **Connect** and copy the address that starts with `postgresql://`. (Render's free one is deleted after 30 days.)
2. In the website's **Environment**, add `DATABASE_URL` and `PRISM_CHAT_SECRET`. Save, and let it deploy.
3. The tables are made by themselves. If the site has a disk with data on it, that data goes in too.

## Move the website to another account, same database
1. In the new account make the website as in RENDER.md, with the **same** `DATABASE_URL`, `PRISM_CHAT_SECRET` and `PRISM_TEAM_PASSWORD`.
   (A Render database: its Internal URL works only inside its own account and region. Use the External one from another account.)
2. Deploy. The new site asks the old one to save and stop, waits for it (about a minute at most), then opens with everything there.
3. Open the new link and log in: a new address asks once. The Prism key takes no extra device seat.
4. Delete the old website straight away. If nobody was using it, it can take ten minutes to notice, and both would do the daily work. Started again, it would take the site back.

## Move the database too
1. Stop the website (Render: **Suspend**), so nothing changes in between.
2. Copy it, with PostgreSQL's own tools: `pg_dump "OLD_ADDRESS" --schema=prism_web --no-owner --no-privileges | psql "NEW_ADDRESS"`
3. Put the new address in `DATABASE_URL` and start the website. Delete the old database only after you have looked.

The first command without the second half, saved to a file, is also a backup.

## Know this
- One website for each database. Two at once: the newest takes over and the other stops.
- Changes are saved every few seconds. If the server is cut off suddenly, the last few seconds can be lost.
- Files over 50 MB are not saved, and the log says so. Reels fill a small database first: about 60 in 1 GB if each is 15 MB.
- Neon's free plan counts running hours. The website lets the database sleep when no page is open and nothing changes; a page left open keeps it awake.
- To check all this on a database of its own: `python devtools/webchat/selfcheck_store.py`
