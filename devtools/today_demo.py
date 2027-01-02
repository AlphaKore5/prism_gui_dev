"""Open Prism, on Prism Today, with made-up data, without touching your real Prism.

    python devtools/today_demo.py

Everything it reads and writes is in a new temporary folder: HOME is pointed
there before Prism is imported. Nothing is sent and nothing goes online.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sample_data(folder: str, today: date | None = None) -> dict:
    """A small manufacturer's register, sent mail and unpaid bills, written the
    way Inquiry writes them. Returns the settings that point at them."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import core_bridge as CB
    from addons.inquiry import receivables

    today = today or date.today()
    register = CB.get_register()
    paths = CB.get_mailflow().Paths(folder)

    def row(number, who, email, what, qty, status, value="", quoted_days_ago=None, notes=""):
        r = register.blank_row()
        r.update({"Inquiry no": number, "Customer": who, "Email": email, "Product asked": what, "Quantity": qty,
                  "Status": status, "Quotation value": value, "Notes": notes})
        if quoted_days_ago is not None:
            when = today - timedelta(days=quoted_days_ago)
            r["Quotation no"] = "APW/26-27/%s" % number[-4:]
            r["Quotation date"] = when.strftime("%d-%m-%Y")
            r["Last contact"] = when.strftime("%d-%m-%Y")
        return r

    rows = [
        row("INQ-0128", "Shah Traders", "nilesh@shahtraders.example", "Flat bar 40 mm", "500", register.CONVERTED,
            "41300", 26),
        row("INQ-0131", "Mehta Engineering", "purchase@mehtaeng.example", "L bracket, 12 mm", "160",
            register.CONVERTED, "68000", 20),
        row("INQ-0139", "Narmada Pumps", "stores@narmadapumps.example", "L bracket, 12 mm", "120", register.QUOTED,
            "39100", 6),
        row("INQ-0143", "Vishwa Valves", "accounts@vishwa.example", "Spacers, mild steel", "40", register.QUOTED,
            "12800", 1),
        row("INQ-0146", "Kiran Pumps", "purchase@kiranpumps.example", "16 mm flange", "50", register.NEW,
            notes="auto-quote held: no price for a 16 mm flange"),
        # names a rate-list code and a quantity, so Prism can quote it
        row("INQ-0147", "Mehta Engineering", "purchase@mehtaeng.example", "L bracket BR-12 x 200", "200",
            register.NEW),
    ]
    os.makedirs(folder, exist_ok=True)
    rates = os.path.join(folder, "rates.csv")
    with open(rates, "w", encoding="utf-8") as f:
        f.write("Code,Description,Unit,Rate\nBR-12,L bracket 12 mm,nos,310\n")
    register.save(rows, paths.register_csv)

    worklist = CB.get_worklist()
    for number, kind, who, days in [("INQ-0139", "quotation", "stores@narmadapumps.example", 6),
                                    ("INQ-0143", "quotation", "accounts@vishwa.example", 1)]:
        from datetime import datetime, time
        worklist.log_sent(folder, kind, to=who, subject="Our quotation", inquiry_no=number,
                          when=datetime.combine(today - timedelta(days=days), time(10, 15)))

    book = receivables.Book()
    for who, number, amount, billed_days_ago, credit, email in [
            ("Shah Traders", "2041", "41300", 42, 30, "nilesh@shahtraders.example"),
            ("Jay Industries", "2036", "22900", 36, 30, "accounts@jayind.example"),
            ("Mehta Engineering", "2038", "68000", 20, 23, "purchase@mehtaeng.example"),
            ("Kiran Pumps", "2044", "54500", 6, 15, "purchase@kiranpumps.example")]:
        receivables.add_invoice(book, party=who, ref_no=number, amount=amount, email=email,
                                on=today - timedelta(days=billed_days_ago), credit_days=credit, today=today)
    paid = receivables.add_invoice(book, party="Umiya Engineering", ref_no="2031", amount="31000",
                                   on=today - timedelta(days=33), credit_days=30, today=today)
    receivables.record_payment(paid, "31000", today)
    book.invoices[0].reminders, book.invoices[0].last_reminded = 1, today - timedelta(days=5)
    receivables.save(folder, book)

    # A made-up account so that Send is offered. devtools never sends: see main().
    sender = {"address": "sales@aaravprecision.example", "password": "not-a-real-password",
              "host": "smtp.example", "port": 587}
    return {"display_name": "Ravi Patel", "today": {"on": True}, "email": {**sender, "accounts": [sender]},
            "inquiry": {"folder": folder, "company": "Aarav Precision Works", "followup_days": 3,
                        "rate_list": rates, "terms": {"gst_percent": 18, "validity_days": 15,
                                                      "payment": "50% advance, rest before dispatch",
                                                      "delivery": "12 days"}}}


