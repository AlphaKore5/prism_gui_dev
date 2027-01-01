# Put the web version on Render

Everyone opens one link on a phone or computer and types their own Prism key.

- **WhatsApp** opens with the key alone (the key's plan must include it).
- **Everything else is in beta testing** and also asks for the beta password: Prism Today (chat, approvals, calendar, reports, people, posts and settings), Email Inquiries, Email Outreach and Leads. The server refuses them without it, not only the page.
- The beta password is `PRISM_TEAM_PASSWORD`. Give it only to people who test those parts. Changing it locks them again and leaves WhatsApp signed in.
- To release a part, name its paths in `released()` in `front.py`.

**To keep the data without a disk, and to move to another account later, add a database: [MOVING.md](MOVING.md).**

**Free plan without a database: only for a short WhatsApp test.** Chats, contacts and campaigns live on Prism's own server, so they are safe. But the free site sleeps after 15 minutes, takes about a minute to wake, asks for the login again, and forgets everything else (setup answers, mailbox, leads, chat with Prism Today). Mail cannot be sent, and daily work stops while it sleeps. For the free plan: in step 4 choose Free, and skip step 6.

## Steps
1. Open dashboard.render.com and press **New → Web Service**.
2. Choose the repository `AlphaKore5/prism_gui_dev`.
3. Fill in:
   - Name: `prism-web-team`
   - Language: **Docker**
   - Branch: `feat/prism-chat-web`
   - Region: Singapore, or the one your licence server uses
   - Dockerfile Path: `devtools/webchat/Dockerfile`
   - Leave Root Directory empty
   Free also blocks the mail ports (25, 465, 587), so on this site every mail leaves from Prism's paid server (server_mail.py); the key needs Email Outreach.
4. Compute plan: **1 CPU, 2 GB** ($25 a month) for full use, about 8 people. **Free** for the WhatsApp test, one or two people.
5. Environment variables: add `PRISM_TEAM_PASSWORD`, 12 letters or more. Type it on Render only, never in the code or a chat.
6. **Advanced → Add disk**: mount path `/data`, size 10 GB ($2.50 a month). Not possible on Free. Without a disk or a database everything is lost at each update. With a database you need no disk.
7. Press **Deploy**. The first time takes several minutes.
8. When it says Live, open the `https://….onrender.com` link on a phone. Type a Prism key: WhatsApp opens. "← Prism" there leads to the parts in beta testing.

## If it does not start (see Logs)
- "PRISM_TEAM_PASSWORD must be set": step 5.
- "PRISM_CHAT_SECRET": see MOVING.md. It must be the same one as before.
- "The engine folder prism_terminal is empty": Render did not fetch the submodule. Send us the log.
- The page says 403: add the variable `PRISM_WEB_HOST` with the site's name, without `https://`.

## Know before testing
- It is real: mails and WhatsApp messages go out, credits are spent, and daily work runs all day.
- Each Prism key uses one device seat for this site, also after it sleeps.
- A push to the branch updates the site. With a database everyone stays logged in; without one they log in again, and their data stays only if there is a disk.
- Before customers use it: a login for each person, backups, and the passwords' secret kept apart from the disk.
- To stop paying: Settings → Delete the service. This also deletes the disk and its data.
