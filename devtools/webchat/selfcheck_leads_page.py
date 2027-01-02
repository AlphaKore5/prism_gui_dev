"""Clicks through the Leads page in a real browser. The people, the credits and every paid lookup are pretend.

    python devtools/webchat/selfcheck_leads_page.py [work|tabs] [folder for screenshots]
    python devtools/webchat/selfcheck_leads_page.py demo [port]        # the same sample, to try by hand

The two parts are independent; with none named they run side by side.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
KEY = "PRSM-11111-11111-11111-1111K"
RATES = {"people_search": 3, "company_lookup": 1, "domain_lookup": 1, "email_find": 2, "email_verify": 1, "signals": 1, "ai_qualify": 1, "ai_draft": 1}


def seed():
    from addons.leads import accounts, contacts, deals, sequences
    from prospector.models import Lead
    import identity
    import workspace
    import core_bridge as CB
    where = lambda name: workspace.member_dir(identity.current()["mid"], CB.config.load(), "leads", name)
    folder = where("contacts")
    if os.path.exists(os.path.join(folder, "contacts.json")):
        return
    names = ["Asha Patel", "Ravi Shah", "Kunal Desai", "Divya Mehta", "Priya Nair", "Imran Sheikh", "Meera Joshi", "Arjun Rao", "Neha Gupta", "Vikram Singh",
             "Sana Khan", "Rohit Verma"]
    firms = [("Patel Fabrication", "Manufacturing", "Rajkot, India"), ("Shah Tools", "Machinery", "Ahmedabad, India"), ("Desai Press Works", "Automotive", "Pune, India"),
             ("Mehta Plastics", "Plastics", "Surat, India")]
    titles = ["Purchase Manager", "Founder", "Head of Procurement", "Plant Head"]
    leads = []
    for i, name in enumerate(names):
        firm, industry, place = firms[i % 4]
        site = firm.split()[0].lower() + ".test"
        leads.append(Lead(name=name, title=titles[i % 4], company=firm, industry=industry, email=f"{name.split()[0].lower()}@{site}" if i % 3 else "",
                          phone=f"+91 98250 000{i:02d}" if i % 2 else "", extra={"location": place, "website": site}))
    leads[11].title = "Buyer <img src=x onerror=window.hacked=1>"           # words from the web must never run
    contacts.save(folder, leads, via="import")
    contacts.set_stage(folder, leads[1], "Interested")
    contacts.add_task(folder, leads[2], "Call about the L bracket rate", "2026-01-05")
    accounts.save(where("accounts"), [{"name": f, "website": f.split()[0].lower() + ".test", "industry": i, "location": p, "headcount": "51-200"} for f, i, p in firms], via="save")
    deals.add(folder, "Yearly bracket order", "Shah Tools", 450000)
    sequences.add(folder, "Three polite mails")


def worker():
    """The customer's copy, with nothing in it that can spend a credit or reach the internet."""
    import selfcheck_front
    import server
    real = server.make_chat

    def make(home):
        app, chat = real(home)
        seed()
        import requests
        from prospector import gateway

        def pool(path, body):
            op = path.rsplit("/", 1)[-1]
            with open(os.path.join(home, "asked.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps([op, {k: v for k, v in body.items() if k not in ("license_id", "device_fp")}]) + "\n")
            if op == "status":
                return {"balance": 500, "rates": {k: {"credits": v, "label": k} for k, v in RATES.items()}, "ready": {}}
            if op == "usage":
                return {"rows": [], "total": 0}
            return {"result": {}, "charged": 0, "balance": 500}

        def refuse(*a, **k):
            raise requests.ConnectionError("no internet in this check")
        import mirror
        plain = mirror.Mirror.tree

        def tree(self):                                 # what the desktop's screen shows, asked of its own controls, to compare the page with
            out = plain(self)
            if os.path.exists(os.path.join(home, "want")):
                from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit
                words = []
                for w in self.root.findChildren(QAbstractButton) + self.root.findChildren(QLineEdit) + self.root.findChildren(QLabel):
                    if w.isVisible() and w.width() > 1 and w.parent().width() > 1 and w.objectName() != "qt_spinbox_lineedit":
                        full = getattr(w, "full", None) or getattr(w, "full_text", None)
                        words.append([type(w).__name__, full() if callable(full) else w.text(), getattr(w, "placeholderText", str)(), w.toolTip()])
                self.root.grab().save(os.path.join(home, "desktop.png"))
                with open(os.path.join(home, "desktop.json"), "w", encoding="utf-8") as f:
                    json.dump(words, f)
                os.remove(os.path.join(home, "want"))
            return out
        mirror.Mirror.tree = tree
        gateway.set_transport(pool)
        gateway._auth_body = lambda **extra: {"license_id": "x", "device_fp": "x", **extra}
        requests.Session.request = refuse
        return app, chat
    server.make_chat = make
    selfcheck_front.fake_worker()


if len(sys.argv) > 1 and sys.argv[1] == "worker":
    worker()
    sys.exit()

home = os.environ["PRISM_CHAT_HOME"] = os.environ["HOME"] = tempfile.mkdtemp(prefix="prism-leadspage-")
import front                                                                       # noqa: E402

os.environ["FAKE_KEYS"] = json.dumps({front.keyformat.normalise(KEY): ["inbox", "email", "marketing", "leads", "reel"]})


def serve(port=0):
    door = front.Front(home, worker=[sys.executable, os.path.abspath(__file__), "worker"])
    srv = front.ThreadingHTTPServer(("127.0.0.1", port), None)
    srv.RequestHandlerClass = front.handler(door, srv.server_port)
    return door, srv


if len(sys.argv) > 1 and sys.argv[1] == "demo":
    _door, srv = serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8776)
    print(f"Leads demo: http://127.0.0.1:{srv.server_port}/leads  key {KEY}  data {home}", flush=True)
    srv.serve_forever()
    sys.exit()

import glob                                                                        # noqa: E402
import re                                                                          # noqa: E402

from playwright.sync_api import sync_playwright                                    # noqa: E402

PARTS = ("work", "tabs")
PART = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in PARTS else ""
SHOTS = sys.argv[-1] if len(sys.argv) > 1 and sys.argv[-1] not in PARTS else ""
TABS = ("people", "companies", "buyers", "sessions", "lists", "searches", "sequences", "analytics", "deals", "today", "stats")
tidy = lambda t: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t.replace("&&", "&"))).strip().lower()