def build(home: str):
    """The whole app, open on Prism Today, with everything it reads and writes
    under `home`. Returns (app, window). The caller has pointed HOME there."""
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "devtools"))
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    import core_bridge as CB
    if not CB.config.CONFIG_PATH.lower().startswith(home.lower()):
        raise SystemExit("Not starting: this would have used your real Prism settings.")

    import ai_server
    import paths
    import plans
    import theme
    from addons.inquiry import jobs
    from widgets import today_drawings

    def pretend(cfg, recipients, subject, body, files):
        """Nothing leaves this computer in the demo."""
        print("DEMO: would send", repr(subject), "to", ", ".join(r["email"] for r in recipients))
        return [r["email"] for r in recipients], []

    jobs.deliver = today_drawings.deliver = pretend
    # The demo has no mailbox to read, so it says the mail is up to date, and
    # it sends at any hour: otherwise "Just do it" would show nothing at night.
    jobs.needs_mail = lambda cfg, now: False
    from agentkit import rules
    rules._good_time = lambda settings, moment: True
    os.environ["PRISM_WHATSAPP_DEMO"] = "1"        # made-up chats, never the real server
    theme.load_fonts()
    theme.apply_palette(app)
    with open(paths.resource("style.qss"), encoding="utf-8") as f:
        app.setStyleSheet(f.read().replace("%ASSETS%", paths.resource("assets").replace(os.sep, "/")))
    CB.config.save(sample_data(os.path.join(home, "Inquiries")))
    _demo_licence(home, list(plans.FEATURES))

    from main_window import MainWindow
    # no first-run wizard, and nothing that calls a server
    ai_server.warm_up = lambda *a, **k: None
    for name in ("_first_run", "_start_licence_timer", "_start_quiet_update_timer", "_warm_heavy_imports"):
        setattr(MainWindow, name, lambda self, *a, **k: None)
    window = MainWindow()
    window.setWindowTitle("Prism — made-up data, nothing is really sent")
    _demo_old_quote(os.path.join(home, "Inquiries"))
    _demo_drawing(CB.config.load())
    _demo_sales(CB.config.load())
    window.today_panel.files.add(_demo_files(home))
    window.today_panel.files.refresh()
    window._show_screen("today")
    panel = window.today_panel
    panel.desk.hold = timedelta(minutes=2)          # two minutes instead of ten, so you can watch it
    panel.timer.start(5_000)
    return app, window


def _demo_old_quote(folder: str) -> None:
    """A quotation from before, so Prism can say what was charged last time."""
    path = os.path.join(folder, "old quotes")
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "APW-25-26-0087.csv"), "w", encoding="utf-8") as f:
        f.write("Quotation no,APW/25-26/0087\nDate,14-03-2026\n\n"
                "Sr,Description,HSN,Quantity,Unit,Rate,Amount,Rate source\n"
                "1,16 mm flange,7307,40,nos,480.00,19200.00,entered by hand\n")


def _demo_drawing(cfg: dict) -> None:
    """An enquiry that came with a floor plan, measured as Prism would. Two of
    its rates are already known, so one question is left to answer."""
    import ezdxf

    import core_bridge as CB
    from addons.boq.agent import AGENT as boq, rate_key
    from addons.inquiry.agent import AGENT as inquiry
    from agentkit.drafts import Drafts

    folder = cfg["inquiry"]["folder"]
    register, paths = CB.get_register(), CB.get_mailflow().Paths(folder)
    rows = register.load(paths.register_csv)
    row = register.blank_row()
    row.update({"Inquiry no": "INQ-0150", "Customer": "Patel Constructions", "Email": "site@patelcon.example",
                "Product asked": "Walls, doors and windows as per drawing", "Status": register.NEW})
    register.save(rows + [row], paths.register_csv)
    where = paths.folder_for("INQ-0150")
    os.makedirs(where, exist_ok=True)

    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = 6                 # metres
    space = drawing.modelspace()
    for start, end in (((0, 0), (12, 0)), ((12, 0), (12, 8)), ((12, 8), (0, 8)), ((0, 8), (0, 0))):
        space.add_line(start, end, dxfattribs={"layer": "WALLS"})
    for name, places in (("DOOR-900", ((2, 0), (9, 8), (0, 4))), ("WINDOW-1200", ((4, 8), (7, 0), (12, 3), (12, 6)))):
        drawing.blocks.new(name).add_line((0, 0), (1, 0))
        for place in places:
            space.add_blockref(name, place)
    drawing.saveas(os.path.join(where, "Patel ground floor.dxf"))

    told = Drafts(folder)
    told.tell(rate_key("WALLS", "m"), "1450")
    told.tell(rate_key("DOOR-900", "nos"), "6200")
    for key, files in boq.to_make(cfg, inquiry.arrived_files(cfg)):
        boq.make(cfg, key, files)


