"""Clicks through the Email Inquiries page in a real browser. The customers, the mailbox and the sending are pretend.

    python devtools/webchat/selfcheck_inq_page.py [quote|setup] [folder for screenshots]
    python devtools/webchat/selfcheck_inq_page.py demo [port]

The two parts are independent; with none named they run side by side.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
KEY = "PRSM-11111-11111-11111-1111K"


def seed(home):
    import core_bridge as CB
    cfg = CB.config.load()
    inq = cfg.setdefault("inquiry", {})
    if inq.get("company"):
        return
    reg, history, lists = CB.get_register(), CB.get_history(), CB.get_worklist()
    root = os.path.join(home, "chat", "Inquiries")
    paths = CB.get_mailflow().Paths(root)
    inq.update(company="Aarav Precision", signature="Ravi, Aarav Precision", folder=root, rate_list=os.path.join(HERE, "samples", "price-list.csv"),
               accounts=[{"address": "sales@aarav.test", "password": "x", "host": "imap.example", "port": 993, "active": True}],
               terms={"payment": "50% advance", "delivery": "10 days", "validity": "30 days"})
    cfg.setdefault("email", {})["accounts"] = [{"address": "sales@aarav.test", "password": "x", "host": "smtp.example", "port": 587, "active": True}]
    CB.config.save(cfg)
    ago, year, rows = (lambda n: date.today() - timedelta(days=n)), reg.fy_label(), []

    def add(n, customer, address, product, quantity, days, **more):
        r = reg.blank_row()
        r.update({"Inquiry no": f"INQ/{year}/{n:04d}", "Customer": customer, "Email": address, "Product asked": product, "Quantity": quantity,
                  "Date received": ago(days).strftime("%d-%m-%Y"), "Status": "New", **more})
        r["Folder"] = paths.folder_for(r["Inquiry no"])
        os.makedirs(r["Folder"], exist_ok=True)
        history.append(r["Folder"], "Inquiry received", body=product)
        rows.append(r)
        return r
    add(1, "Patel Fabrication", "asha@patel.test", "L bracket 12 mm", "200 nos", 0)
    add(2, "Shah Tools", "ravi@shah.test", "Flange 16 mm", "500 nos", 1)
    reg.mark_quoted(add(3, "Desai Press Works", "kunal@desai.test", "Shaft 25 mm x 300 mm", "40 nos", 6), f"QTN/{year}/0001", "59000", ago(5))
    r = add(4, "Mehta Plastics", "divya@mehta.test", "L bracket 12 mm", "1000 nos", 9)
    reg.mark_quoted(r, f"QTN/{year}/0002", "365800", ago(8))
    reg.note_counter(r, reg.money("330000"))
    r = add(5, "Sheikh Engineering", "imran@sheikh.test", "Shaft 25 mm x 300 mm", "20 nos", 20)
    reg.mark_quoted(r, f"QTN/{year}/0003", "29500", ago(19))
    reg.mark_converted(r, "PO-7781", reg.money("29500"))
    add(6, "Bose Engineering", "tara@bose.test", "BR-12 200 nos, FL-16 100 nos", "", 0)
    reg.save(rows, paths.register_csv)
    lists.append(root, "replies", [{"message_id": "<m4@mehta>", "inquiry_no": f"INQ/{year}/0004", "from_name": "Divya Mehta", "from_addr": "divya@mehta.test",
                                    "subject": "Re: Quotation", "body": "Your rate is high. We can do 3,30,000 all inclusive.", "intent": "negotiating", "date": ago(1).isoformat()}])


def worker():
    import selfcheck_front
    import server
    real = server.make_chat

    def make(home):
        app, chat = real(home)
        import core_bridge as CB
        import requests

        def note(name, value):
            with open(os.path.join(home, name), "a", encoding="utf-8") as f:
                f.write(json.dumps(value, default=str) + "\n")

        def send(cfg, people, subject, body, files, **kw):
            note("sent.jsonl", {"to": [p["email"] for p in people], "subject": subject, "body": body, "files": [os.path.basename(str(x)) for x in files or []]})
            return [p["email"] for p in people], []

        def check(quiet=False):                         # a slow reader of the mailbox that ends by moving its bookmark
            import copy
            import time
            from inq_web import merge
            cfg = chat.cfg()
            before = copy.deepcopy(cfg)
            time.sleep(1.5)
            cfg["inquiry"]["accounts"][0]["state"] = {"last_uid": 77}
            chat.save(merge(before, cfg, CB.config.load()))
            reg, rows = CB.get_register(), chat.rows()
            r = reg.blank_row()
            r.update({"Inquiry no": f"INQ/{reg.fy_label()}/{len(rows) + 1:04d}", "Customer": "Nair Auto", "Email": "priya@nair.test", "Product asked": "Flange 16 mm",
                      "Quantity": "10 nos", "Date received": date.today().strftime("%d-%m-%Y"), "Status": "New"})
            reg.save(rows + [r], chat.paths().register_csv)
            note("checked.jsonl", 1)
            return {"text": "1 new enquiry: Nair Auto", "buttons": []}

        def refuse(*a, **k):
            raise requests.ConnectionError("no internet in this check")
        CB.mailer.send_bulk = send
        CB.ai_client.chat = lambda role, prompt, **k: "Dear Divya, we can hold the quality and deliver in 7 days."
        chat.check = check
        requests.Session.request = refuse
        seed(home)
        return app, chat
    server.make_chat = make
    selfcheck_front.fake_worker()


if len(sys.argv) > 1 and sys.argv[1] == "worker":
    worker()
    sys.exit()

home = os.environ["PRISM_CHAT_HOME"] = os.environ["HOME"] = tempfile.mkdtemp(prefix="prism-inqpage-")
import front                                                                       # noqa: E402

os.environ["FAKE_KEYS"] = json.dumps({front.keyformat.normalise(KEY): ["inbox", "email", "marketing", "leads", "reel"]})


def serve(port=0):
    door = front.Front(home, worker=[sys.executable, os.path.abspath(__file__), "worker"])
    srv = front.ThreadingHTTPServer(("127.0.0.1", port), None)
    srv.RequestHandlerClass = front.handler(door, srv.server_port)
    return door, srv


if len(sys.argv) > 1 and sys.argv[1] == "demo":
    _door, srv = serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8772)
    print(f"Inquiries demo: http://127.0.0.1:{srv.server_port}/inquiries  key {KEY}  data {home}", flush=True)
    srv.serve_forever()
    sys.exit()

import glob                                                                        # noqa: E402
import re                                                                          # noqa: E402

from playwright.sync_api import sync_playwright                                    # noqa: E402

PARTS = ("quote", "setup")
PART = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in PARTS else ""
SHOTS = sys.argv[-1] if len(sys.argv) > 1 and os.path.isdir(sys.argv[-1]) else ""
if not PART:
    runs = [subprocess.Popen([sys.executable, os.path.abspath(__file__), p, *([SHOTS] if SHOTS else [])]) for p in PARTS]
    sys.exit(max(r.wait() for r in runs))


def lines(name):
    path = glob.glob(os.path.join(home, "spaces", "*", name))
    return [json.loads(x) for x in open(path[0], encoding="utf-8")] if path else []


def merges():
    from inq_web import merge
    base = {"a": 1, "in": {"x": 1, "boxes": [{"address": "p@x", "state": 1}, {"address": "q@x"}]}, "gone": 1}
    mine = {"a": 2, "in": {"x": 1, "boxes": [{"address": "p@x", "state": 1, "host": "h"}, {"address": "q@x"}]}, "new": 3}
    disk = {"a": 1, "in": {"x": 9, "boxes": [{"address": "p@x", "state": 5}, {"address": "r@x"}]}, "gone": 1, "chat": 4}
    assert merge(base, mine, disk) == {"a": 2, "in": {"x": 9, "boxes": [{"address": "p@x", "state": 5, "host": "h"}, {"address": "r@x"}]}, "new": 3, "chat": 4}
    assert merge(base, base, disk) == disk and merge(disk, mine, disk)["a"] == 2


def tools(page):
    return (lambda name, root=page: root.locator("button:visible", has_text=re.compile("^" + re.escape(name) + "$")).first, lambda: page.locator("dialog[open]").last,
            lambda n: SHOTS and page.screenshot(path=os.path.join(SHOTS, n + ".png")))


def part_quote(page):
    B, dialog, shot = tools(page)
    page.get_by_text("Patel Fabrication").first.click()
    B("Prepare a quotation").click()
    page.get_by_text("₹73,160.00").wait_for()                                      # 200 x 310 + 18 %
    B("Cancel", dialog()).click()
    dialog().wait_for(state="hidden")
    page.keyboard.press("Escape")
    page.locator("._Scrim").click(position={"x": 5, "y": 300}) if page.locator("._Scrim").count() else None
    page.get_by_text("Bose Engineering").first.click()                             # two codes in one mail: the lines can be typed over
    B("Prepare a quotation").click()
    cells = page.locator("dialog td.typed input")
    cells.first.wait_for()
    shot("q1_lines")
    qty = page.get_by_label(re.compile("Qty.*line 2")).first
    assert qty.input_value() == "100", qty.input_value()
    qty.fill("50")
    qty.press("Enter")
    page.get_by_text("₹1,05,020.00").first.wait_for()                              # (200 x 310 + 50 x 540) + 18 %
    B("Send it", dialog()).click()
    page.get_by_text("Send this quotation to tara@bose.test").wait_for()
    assert not lines("sent.jsonl"), "sent before Yes"
    shot("q2_ask")
    B("Yes", dialog()).click()
    page.get_by_text("Sent. The register now shows").wait_for()
    B("OK", dialog()).click()
    dialog().wait_for(state="hidden")
    sent = lines("sent.jsonl")
    assert len(sent) == 1 and sent[0]["to"] == ["tara@bose.test"] and sent[0]["files"], sent
    page.goto(url + "/inquiries#client")
    page.reload()
    row = page.locator("tr", has_text="Bose Engineering")
    row.get_by_text("Quoted").wait_for()
    row.get_by_text("Quoted").click()
    shot("q3_client")
    assert "/spaces/" not in page.locator("body").inner_text()
    page.goto(url)                                                                 # from Prism Today: one enquiry, opened by its number
    page.evaluate("no => openInquiries({ record: no })", row_number(6))
    frame = page.frame_locator("#inqFrame")
    frame.locator(".InquiryDrawer").get_by_text("Bose Engineering").first.wait_for(timeout=20000)
    page.evaluate("openInquiries({ tab: 'payments' })")
    frame.get_by_text("Add an invoice").first.wait_for()


def row_number(n):
    import core_bridge as CB
    return f"INQ/{CB.get_register().fy_label()}/{n:04d}"


def part_setup(page):
    merges()
    B, dialog, shot = tools(page)
    B("Check my mail now").click()                                                 # reads for a while; the owner changes a setting meanwhile
    page.get_by_text("Reading your mail").wait_for()
    B("Setup").click()
    tab = lambda n: dialog().get_by_role("tab").nth(n).click()                     # noqa: E731
    tab(1)
    files = dialog().locator("input[readonly]:visible")
    files.first.wait_for()
    assert files.first.input_value() == "price-list.csv" and home not in dialog().inner_text(), files.first.input_value()
    assert dialog().locator("input[type=text]:not([readonly]):visible").count() == 0, "a path can be typed"
    shot("s1_files")
    tab(3)
    dialog().get_by_text("a sender Prism already recognises").wait_for()
    assert "this computer" not in dialog().inner_text(), dialog().inner_text()
    tab(2)
    dialog().get_by_placeholder("as it should appear on the quotation").fill("Aarav Tools")
    page.wait_for_timeout(1800)                                                    # the mail check ends under the open window
    shot("s2_terms")
    dialog().get_by_placeholder("who quotations are signed by").fill("Meera")     # typed, then straight to another tab and Save: nothing is lost
    tab(4)
    B("Save", dialog()).click()
    dialog().wait_for(state="hidden")
    cfg = json.load(open(glob.glob(os.path.join(home, "spaces", "*", ".prism", "config.json"))[0], encoding="utf-8"))
    box = cfg["inquiry"]["accounts"][0]
    assert box["state"] == {"last_uid": 77} and box["address"] == "sales@aarav.test", box
    assert cfg["inquiry"]["company"] == "Aarav Tools" and cfg["inquiry"]["signature"] == "Meera" and cfg["inquiry"]["terms"]["payment"] == "50% advance", cfg["inquiry"]
    page.get_by_text("Nair Auto").first.wait_for()                                 # what the check found is on the board
    assert len(lines("checked.jsonl")) == 1
    old = os.path.join(home, "old.csv")                                            # a list brought in may name any folder of the server
    with open(old, "w", encoding="utf-8") as f:
        f.write("Inquiry no,Customer,Email,Product asked,Status,Folder\nOLD-1,Khan Tools,a@khan.test,Shaft,New," + home + "\n")
    page.goto(url + "/inquiries#client")
    page.reload()
    with page.expect_file_chooser() as chosen:
        B("Bring in an old list (CSV)…").click()
        page.locator("dialog[open] button", has_text="Choose").first.click() if not page.locator("input[type=file]").count() else None
    chosen.value.set_files(old)
    page.get_by_text("Added 1 row").wait_for()
    B("OK", dialog()).click()
    import csv
    kept = next(r for r in csv.DictReader(open(glob.glob(os.path.join(home, "spaces", "*", "chat", "Inquiries", "**", "inquiries.csv"), recursive=True)[0], encoding="utf-8-sig"))
                if r["Customer"] == "Khan Tools")
    assert kept["Folder"] == "", kept["Folder"]
    for width in (390, 768, 1366):                                                 # nothing wider than the screen, on any view
        page.set_viewport_size({"width": width, "height": 844})
        for view in ("pipeline", "client", "mail", "payments"):
            page.goto(f"{url}/inquiries#{view}")
            page.reload()
            page.locator(".n-inquiryViews, .k-stack").first.wait_for()
            page.wait_for_timeout(500)
            wide = page.evaluate("document.documentElement.scrollWidth")
            assert wide <= width, (view, wide, width)
            shot(f"v{width}_{view}")


door, srv = serve()
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}"
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(9000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        assert page.evaluate("k => fetch('/login', { method: 'POST', headers: { 'X-Login': '1' }, body: JSON.stringify({ key: k }) }).then(r => r.status)", KEY) == 200
        page.goto(url + "/inquiries")
        page.get_by_text("Patel Fabrication").first.wait_for(timeout=40000)
        try:
            globals()["part_" + PART](page)
        except Exception:
            SHOTS and page.screenshot(path=os.path.join(SHOTS, PART + "_stopped.png"))
            raise
        assert not errors, errors
        browser.close()
    print(PART + ": ALL CHECKS PASSED", flush=True)
finally:
    door.close()
