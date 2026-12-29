"""One list of people for every add-on: who Leads found, who was mailed, who is on WhatsApp, who wrote back.

Each screen still keeps its own files, exactly as in the application. This reads them (only what changed since the
last look) into one small SQLite file per customer, joins the records that are the same person, and remembers what
was sent to whom. Nothing is asked of any AI here, and nothing is ever sent from here.

The same person is: a shared e-mail address, profile link or Apollo id, or the same name at the same company, which is
the Leads screen's own rule. A phone number alone never joins two people: a company's number is on all its staff.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace

import licensing
import paths
import send_ledger
import setup_steps as S
from prospector.identity import keys_of, norm_email
from prospector.phones import normal_phone

OUT, IN = "out", "in"
NEVER = ("Do Not Contact", "Bad Data")          # stages of the Leads screen that mean: leave them alone
SCHEMA = """
create table if not exists people(id integer primary key, name text default '', title text default '', company text default '',
  place text default '', words text default '', stage text default '', blocked integer default 0, added text default '');
create table if not exists keys(key text primary key, person integer not null);
create index if not exists keys_person on keys(person);
create table if not exists addresses(person integer, kind text, value text, domain text default '', primary key(person, kind, value));
create index if not exists addresses_value on addresses(kind, value);
create index if not exists addresses_domain on addresses(domain);
create table if not exists sources(person integer, module text, ref text, primary key(module, ref, person));
create index if not exists sources_person on sources(person);
create table if not exists groups(name text, person integer, module text, primary key(module, name, person));
create table if not exists messages(id text primary key, person integer, channel text, way text, at text, subject text);
create index if not exists messages_person on messages(person, at);
create table if not exists answers(id text primary key, person integer, at text, sender text, address text, subject text, about text, file text, state text default 'new');
create table if not exists stamps(what text primary key, stamp text);
"""
_lock = threading.RLock()


def mobile(value, hint: str = "") -> str:
    """+91… for a number WhatsApp could reach, else "". Landlines and toll-free numbers are left out."""
    found = normal_phone(value, hint)
    return found[0] if found and found[1] in ("mobile", "unknown") else ""


def mobiles_of(lead) -> list:
    """A lead's own numbers. One a search found counts only when it is known to be a mobile; one from the owner's sheet is taken."""
    found = [p for p in (lead.extra or {}).get("phones") or () if isinstance(p, dict)]
    listed = {p.get("number") for p in found}
    out = [mobile(p.get("number"), "mobile") for p in found if p.get("kind") == "mobile"]
    if lead.phone and lead.phone not in listed:
        out.insert(0, mobile(lead.phone))
    return list(dict.fromkeys(n for n in out if n))


def _stamp(path: str) -> str:
    try:
        st = os.stat(path)
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return ""


class People:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with self.db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def db(self):
        with _lock:
            db = sqlite3.connect(self.path, timeout=20)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

    # ── writing ──────────────────────────────────────────────────────────
    def put(self, db, lead, module: str, ref: str, mobiles=(), stage: str = "", at: str = "") -> int:
        """This person's one record, made or filled in. Two records that turn out to be one person become one."""
        keys = sorted(keys_of(lead))
        numbers = [n for n in dict.fromkeys(mobiles) if n]
        if not keys and numbers:                        # a WhatsApp contact with only a number: known by it when just one person has it
            keys = ["p:" + numbers[0]]
            owners = [r[0] for r in db.execute("select distinct person from addresses where kind='mobile' and value=?", (numbers[0],))]
            if len(owners) == 1:
                db.execute("insert or ignore into keys values(?,?)", (keys[0], owners[0]))
        if not keys:
            return 0
        marks = ",".join("?" * len(keys))
        ids = [r[0] for r in db.execute(f"select distinct person from keys where key in ({marks}) order by person", keys)]
        if ids:
            who = ids[0]
            for other in ids[1:]:
                for table in ("keys", "addresses", "sources", "groups", "messages", "answers"):
                    db.execute(f"update or ignore {table} set person=? where person=?", (who, other))
                    db.execute(f"delete from {table} where person=?", (other,))
                db.execute("delete from people where id=?", (other,))
        else:
            who = db.execute("insert into people(added) values(?)", ((at or _now())[:16].replace("T", " "),)).lastrowid
        extra = lead.extra or {}
        row = dict(db.execute("select * from people where id=?", (who,)).fetchone())
        fresh = {"name": lead.name, "title": lead.title, "company": lead.company, "place": extra.get("location") or "", "words": lead.industry, "stage": stage}
        for col, value in fresh.items():                # Leads knows people best; the others only fill gaps
            value = str(value or "").strip()[:300]
            if value and value != row[col] and (not row[col] or module == "leads"):
                db.execute(f"update people set {col}=? where id=?", (value, who))
        db.executemany("insert or ignore into keys values(?,?)", [(k, who) for k in keys])
        others = extra.get("other_emails") if isinstance(extra.get("other_emails"), (list, tuple)) else ()
        own = "" if extra.get("email_check") == "invalid" else lead.email      # checked, and it bounces
        for email in dict.fromkeys(e for e in map(norm_email, (own, *others)) if e):
            db.execute("insert or ignore into addresses values(?,?,?,?)", (who, "email", email, S.member(email)))
        db.executemany("insert or ignore into addresses values(?,'mobile',?,'')", [(who, n) for n in numbers])
        db.execute("insert or ignore into sources values(?,?,?)", (who, module, ref))
        return who

    def wrote(self, ids, channel: str, subject: str, at: str = "") -> None:
        at = at or _now()
        with self.db() as db:
            db.executemany("insert or ignore into messages values(?,?,?,?,?,?)",
                           [(_id(channel, at, i, subject), i, channel, OUT, at, subject) for i in ids])

    def campaign_read(self, ident: str, stamp: str) -> bool:
        with self.db() as db:
            hit = db.execute("select stamp from stamps where what=?", ("wa:" + ident,)).fetchone()
        return bool(hit) and hit[0] == stamp

    def campaign(self, ident: str, subject: str, at: str, people: list, stamp: str = "") -> None:
        """A WhatsApp campaign's people, each written once however often it is read. people: [{phone, name, person?}]"""
        with self.db() as db:
            for p in people:
                number = mobile("+" + re.sub(r"\D", "", str(p.get("phone") or "")), "mobile")
                if not number:
                    continue
                who = p.get("person") or self.put(db, _lead(), "whatsapp", "contacts", [number])
                if p.get("name") and not re.fullmatch(r"[\d+ ]*", p["name"]):
                    db.execute("update people set name=? where id=? and name=''", (str(p["name"])[:300], who))
                db.execute("insert or ignore into messages values(?,?,?,?,?,?)", (_id("whatsapp", ident, number), who, "whatsapp", OUT, at, subject))
            if stamp:
                db.execute("insert or replace into stamps values(?,?)", ("wa:" + ident, stamp))

    def do_not_contact(self) -> set:
        """Every e-mail address of the people marked do not contact, or removed, in Leads."""
        with self.db() as db:
            return {r[0] for r in db.execute("select value from addresses join people on people.id=person where kind='email' and blocked=1")}

    def mailed(self, people: list, subject: str) -> None:
        """Mails handed to Prism's server: they are not in this computer's own sent list."""
        with self.db() as db:
            ids = [self.put(db, _lead(p.get("name"), p.get("email")), "outreach", "server") for p in people]
        self.wrote([i for i in ids if i], "email", subject)

    def set_group(self, name: str, ids, module: str) -> None:
        with self.db() as db:
            db.execute("delete from groups where module=? and name=?", (module, name))
            db.executemany("insert or ignore into groups values(?,?,?)", [(name, i, module) for i in ids])

    # ── reading what the screens have written ────────────────────────────
    def sync(self, cfg: dict, register_csv: str = "") -> None:
        with self.db() as db:
            seen = {r["what"]: r["stamp"] for r in db.execute("select * from stamps")}

            def changed(what: str, stamp: str) -> bool:
                if seen.get(what, "") == stamp:
                    return False
                db.execute("insert or replace into stamps values(?,?)", (what, stamp))
                return True
            if licensing.has("leads"):
                self._leads(db, cfg, changed)
            if licensing.has("email") and changed("sent", _stamp(send_ledger.path(cfg))):
                self._sent(db, cfg)
            if register_csv and licensing.has("inbox") and changed("register", _stamp(register_csv)):
                self._register(db, register_csv)

    def _leads(self, db, cfg, changed) -> None:
        import leads_web
        from addons.leads import contacts, removed, sessions
        book, runs = leads_web.folder(cfg, "contacts"), leads_web.folder(cfg, "sessions")
        gone_file = os.path.join(book, removed.FILE)
        moved = changed("contacts", _stamp(os.path.join(book, contacts.FILE)))
        if moved:
            db.execute("delete from sources where module='leads' and ref='contacts'")
            db.execute("delete from groups where module='leads'")
            db.execute("update people set stage=''")
            for c in contacts.list_contacts(book):
                who = self.put(db, c.lead, "leads", "contacts", mobiles_of(c.lead), c.stage, c.saved_at)
                db.executemany("insert or ignore into groups values(?,?,'leads')", [(name, who) for name in c.lists if who])
        if changed("sessions", _stamp(os.path.join(runs, sessions.INDEX))):
            now = {s["id"]: s for s in sessions.list_sessions(runs)}
            for (ref,) in db.execute("select distinct ref from sources where module='leads' and ref!='contacts'").fetchall():
                if ref not in now:
                    db.execute("delete from sources where module='leads' and ref=?", (ref,))
            for ref, s in now.items():
                if changed("session:" + ref, str(s.get("updated_at"))):
                    db.execute("delete from sources where module='leads' and ref=?", (ref,))
                    try:
                        people = sessions.load(runs, ref)["all_leads"]
                    except sessions.SessionStoreError:
                        continue                        # one damaged run must not hide the others
                    for lead in people:
                        self.put(db, lead, "leads", ref, mobiles_of(lead), at=str(s.get("created_at") or ""))
            moved = True
        if changed("removed", _stamp(gone_file)) or moved:
            db.execute(f"update people set blocked=(stage in ({','.join('?' * len(NEVER))}))", NEVER)
            db.executemany("update people set blocked=1 where id=(select person from keys where key=?)",
                           [(k,) for k in removed.keys(removed.list_removed(book))])

    def _sent(self, db, cfg) -> None:
        for e in send_ledger.load(cfg):
            went = {str(a).lower() for a in e.get("sent") or ()}
            at = f"{e.get('date', '')} {e.get('time', '')}".strip()
            for p in e.get("to") or ():
                address = norm_email(p.get("email"))
                key = _id("email", at, address, e.get("subject", ""))
                if address not in went or db.execute("select 1 from messages where id=?", (key,)).fetchone():
                    continue
                who = self.put(db, _lead(p.get("name"), address), "outreach", "sent", at=at)
                db.execute("insert or ignore into messages values(?,?,?,?,?,?)", (key, who, "email", OUT, at, e.get("subject", "")))

    def _register(self, db, path: str) -> None:
        import core_bridge as CB
        db.execute("delete from sources where module='inquiries'")
        for r in CB.get_register().load(path):
            lead = _lead(r.get("Contact person"), r.get("Email"), r.get("Customer"))
            self.put(db, lead, "inquiries", r.get("Inquiry no", ""), [mobile(r.get("Phone"))])

    def from_whatsapp(self, contacts: list) -> list:
        ids = []
        with self.db() as db:
            for c in contacts:
                number = mobile("+" + re.sub(r"\D", "", str(c.get("phone") or "")), "mobile")
                if number:
                    name = str(c.get("name") or "")
                    ids.append(self.put(db, _lead("" if re.fullmatch(r"[\d+ ]*", name) else name, c.get("email"), c.get("company")), "whatsapp", "contacts", [number]))
        return ids

    # ── choosing people ──────────────────────────────────────────────────
    def rows(self, ids) -> list:
        """The people with these ids, in this order, with their addresses and the last thing sent to them."""
        ids, out = list(dict.fromkeys(ids)), {}
        with self.db() as db:
            for n in range(0, len(ids), 500):
                part = ids[n:n + 500]
                marks = ",".join("?" * len(part))
                for r in db.execute(f"select * from people where id in ({marks})", part):
                    out[r["id"]] = {**dict(r), "email": "", "mobile": "", "wrote": None}
                for r in db.execute(f"select * from addresses where person in ({marks}) order by rowid", part):
                    if not out[r["person"]][r["kind"]]:
                        out[r["person"]][r["kind"]] = r["value"]
                for r in db.execute(f"select * from messages where person in ({marks}) and way='out' order by at", part):
                    out[r["person"]]["wrote"] = dict(r)
        return [out[i] for i in ids if i in out]

    def leads(self, find: str = "", ref: str = "") -> list:
        """Ids of the people Leads has, newest first, without those the owner removed. `find`: every word must be somewhere on the person."""
        sql = "select id, name, title, company, place, words from people where blocked=0 and id in (select person from sources where module='leads'" + (" and ref=?" if ref else "") + ")"
        words = find.casefold().split()
        with self.db() as db:
            return [r["id"] for r in db.execute(sql + " order by added desc, id", (ref,) if ref else ())
                    if all(w in " ".join(str(x) for x in tuple(r)[1:]).casefold() for w in words)]

    def newest_search(self) -> tuple:
        """(when, session) of the last search on either the Leads screen or the chat."""
        with self.db() as db:
            r = db.execute("select max(ref) from sources where module='leads' and ref!='contacts'").fetchone()   # a session's id starts with its time
        ref = r[0] or ""
        try:
            return datetime.strptime(ref[:15], "%Y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M:%S"), ref
        except ValueError:
            return "", ref

    def groups(self, module: str = "leads") -> dict:
        with self.db() as db:
            return {r[0]: r[1] for r in db.execute("select groups.name, count(*) from groups join people on people.id=person where module=? and blocked=0 group by groups.name order by groups.name", (module,))}

    def group(self, name: str, module: str = "leads") -> list:
        with self.db() as db:
            return [r[0] for r in db.execute("select person from groups join people on people.id=person where module=? and groups.name=? and blocked=0 order by person", (module, name))]

    def ids_of(self, leads) -> list:
        with self.db() as db:
            out = []
            for lead in leads:
                keys = sorted(keys_of(lead))
                r = db.execute(f"select person from keys where key in ({','.join('?' * len(keys))})", keys).fetchone() if keys else None
                out += [r[0]] if r else []
        return list(dict.fromkeys(out))

    def keys(self, ids) -> frozenset:
        with self.db() as db:
            return frozenset(r[0] for i in ids for r in db.execute("select key from keys where person=?", (i,)))

    def csv(self, ids) -> str:
        """The people with a mobile, as the file WhatsApp's own import reads."""
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["Name", "Mobile", "Email", "Company"])
        for p in self.rows(ids):
            if p["mobile"]:
                w.writerow([p["name"], p["mobile"].lstrip("+"), p["email"], p["company"]])
        return out.getvalue()

    # ── who wrote, and had we written first? ─────────────────────────────
    def wrote_to(self, address: str, until: str = "") -> dict | None:
        """The last thing sent to this person, or to someone else at their company, before `until`. None for a stranger."""
        address = norm_email(address)
        if not address:
            return None
        sql = ("select m.*, p.name, p.company from messages m join people p on p.id=m.person join addresses a on a.person=m.person "
               "where a.kind='email' and a.{}=? and m.way='out' and m.at<=? order by m.at desc limit 1")
        until = until or "9"
        with self.db() as db:
            hit = db.execute(sql.format("value"), (address, until)).fetchone()
            hit = hit or db.execute(sql.format("domain"), (S.member(address), until)).fetchone()
        return dict(hit) if hit else None

    def known_number(self, number: str) -> dict | None:
        """A lead, or someone written to, who has this WhatsApp number."""
        number = mobile("+" + re.sub(r"\D", "", str(number or "")), "mobile")
        if not number:
            return None
        with self.db() as db:
            ids = [r[0] for r in db.execute("select person from addresses where kind='mobile' and value=? and (person in (select person from messages where way='out') "
                                            "or person in (select person from sources where module='leads')) order by person", (number,))]
        return self.rows(ids[:1])[0] if ids else None

    def written_to(self) -> set:
        """Everyone mailed, as Email Inquiries lists customers: the company's domain, or the address itself at Gmail and the like."""
        with self.db() as db:
            return {r[0] for r in db.execute("select distinct a.domain from addresses a join messages m on m.person=a.person where a.kind='email' and m.channel='email' and m.way='out'")}

    # ── answers that are not an enquiry (yet) ────────────────────────────
    def answered(self, ident: str, about: dict, at: str, sender: str, address: str, subject: str, file: str) -> bool:
        with self.db() as db:
            return db.execute("insert or ignore into answers(id, person, at, sender, address, subject, about, file) values(?,?,?,?,?,?,?,?)",
                              (ident, about["person"], at, sender, address, subject, about["subject"], file)).rowcount > 0

    def answers(self, state: str = "new") -> list:
        with self.db() as db:
            return [dict(r) for r in db.execute("select * from answers where state=? order by at desc", (state,))]

    def answer(self, ident: str) -> dict | None:
        with self.db() as db:
            r = db.execute("select * from answers where id=?", (ident,)).fetchone()
        return dict(r) if r else None

    def settle(self, ident: str, state: str) -> None:
        with self.db() as db:
            db.execute("update answers set state=? where id=?", (state, ident))

    # ── one person's story ───────────────────────────────────────────────
    def find(self, words: str) -> list:
        """Ids whose name, company or address has all these words, those we have dealt with first."""
        parts = words.casefold().split()
        if not parts:
            return []
        with self.db() as db:
            rows = db.execute("select p.id, p.name || ' ' || p.company || ' ' || coalesce((select group_concat(value, ' ') from addresses where person=p.id), '') as text, "
                              "(select count(*) from messages where person=p.id) as n from people p order by n desc, id").fetchall()
        return [r["id"] for r in rows if all(w in r["text"].casefold() for w in parts)]

    def story(self, who: int) -> dict:
        with self.db() as db:
            return {"groups": [r[0] for r in db.execute("select name from groups where person=? and module='leads'", (who,))],
                    "sources": [(r[0], r[1]) for r in db.execute("select module, ref from sources where person=?", (who,))],
                    "messages": [dict(r) for r in db.execute("select * from messages where person=? order by at desc limit 10", (who,))],
                    "answers": [dict(r) for r in db.execute("select * from answers where person=? order by at desc limit 5", (who,))]}

    def counts(self) -> dict:
        with self.db() as db:
            one = lambda sql: db.execute(sql).fetchone()[0]
            return {"people": one("select count(*) from people where blocked=0"),
                    "email": one("select count(distinct person) from addresses join people on people.id=person where kind='email' and blocked=0"),
                    "mobile": one("select count(distinct person) from addresses join people on people.id=person where kind='mobile' and blocked=0"),
                    "wrote": one("select count(distinct person) from messages where way='out'"),
                    "answered": one("select count(distinct person) from answers")}

    def recent(self, n: int = 100) -> list:
        with self.db() as db:
            ids = [r[0] for r in db.execute("select p.id from people p left join messages m on m.person=p.id where blocked=0 group by p.id "
                                            "order by max(coalesce(m.at, ''), p.added) desc limit ?", (n,))]
        return self.rows(ids)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _id(*parts) -> str:
    return hashlib.sha256(json.dumps([str(p) for p in parts]).encode()).hexdigest()[:32]


def _lead(name="", email="", company=""):
    return SimpleNamespace(name=str(name or ""), title="", company=str(company or ""), email=str(email or ""), phone="", industry="", extra={})


_book: list = [None]


def book() -> People:
    """This customer's list (one program serves one Prism key)."""
    with _lock:
        if _book[0] is None:
            _book[0] = People(os.path.join(paths.user_dir("today"), "people.db"))
        return _book[0]