def _demo_sales(cfg: dict) -> None:
    """Saved leads and a deal, mails that went out, and a reminder that did not."""
    import paths
    import send_ledger
    from addons.email import reminders
    from addons.leads import contacts, deals
    from prospector.models import Lead

    where = paths.user_dir("leads", "contacts")
    people = [Lead(name="Anil Desai", title="Purchase Manager", company="Desai Fabricators", email="anil@desaifab.example"),
              Lead(name="Meera Joshi", title="Plant Head", company="Joshi Castings", email="meera@joshicast.example")]
    contacts.save(where, people, via="save")
    contacts.add_task(where, people[0], "Call about the L bracket quote", date.today().isoformat())
    deals.add(where, "L bracket order", "Desai Fabricators", 420000, stage="Proposal", next_step="Call Thursday")
    for subject, who in (("Our flanges, for your next order", "anil@desaifab.example"),
                         ("Our flanges, for your next order", "meera@joshicast.example")):
        send_ledger.record(cfg, to=[{"email": who, "name": ""}], subject=subject, body="", sent=[who], failed=[],
                           attachments=[])

    def late(data):
        person = reminders.new_person("Vishwa Valves", "accounts@vishwa.example", "05-12-2026")
        person["state"], person["error"] = reminders.FAILED, "The mail server refused the address."
        data["people"].append(person)

    reminders.update(cfg, late)


def _demo_files(home: str) -> str:
    """A few made-up papers, so the bar has files to find."""
    folder = os.path.join(home, "Customer files")
    os.makedirs(folder, exist_ok=True)
    for name, words in (
            ("PO 7781 Mehta Engineering.txt", "Purchase order 7781\nFrom: Mehta Engineering\n"
             "L bracket BR-12, 200 nos\nContact: Hiren Mehta, 98250 12345"),
            ("Narmada Pumps drawing notes.txt", "Narmada Pumps\nDrawing NP-204 revision B\nL bracket 12 mm, "
             "zinc plated"),
            ("Rate notes 2026.csv", "Item,Rate\nBR-12 L bracket,310\nFlat bar 40 mm,82")):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(words)
    return folder


def _demo_licence(home: str, features: list) -> None:
    """A licence that only this run believes: signed with a key made on the spot."""
    import time

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    import licensing
    import mint
    from licensing import device, keys, store

    folder = os.path.join(home, "demo-licence")
    os.makedirs(folder, exist_ok=True)
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    licensing.user_dir = lambda *a, **k: folder
    keys.public_keys = lambda: {"demo": public}
    device.reset_cache()
    now = int(time.time())
    claims = {"kid": "demo", "sub": "lic_demo", "cust": "Aarav Precision Works", "plan": "trial", "kind": "trial",
              "feat": features, "seats": 1, "dev": device.fingerprint(folder)[0], "iat": now, "nbf": now,
              "exp": now + 86400, "lend": now + 86400, "grace": 0}
    store.save(folder, {"token": mint.sign(claims, private), "license_id": "lic_demo", "last_seen_utc": now})
    licensing.reload()


def _stay_offline() -> None:
    """Refuse any connection that would leave this computer."""
    import socket

    real = socket.socket.connect

    def connect(sock, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError("The demo does not use the internet.")
        return real(sock, address)

    socket.socket.connect = connect


def main() -> int:
    home = tempfile.mkdtemp(prefix="prism-today-demo-")
    os.environ["HOME"] = os.environ["USERPROFILE"] = home
    os.environ["PRISM_TODAY"] = "1"
    _stay_offline()
    app, window = build(home)
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