def main(page, url):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)
    page.goto(url)
    page.evaluate("k=>fetch('/login',{method:'POST',headers:{'X-Login':'1'},body:JSON.stringify({key:k})}).then(r=>r.status)", KEY)
    page.on("response", lambda r: r.status >= 400 and errors.append(f"{r.status} {r.url}"))
    page.on("console", lambda m: m.type == "error" and "Failed to load" not in m.text and errors.append(m.text))
    page.goto(url + "/leads")
    page.locator(".n-resultRow").nth(11).wait_for(timeout=30000)
    globals()["part_" + PART](page, url)
    log = open(glob.glob(os.path.join(home, "spaces", "*", "worker.log"))[0], encoding="utf-8").read()
    assert "Traceback" not in log, log[-3000:]
    assert not errors, errors


def part_work(page, url):
    wait, js = page.wait_for_timeout, page.evaluate
    shot = lambda name: SHOTS and page.screenshot(path=os.path.join(SHOTS, name + ".png"))
    B = lambda name, root=page: root.get_by_role("button", name=name, exact=True).first
    dialog = lambda: page.locator("dialog[open]").last
    rows = page.locator(".n-resultRow")
    count = lambda n: page.wait_for_function("n => document.querySelectorAll('.n-resultRow').length === n", arg=n)
    # import a sheet: the file comes from the browser
    B("Import").click(); page.locator(".menu button").first.click(); shot("l1_import")
    with page.expect_download() as got:
        B("Download sample template", dialog()).click()
    assert got.value.suggested_filename.endswith(".csv")
    B("Select CSV File", dialog()).click()
    with page.expect_file_chooser() as chooser:
        B("Choose a file", dialog()).click()
    chooser.value.set_files({"name": "people.csv", "mimeType": "text/csv", "buffer": b"Name,Email,Company,Title\nTara Iyer,tara@iyer.test,Iyer Forgings,Buyer\nOm Jain,om@jain.test,Jain Castings,Owner\n"})
    B("Import", dialog()).click(); count(2); page.get_by_text("Imported 2 contacts").wait_for(); shot("l2_imported")
    page.get_by_role("button", name="Clear all").first.click(); count(14)
    # words from the web are only words
    assert page.get_by_text("onerror=window.hacked").count() and js("window.hacked") is None
    # search, filter by a pasted list of titles, clear
    page.get_by_placeholder("Search people").fill("shah"); count(3); page.get_by_placeholder("Search people").fill(""); count(14)
    js("""() => { const e = document.querySelector("[placeholder='Add a job title']"), t = new DataTransfer(); t.setData('text/plain', 'Founder, Owner'); e.focus();
      e.dispatchEvent(new ClipboardEvent('paste', { clipboardData: t, bubbles: true, cancelable: true })); }""")
    count(4); page.get_by_role("button", name="Clear all").first.click(); count(14)
    # take one off, and back; the question is the desktop's own, and nothing behind it can be pressed meanwhile
    rows.filter(has_text="Kunal Desai").locator("input").click(); B("Remove").click(); dialog().get_by_text("Take this person off the list?").wait_for(); shot("l3_ask")
    js("() => { const b = [...document.querySelectorAll('main .k-button')].find(b => b.textContent === 'Clear selection'); return ask('act', { do: 'click', i: b._n.i }); }"); wait(500)
    assert page.get_by_text("1 selected").count(), "a control behind a question was pressed"
    B("Yes", dialog()).click(); count(13); B("Undo").click(); count(14)
    # stage from the More menu; export comes down as a file and no folder of ours is named
    rows.filter(has_text="Asha Patel").locator("input").click(); page.get_by_text("1 selected").wait_for(); page.get_by_role("button", name="More", exact=True).nth(1).click(); page.locator(".menu button", has_text="Replied").click()
    rows.filter(has_text="Asha Patel").get_by_text("Replied").wait_for()
    if not page.get_by_text("1 selected").count():
        rows.filter(has_text="Asha Patel").locator("input").click()
    with page.expect_download() as got:
        B("Export").click()
    assert b"Asha Patel" in open(got.value.path(), "rb").read()
    page.get_by_text("Exported 1 lead").wait_for(); said = page.locator("main").inner_text(); assert "spaces" not in said and "/" not in said.split("Exported 1 lead")[1].split("\n")[0], said[:300]
    # the table: a row opens its person; a row that is no longer there does not
    B("Table").click(); page.locator(".k-table tbody tr").nth(5).wait_for(); shot("l4_table")
    js("() => { const e = document.querySelector('.k-table'); return ask('act', { do: 'cell', i: e._n.i, r: 0, c: 1, words: ['someone else'] }); }")
    page.get_by_text("The list changed just now").wait_for(); assert not page.locator(".on-top").count()
    page.locator(".k-table td.pic", has_text="Ravi Shah").click(); page.locator(".on-top", has_text="Contact information").wait_for(); shot("l5_person")
    page.locator(".on-top").get_by_role("button", name="Close").first.click(); B("List").click()
    # a deal: add, win it for a price
    js("open('deals')"); B("New deal").click(); dialog().locator("input").first.fill("Flange order"); B("Add deal", dialog()).click()
    page.get_by_text("Flange order").wait_for(); B("Move").click(); page.locator(".menu button", has_text="Won").click()
    dialog().locator("input").fill("90000"); dialog().locator("input").blur(); wait(300); B("OK", dialog()).click(); page.get_by_text(re.compile("won this month ₹90")).wait_for(); shot("l6_deals")
    # Back goes to the tab before; a reload stays
    page.go_back(); page.wait_for_function("location.hash === '#people'"); rows.first.wait_for()
    js("open('stats')"); page.wait_for_function("location.hash === '#stats'"); page.reload(); page.get_by_text("Win rate").wait_for()
    # nothing paid was looked up
    asked = [json.loads(line)[0] for line in open(glob.glob(os.path.join(home, "spaces", "*", "asked.jsonl"))[0], encoding="utf-8")]
    assert set(asked) <= {"status", "usage", "offers"}, asked


