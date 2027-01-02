# Plan: one intern, many clients (the "Netflix" screen)

Status: first version built, 2 Jan 2027. In review; not released and not on the live server.

## What we want

- An intern opens Prism and sees all the clients they look after, like the profile screen on Netflix.
- They add a client once with that client's Prism licence key, then switch with a click.
- AlphaKore issues each intern a key from the licence console, and can stop it at any time.

## How it works for the intern

1. Install normal Prism. On the licence screen, type the **intern key**.
2. Prism opens the client screen instead of the normal window.
3. Press **Add client**, type the client's licence key. A tile appears with the client's name.
4. Click a tile: Prism opens as that client.
5. The bottom left of the window always shows which client is open. Press **Switch client** to change.

Customers see nothing new. The client screen only appears after an intern key is used.

## How it works for AlphaKore (licence console, new "Interns" page)

- Issue a key (shown once), see each intern's computer and clients.
- **Stop** an intern: their access to every client ends. **Start** brings it back.
- **New key** if one is lost or leaked. **Free computer** when they get a new laptop.
- Everything is written to the audit trail.

## Decisions

| Topic | Decision | Why |
|---|---|---|
| Keeping clients apart | Every client has its own Prism folder (settings, mailbox, contacts, WhatsApp, history, AI logins) | Nothing of one client can show up in another |
| Switching | Prism closes and reopens as the other client | The engine reads its folder once, at start. Swapping it live could mix two clients |
| Client's seats | An intern's computer does not use one of the client's paid seats | Otherwise a one-computer client would be locked out by our intern |
| Credits | Work is charged to the client whose tile is open | Same as today |
| One intern key | Works on one computer at a time | Stops key sharing |
| Files made | Desktop / Prism Clients / client name | The intern never mixes up two clients' files |
| Saved keys | One slot per client in the computer's password store | Before this, a second key would overwrite the first |

## Limits to know before giving it to interns

1. **Only the open client works.** Scheduled mails sent by the app, inbox checks and wake-up jobs of the other
   clients wait until that client is opened. Work the server sends by itself is not affected.
2. **The intern sees the client's licence key** when adding it. Stopping the intern ends their access, but a key
   they wrote down could still start a normal Prism if that client has a free seat. Replace those clients' keys
   when an intern leaves badly. Phase 2 removes this problem.
3. Stopping an intern: no client can be opened again from that moment while online. A client window that is already
   open can go on for up to about 30 minutes on the permission it already holds, and without internet for up to the
   licence's offline hours (24 by default).
4. Client data stays on the intern's computer. Use company laptops with a password and disk encryption. The client
   contract and the privacy policy must allow AlphaKore staff to handle the client's data.
5. Each client signs in to its own AI sites and mailbox the first time. Big helper downloads (video tools) may be
   repeated per client.

## Phases

- **Phase 1 (built):** client screen, add, switch, remove, sign out; Interns page in the console;
  seats not used; stop and start.
- **Phase 2 (suggested next):** assign clients to an intern from the console, so interns never see a client's key.
- **Phase 3:** what each intern did for each client (runs, mails, credits), and a "needs attention" mark on tiles.
- **Phase 4:** background work for clients that are not open.

## Before it goes live

- Server first: the new table and column, then the routes. Then an app release that has the client screen.
- Full test suite, selftest and the Windows run. Windows switching has not been tried yet.
