"""Clicks through the Email Outreach page in a real browser: the unfinished mail, errors under the boxes, Undo, Back, the last
look before a send, dropped and pasted lists, Find, compact rows and phone width. The mail server and the AI are pretend.

    python devtools/webchat/selfcheck_mail_page.py [write|rest] [folder for screenshots]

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


def worker():
    """The customer's copy, with nothing in it that can reach the internet by mail."""
    import selfcheck_front
    import server
    real = server.make_chat

    def make(home):
        app, chat = real(home)
        import core_bridge as CB
        from addons.email import listcheck, server_send

        def send_bulk(cfg, recipients, subject, body, files, delay=0, *, on_progress=None, should_stop=lambda: False, **kw):
            for i, r in enumerate(recipients, 1):
                with open(os.path.join(home, "went.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps([r["email"], subject]) + "\n")
                if on_progress:
                    on_progress(i, len(recipients), r["email"], True, "")
            return [r["email"] for r in recipients], []

        def refuse(route, data):
            raise server_send.ServerSendError("no server in this check")
        CB.mailer.send_bulk = send_bulk
        CB.mailer.verify = lambda cfg: ""
        import server_mail
        server_mail.on = lambda: bool(os.environ.get("HOSTED_MAIL"))     # this check is of Prism on a person's own computer, which sends directly
        server_send.set_transport(refuse)
        listcheck.mail_domain_status = lambda domain: listcheck.OK
        return app, chat
    server.make_chat = make
    selfcheck_front.fake_worker()


if len(sys.argv) > 1 and sys.argv[1] == "worker":
    worker()
    sys.exit()

home = os.environ["PRISM_CHAT_HOME"] = os.environ["HOME"] = tempfile.mkdtemp(prefix="prism-mailpage-")
import front                                                                       # noqa: E402
from playwright.sync_api import sync_playwright                                    # noqa: E402

os.environ["FAKE_KEYS"] = json.dumps({front.keyformat.normalise(KEY): ["inbox", "email", "marketing", "leads", "reel"]})
PARTS = ("write", "rest")
PART = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in PARTS else ""
SHOTS = sys.argv[-1] if len(sys.argv) > 1 and sys.argv[-1] not in PARTS else ""
LIST = "Name,Email\nAsha,asha@x.test\nRavi,ravi@x.test\n"
DROP = """([name, text]) => { const t = new DataTransfer(); t.items.add(new File([text], name));
  for (const e of ['dragover', 'drop']) document.querySelector('main').dispatchEvent(new DragEvent(e, { dataTransfer: t, bubbles: true, cancelable: true })); }"""
PASTE = """([sel, text]) => { const t = new DataTransfer(); t.setData('text/plain', text);
  document.querySelector(sel).dispatchEvent(new ClipboardEvent('paste', { clipboardData: t, bubbles: true, cancelable: true })); }"""


def went():
    found = [os.path.join(d, "went.jsonl") for d, _s, names in os.walk(home) if "went.jsonl" in names]
    return [json.loads(line)[0] for line in open(found[0], encoding="utf-8")] if found else []


def main(page, url):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)
    wait, js = page.wait_for_timeout, page.evaluate
    shot = lambda name: SHOTS and page.screenshot(path=os.path.join(SHOTS, name + ".png"))
    dialog = lambda: page.locator("dialog[open]").last
    click = lambda root, name: (root.get_by_role("button", name=name, exact=True).first.click(), wait(400))
    page.goto(url)
    js("k=>fetch('/login',{method:'POST',headers:{'X-Login':'1'},body:JSON.stringify({key:k})}).then(r=>r.status)", KEY)
    page.goto(url + "/mail")
    page.locator(".empty button").wait_for(timeout=30000)
    js("""() => api('accounts_save', {accounts: ['s', 't'].map(n => ({address: n + '@aarav.test', password: 'x', host: 'smtp.aarav.test', port: 587, active: true}))})""")
    globals()["part_" + PART](page, js, wait, shot, dialog, click, url)
    assert not errors, errors


def part_write(page, js, wait, shot, dialog, click, url):
    main_ = page.locator("main")
    why = lambda name: page.locator(f"label:has([data-f='{name}']) .why:not(.soft)")
    page.goto(url + "/mail#write"); page.reload(); page.locator("#send").wait_for(); wait(700)
    # Send with nothing written says what is needed under each box, first one with the cursor
    page.locator("#send").click(); wait(700); shot("m1_errors")
    assert [why(n).count() for n in ("to", "subject", "body")] == [1, 1, 1] and js("document.activeElement.id") == "to" and not page.locator("dialog[open]").count()
    page.locator("#subject").fill("New catalogue"); assert not why("subject").count() and why("body").count()
    click(main_, "Write it for me"); why("goal").wait_for()
    page.locator("#body").fill("Dear {name}, see {company}.")
    # half an address is said, once the box is left
    page.locator("#to").fill("asha@, kiran@x.test"); page.locator("#body").click(); wait(700)
    assert "asha@" in page.locator("#unread").inner_text(); page.locator("#to").fill("kiran@x.test")
    # dropped list, dropped file, cells pasted from a sheet
    js(DROP, ["people.csv", LIST]); page.locator("#people tbody tr").nth(1).wait_for()
    js(DROP, ["offer.pdf", "%PDF-1.4"]); page.locator("#files .chip").wait_for()
    js(PASTE, ["#to", "Meera\tmeera@x.test\nDev, Mr\tdev@x.test"]); wait(700)
    assert page.locator("#people tbody tr").count() == 4 and "Dev, Mr" in page.locator("#people").inner_text(), page.locator("#people").inner_text()
    js(PASTE, ["#body", "Rate\t10\na@b.test\t2"]); wait(400); assert page.locator("#people tbody tr").count() == 4, "a table pasted in the message is not a list"
    # Undo
    page.locator("#people tbody input").first.check(); click(main_, "Remove selected"); assert page.locator("#people tbody tr").count() == 3
    page.locator("#toast .undo").click(); wait(300); assert page.locator("#people tbody tr").count() == 4
    click(main_, "Clear the list"); assert not page.locator("#people tr").count(); page.locator("#toast .undo").click(); wait(300)
    page.locator("#files .chip button").click(); assert not page.locator("#files .chip").count(); page.locator("#toast .undo").click(); wait(300); assert page.locator("#files .chip").count() == 1
    # it saves itself; a reload brings it all back, and leaving does not ask
    page.wait_for_function("document.getElementById('saved').textContent.startsWith('Saved')"); shot("m2_write")
    page.reload(); page.locator("#people tbody tr").nth(3).wait_for(); wait(300); shot("m3_again")
    assert page.locator("#subject").input_value() == "New catalogue" and page.locator("#files .chip").count() == 1 and main_.get_by_text("Carrying on from").count()
    page.locator("#subject").fill("New catalogue 2026"); click(page.locator("#tabs"), "Overview"); wait(700)
    assert main_.get_by_text("Not sent yet: “New catalogue 2026”").count(); page.reload(); wait(900); click(main_, "Carry on writing"); wait(500)
    assert page.locator("#subject").input_value() == "New catalogue 2026"
    # a failed save says so, and leaving then asks
    page.route("**/mail/draft", lambda r: r.fulfill(json={"ok": False, "error": "no room"}))
    page.locator("#subject").fill("Changed"); page.wait_for_function("document.getElementById('saved').textContent.startsWith('Not saved')")
    click(page.locator("#tabs"), "Sent"); assert "Leave without saving" in dialog().inner_text(); click(dialog(), "Cancel")
    page.unroute("**/mail/draft"); page.locator("#subject").fill("New catalogue 2026"); page.wait_for_function("document.getElementById('saved').textContent.startsWith('Saved')")
    # Clear all and Undo; Start again is the same
    click(main_, "Clear all"); wait(600); assert page.locator("#subject").input_value() == "" and js("api('draft').then(r => r.draft)") is None
    page.locator("#toast .undo").click(); wait(700); assert page.locator("#subject").input_value() == "New catalogue 2026"
    # the last look: the warnings, the mail itself, a test from there; "Not yet" sends nothing
    page.locator("#subject").click(); page.keyboard.press("ControlOrMeta+Enter"); dialog().get_by_text("The addresses look right").wait_for(); wait(400); shot("m4_review")
    text = dialog().inner_text()
    assert "Review" in text and "{company}" in text and "1 person has no name" in text and "Dear Asha" in text and "offer.pdf" in text, text
    dialog().locator("select").select_option("1"); wait(400); assert "Dear Ravi" in dialog().inner_text()
    click(dialog(), "Send me a test"); dialog().get_by_text("Test sent to").wait_for(); assert went() == ["s@aarav.test"]
    click(dialog(), "Not yet"); assert went() == ["s@aarav.test"]
    page.locator("#body").fill("Dear {name}, see it."); page.locator("#to").fill("")
    # the daily limit is said under its own box, inside the closed "Pace and limits", which opens
    page.route("**/mail/look", lambda r: r.fulfill(json={"ok": True, "reply": {"ready": False, "why": "limit", "button": "Daily limit reached", "wrong": [["per_day", "used up"]]}}))
    page.locator("#send").click(); why("per_day").wait_for(); assert page.locator("#paceCard details[open]").count()
    page.unroute("**/mail/look"); page.locator("#paceCard input[type=number]").first.fill("0.5"); wait(700)
    page.locator("#send").click(); dialog().get_by_text("What they will get").wait_for(); click(dialog(), "Yes, send"); page.wait_for_function("view === 'home'")
    page.wait_for_function("api('job').then(r => r.job && !r.job.running)"); wait(1800)
    assert went() == ["s@aarav.test", "asha@x.test", "ravi@x.test", "meera@x.test", "dev@x.test"], went()
    assert js("api('draft').then(r => r.draft)") is None; page.reload(); wait(900); assert not main_.get_by_text("Not sent yet").count()


def part_rest(page, js, wait, shot, dialog, click, url):
    main_, tabs, where = page.locator("main"), page.locator("#tabs"), lambda: js("location.hash")
    page.reload(); wait(900)
    # Back and Forward go between the pages; a reload stays
    click(tabs, "Sent"); click(tabs, "Sending accounts"); wait(400); page.go_back(); wait(500); assert where() == "#sent" and main_.locator("input[type=search]").count()
    page.go_back(); wait(500); assert where() == "#home"; page.go_forward(); wait(500); assert where() == "#sent"; page.reload(); wait(900); assert where() == "#sent"
    # accounts: errors under the right box of the right card, Undo, and leaving asks
    click(tabs, "Sending accounts"); wait(500); page.locator("[data-f='1:port']").fill("abc"); click(main_, "Save"); wait(400); shot("m5_account")
    assert page.locator("label:has([data-f='1:port']) .why").count() == 1
    click(tabs, "Overview"); assert "Leave without saving" in dialog().inner_text(); click(dialog(), "Cancel"); assert where() == "#accounts"
    page.go_back(); wait(400); click(dialog(), "Cancel"); assert where() == "#accounts"
    page.locator("[data-f='1:port']").fill("587"); main_.get_by_role("button", name="Remove", exact=True).nth(1).click(); wait(300); assert not page.locator("[data-f='1:port']").count()
    page.locator("#toast .undo").click(); wait(300); assert page.locator("[data-f='1:address']").input_value() == "t@aarav.test"
    click(main_, "Save"); wait(700); assert where() == "#home" and not page.locator("dialog[open]").count()
    # reminders: errors, autosave, a dropped list, Undo that keeps the person, and a removal that happens when you leave
    click(tabs, "Deadline reminders"); wait(500); page.get_by_label("Email", exact=True).fill("a@"); click(main_, "Add person"); wait(300)
    assert page.locator(".why").count() == 1 and page.get_by_label("Email", exact=True).input_value() == "a@"; click(main_, "Switch on"); wait(400)
    assert page.locator("label:has([data-f=subject]) .why").count() == 1; page.locator("[data-f=subject]").fill("Payment due"); page.wait_for_function("document.getElementById('saved').textContent.startsWith('Saved')")
    js(DROP, ["late.csv", "Name,Email,Deadline\nAsha,asha@x.test,05/12/2030\nRavi,ravi@x.test,06/12/2030\n"]); page.locator(".remt tbody tr").nth(1).wait_for()
    count = lambda: js("api('reminders').then(r => r.people.length)")
    page.locator(".remt tbody input[type=checkbox]").first.check(); click(main_, "Remove selected"); wait(400); assert page.locator(".remt tbody tr").count() == 1 and count() == 2
    page.locator("#toast .undo").click(); wait(500); assert page.locator(".remt tbody tr").count() == 2; shot("m6_reminders")
    page.locator(".remt tbody input[type=checkbox]").first.check(); click(main_, "Remove selected"); wait(300); page.reload(); wait(1200); assert count() == 1
    # Find, shortcuts, compact rows
    page.keyboard.press("ControlOrMeta+k"); wait(500); page.keyboard.type("ravi"); wait(700); assert dialog().get_by_text("ravi@x.test").count(); shot("m7_find")
    dialog().locator("input").fill("compact"); page.keyboard.press("Enter"); wait(300); assert js("document.body.classList.contains('dense')"); page.reload(); wait(900); assert js("document.body.classList.contains('dense')")
    page.keyboard.press("?"); wait(300); assert "New email" in dialog().inner_text(); page.keyboard.press("Escape"); page.keyboard.press("n"); wait(700); assert where() == "#write"
    # every page on a computer and a phone: fits, every control has a name, and is big enough to touch
    bad = """w => [...document.querySelectorAll('header button, header, #bottom button, main button, main input, main select, main textarea')].filter(n => n.checkVisibility()).flatMap(n => {
      const r = n.getBoundingClientRect(), t = (n.ariaLabel || n.innerText || n.title || n.placeholder || (n.labels && n.labels[0] && n.labels[0].innerText) || '').trim();
      return [!t && 'no name', w < 760 && n.matches('button, input:not([type=checkbox]), select') && r.height < 43.5 && 'small ' + r.height].filter(Boolean).map(x => x + ': ' + n.outerHTML.slice(0, 120)); })"""
    for width, height in ((1280, 860), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        for name in ("home", "write", "reminders", "accounts", "sent"):
            js("n => show(n)", name); wait(700); shot(f"m8_{width}_{name}")
            assert js("document.documentElement.scrollWidth - innerWidth") <= 0, (width, name)
            assert not js(bad, width), (width, name, js(bad, width))
    assert page.locator("#bottom button").count() == 5 and page.locator("#bottom .cur").inner_text().strip() == "Sent" and not page.locator("#tabs").is_visible()


if __name__ == "__main__" and not PART:
    runs = [subprocess.Popen([sys.executable, os.path.abspath(__file__), part] + ([SHOTS] if SHOTS else [])) for part in PARTS]
    sys.exit(max(run.wait(timeout=180) for run in runs))
elif __name__ == "__main__":
    door = front.Front(home, worker=[sys.executable, os.path.abspath(__file__), "worker"])
    srv = front.ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = srv.server_address[1]
    srv.RequestHandlerClass = front.handler(door, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")
        except Exception:
            browser = p.chromium.launch()
        main(browser.new_page(viewport={"width": 1280, "height": 860}), f"http://127.0.0.1:{port}")
        browser.close()
    print(PART + ": ALL CHECKS PASSED", flush=True)
    door.close()
    os._exit(0)                         # the server threads may still be writing; do not wait for them