def part_tabs(page, url):
    wait, js = page.wait_for_timeout, page.evaluate
    space = glob.glob(os.path.join(home, "spaces", "*"))[0]
    for tab in TABS:                                    # every button, box and word on the desktop's screen is on the page
        js("t => open(t)", tab); wait(500)
        open(os.path.join(space, "want"), "w").close()
        js("ask('see')"); wait(300)
        assert not os.path.exists(os.path.join(space, "want"))
        here = tidy(js("""() => [...document.querySelectorAll('main, main *')].map(e => [e === document.querySelector('main') ? e.textContent : '', e.placeholder, e.title, e.ariaLabel, e.value].filter(Boolean).join(' ')).join(' ')"""))
        missing = [w for w in json.load(open(os.path.join(space, "desktop.json"), encoding="utf-8")) if not all(tidy(t) in here for t in w[1:3]) or not any(w[1:3]) and w[3] and tidy(w[3]) not in here]
        assert not missing, (tab, missing[:8])
        assert SHOTS == "" or page.screenshot(path=os.path.join(SHOTS, f"l7_{tab}.png"))
    bad = """() => [...document.querySelectorAll('main button, main input, main select, main textarea')].filter(n => n.offsetParent).filter(n => !(n.ariaLabel || n.innerText || n.title || (n.labels && n.labels[0] && n.labels[0].innerText) || '').trim()).map(n => n.outerHTML.slice(0, 140))"""
    for width in (1280, 390):
        page.set_viewport_size({"width": width, "height": 844}); wait(600)
        for tab in TABS:
            js("t => open(t)", tab); wait(350)
            assert js("document.documentElement.scrollWidth - innerWidth") <= 0, (width, tab)
            assert not js(bad), (width, tab, js(bad))
    # from Prism Today: the menu, the words, and back
    page.set_viewport_size({"width": 1400, "height": 860}); page.goto(url + "/"); page.locator("nav button[data-page=leads]").wait_for()
    reply = js("fetch('/text', { method: 'POST', headers: { 'X-Prism': TOKEN }, body: JSON.stringify({ text: 'open my deals' }) }).then(r => r.json())")
    assert reply.get("leads") == {"tab": "deals"}, reply
    js("r => openLeads(r)", reply["leads"]); frame = page.frame_locator("#leadsFrame"); frame.get_by_text("Open pipeline").wait_for(timeout=20000)
    js("openLeads({ tab: 'companies' })"); frame.get_by_placeholder("Search companies").wait_for()
    frame.get_by_role("button", name="← Prism Today").click(); page.locator("#home").wait_for()


if __name__ == "__main__" and not PART:
    runs = [subprocess.Popen([sys.executable, os.path.abspath(__file__), part] + ([SHOTS] if SHOTS else [])) for part in PARTS]
    sys.exit(max(run.wait(timeout=180) for run in runs))
elif __name__ == "__main__":
    door, srv = serve()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")
        except Exception:
            browser = p.chromium.launch()
        main(browser.new_page(viewport={"width": 1440, "height": 900}), f"http://127.0.0.1:{srv.server_port}")
        browser.close()
    print(PART + ": ALL CHECKS PASSED", flush=True)
    door.close()
    os._exit(0)
