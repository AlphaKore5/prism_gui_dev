"""Clicks through the WhatsApp page on sample data in a real browser: addresses and Back, unsaved work, Undo, quick tabs,
find, shortcuts, the campaign review, "Start here", and phone width. Nothing is sent to anyone.

    python devtools/webchat/selfcheck_wa_page.py [inbox|chat|editors|wide|phone|tablet] [folder for screenshots]

The parts are independent; with no part named they run side by side, each with its own sample data.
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

if len(sys.argv) > 1 and sys.argv[1] == "worker":
    import selfcheck_front
    selfcheck_front.fake_worker()
    sys.exit()

os.environ["PRISM_WHATSAPP_DEMO"] = "1"
home = os.environ["PRISM_CHAT_HOME"] = os.environ["HOME"] = tempfile.mkdtemp(prefix="prism-wapage-")
import front                                                                       # noqa: E402
from playwright.sync_api import sync_playwright                                    # noqa: E402

os.environ["FAKE_KEYS"] = json.dumps({front.keyformat.normalise(KEY): ["inbox", "email", "marketing", "leads", "reel"]})
MIC = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]       # a pretend microphone
PARTS = ("inbox", "chat", "editors", "wide", "phone", "tablet")
PART = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in PARTS else ""
SHOTS = sys.argv[-1] if len(sys.argv) > 1 and sys.argv[-1] not in PARTS else ""


def main(page, url):
    errors, calls = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: calls.append(r.url.split("/wa/")[1]) if "/wa/" in r.url else None)
    page.set_default_timeout(8000)
    wait, js = page.wait_for_timeout, page.evaluate
    shot = lambda name: SHOTS and page.screenshot(path=os.path.join(SHOTS, name + ".png"))
    dialog = lambda: page.locator("dialog[open]").last
    click = lambda root, name: (root.get_by_role("button", name=name, exact=True).first.click(), wait(500))
    where = lambda: js("location.hash")
    page.goto(url)
    js("k=>fetch('/login',{method:'POST',headers:{'X-Login':'1'},body:JSON.stringify({key:k})}).then(r=>r.status)", KEY)
    page.goto(url + "/wa")
    page.locator(".crow").first.wait_for(timeout=30000)
    wait(1500)
    kit = dict(page=page, js=js, wait=wait, shot=shot, dialog=dialog, click=click, where=where, calls=calls)
    globals()["part_" + PART](**kit)
    assert not errors, errors


def part_inbox(page, js, wait, shot, dialog, click, where, calls):
    # Start here, quick tabs, and whoever needs a person on top
    page.route("**/wa/campaigns/list", lambda r: r.fulfill(json={"ok": True, "reply": {"campaigns": []}}))          # someone who has not sent one yet
    js("go('inbox')"); page.locator(".guide-steps button").first.wait_for()
    assert page.locator(".guide-steps button").count() == 4 and page.locator(".guide-steps .done").count() == 3
    page.set_viewport_size({"width": 390, "height": 844}); wait(300); shot("0_phone_start"); page.set_viewport_size({"width": 1280, "height": 860}); shot("0_start")
    page.click(".guide .link"); assert not page.locator(".guide").count()
    page.unroute("**/wa/campaigns/list")
    shot("1_inbox")
    assert page.locator(".quick button").count() == 4
    click(page.locator(".quick"), page.locator(".quick button").nth(1).inner_text().replace("\n", ""))
    assert all("Needs a person" in t for t in page.locator(".crow").all_inner_texts())
    page.locator(".quick button").first.click(); wait(500)

    # a chat has an address; a reload and a typed draft both survive
    page.keyboard.press("j"); wait(900)
    page.locator(".crow").nth(1).click(); wait(900)
    chat = where()
    assert chat.startswith("#inbox/"), chat
    enabled = page.locator("#cedit").is_enabled()
    page.reload(); page.locator("#tmsgs").wait_for(); wait(1500)
    assert where() == chat and page.locator(".crow.cur").count() == 1, (where(), chat)
    if enabled:
        page.fill("#cedit", "half a reply")
        page.locator(".crow").first.click(); wait(700)
        page.locator(f".crow[data-id='{chat.split('/')[1]}']").click(); wait(700)
        assert page.input_value("#cedit") == "half a reply"
        page.fill("#cedit", "")
        page.click("#smile"); page.locator(".popmenu.emoji button").first.click(); wait(200)
        assert page.input_value("#cedit"); page.fill("#cedit", "")
    shot("2_chat")

    # Resolve can be undone for six seconds, and is not sent before that
    if page.locator("#tbar [data-do=resolve]").count():
        page.click("#tbar [data-do=resolve]"); wait(900)
        assert "Resolved" in page.locator("#tbar").inner_text() and "inbox/resolve" not in calls, (page.locator("#tbar").inner_text(), calls[-12:])
        page.click("#toast .undo"); wait(1500)
        assert where() == chat and "Resolved" not in page.locator("#tbar").inner_text()
        wait(6000); assert "inbox/resolve" not in calls
        page.click("#tbar [data-do=resolve]"); wait(7000); assert calls.count("inbox/resolve") == 1
    else:
        raise AssertionError("no Resolve button on the open chat")

    # Back, Forward and a typed address
    js("go('templates')"); wait(500); js("go('settings', {section:'team'})"); wait(700)
    page.go_back(); wait(700); assert js("current") == "templates", js("current")
    page.go_forward(); wait(700); assert where() == "#settings/team"
    js("location.hash='#contacts'"); wait(900); assert js("current") == "contacts"

    # a saved view brings the search and chip back; compact rows stay on after a reload
    page.locator("main .chips button", has_text="Opted out").first.click(); wait(600); some = page.locator(".ctable tbody tr").count()
    click(page.locator("main"), "Save this view"); click(dialog(), "Save"); assert "is needed" in dialog().locator("label .why").inner_text()
    dialog().locator("input").fill("Gone quiet"); click(dialog(), "Save"); wait(300)
    page.locator("main .chips button", has_text="All").first.click(); wait(600); assert page.locator(".ctable tbody tr").count() > some
    page.reload(); page.locator(".ctable tbody tr").first.wait_for(); wait(600)
    page.locator("main .chips button", has_text="Gone quiet").click(); wait(600); assert page.locator(".ctable tbody tr").count() == some; shot("10_views")
    click(page.locator("main"), "Remove this view"); page.locator("main .chips button", has_text="All").first.click(); wait(600)
    tall = page.locator(".ctable tbody tr").first.bounding_box()["height"]
    js("compactRows(true)"); assert page.locator(".ctable tbody tr").first.bounding_box()["height"] < tall - 6; shot("11_compact"); js("compactRows(false)")

    # Undo: nothing is deleted until the six seconds are over
    before = page.locator(".ctable tbody tr").count()
    page.locator(".ctable tbody input[type=checkbox]").first.check(); click(page.locator(".cbulk"), "Delete"); click(dialog(), "Delete"); wait(500)
    assert page.locator(".ctable tbody tr").count() == before - 1 and "contacts/delete" not in calls
    shot("3_undo")
    page.click("#toast .undo"); wait(900)
    assert page.locator(".ctable tbody tr").count() == before
    wait(6500); assert "contacts/delete" not in calls
    page.locator(".ctable tbody input[type=checkbox]").last.check(); click(page.locator(".cbulk"), "Delete"); click(dialog(), "Delete"); wait(7000)
    assert calls.count("contacts/delete") == 1 and page.locator(".ctable tbody tr").count() == before - 1


def part_chat(page, js, wait, shot, dialog, click, where, calls):
    # words as WhatsApp shows them, and nothing from a customer's text becomes part of the page
    shown = js("t => { const d = document.createElement('div'); d.append(...waText(t)); return d.innerHTML; }", "*Hi* _you_ ~old~ 2*3*4 snake_case_x <img src=x onerror=1> see https://a.in/x_y_z.")
    assert shown == '<b>Hi</b> <i>you</i> <s>old</s> 2*3*4 snake_case_x &lt;img src=x onerror=1&gt; see <a href="https://a.in/x_y_z" target="_blank" rel="noopener noreferrer">https://a.in/x_y_z</a>.', shown

    # pin and mark unread, by right-click; both survive a reload
    rows = page.locator(".crow"); last = rows.last.get_attribute("data-id"); row = lambda: page.locator(f".crow[data-id='{last}']")
    row().click(button="right"); wait(200); page.locator(".popmenu button", has_text="Pin to the top").click(); wait(300); assert rows.first.get_attribute("data-id") == last
    row().click(); wait(900); assert "unread" not in row().get_attribute("class")
    page.click("#chatMore"); page.locator(".popmenu button", has_text="Mark as unread").click(); wait(400)
    page.reload(); page.locator(".crow").first.wait_for(); wait(1500); assert rows.first.get_attribute("data-id") == last and "unread" in row().get_attribute("class")
    row().click(button="right"); page.locator(".popmenu button", has_text="Unpin").click(); wait(300)

    # a chat that is open for replies: find, copy menu, a voice note, a photo that is too big
    cid = next(r["id"] for r in js("IB.rows") if r.get("window_open") is not False and not r["opt_out"])
    page.locator(f".crow[data-id='{cid}']").click(); wait(1000); assert page.locator("#cedit").is_enabled()
    word = page.locator(".btext").first.inner_text().split()[0]
    page.click("#chatMore"); page.locator(".popmenu button", has_text="Find in this chat").click(); page.fill(".chatfind input", word); wait(200)
    assert page.locator(".bub.hit").count() == 1 and " of " in page.locator(".chatfind").inner_text(); page.keyboard.press("Escape"); wait(200); assert not page.locator(".chatfind").count()
    calls.clear(); page.click("#mic"); page.locator(".voicebar").wait_for(); wait(1600); shot("14_voice"); click(page.locator(".voicebar"), "Send")
    for _ in range(40):
        if "messages/send_media" in calls: break
        wait(250)
    assert calls.count("local/voice") == 1 and calls.count("messages/send_media") == 1, (calls, page.locator("#toast").inner_text())
    page.click("#mic"); page.locator(".voicebar").wait_for(); wait(1200); page.locator(f".crow:not([data-id='{cid}'])").first.click(); wait(900)
    assert not page.locator(".voicebar").count() and calls.count("messages/send_media") == 1, "a voice note followed to another chat"
    page.locator(f".crow[data-id='{cid}']").click(); wait(900)
    small = js("""async () => { const c = document.createElement('canvas'); c.width = 3000; c.height = 2400; const g = c.getContext('2d'), d = g.createImageData(3000, 2400); for (let i = 0; i < d.data.length; i++) d.data[i] = Math.random() * 256; g.putImageData(d, 0, 0);
        const b = await new Promise(ok => c.toBlob(ok, 'image/png')); const f = await fitPicture(new File([b], 'a.png', { type: 'image/png' })); return [b.size, f.size, f.type, f.name]; }""")
    assert small[0] > 5e6 > small[1] and small[2:] == ["image/jpeg", "a.jpg"], small

    # 16 MB really travels (it is bigger on the way), and forward asks before it sends
    big = js("async () => { try { await api('media/upload', { filename: 'a.mp4', mime: 'video/mp4', data: btoa('x'.repeat(15e6)), _timeout: 60 }); return 'ok'; } catch (e) { return e.message; } }"); assert big == "ok", big
    calls.clear(); page.locator(".bub:has(.btext)").first.click(button="right"); page.locator(".popmenu button", has_text="Forward").click(); wait(700); shot("15_forward")
    dialog().locator(".found button").first.click(); wait(300); assert "messages/send_text" not in calls and "goes to" in dialog().inner_text(); click(dialog(), "Forward"); wait(500); assert calls.count("messages/send_text") == 1

    # a new chat, with a number nobody has written to
    page.locator(".listtop button", has_text="New chat").click(); wait(700); shot("16_newchat"); page.fill("dialog[open] input[type=search]", "919811122233"); wait(900)
    dialog().locator("button", has_text="New number").click(); wait(300); dialog().locator("[name=name]").fill("Test Person"); click(dialog(), "Add and write"); wait(900)
    assert "contacts/create" in calls and "Test Person" in dialog().inner_text() or dialog().locator("select").count(), dialog().inner_text()
    assert js("fetch('/wa-static/wa.webmanifest').then(r => r.json()).then(m => fetch(m.icons[0].src)).then(r => r.status + r.headers.get('content-type'))") == "200image/png"


def part_editors(page, js, wait, shot, dialog, click, where, calls):
    # unsaved work: an editor and a dialog both ask
    js("""api('flows/library').then(r => api('flows/from_library', {key: r.library[0].key})).then(r => go('automations', {sub:'flows', flow_id: r.flow_id}))""")
    page.locator("main .bar input").first.wait_for(); wait(500)
    editor = where(); assert editor.startswith("#automations/flows/")
    calls.clear(); page.locator("main .bar input").first.fill("Renamed"); wait(2400)
    assert calls.count("flows/update") == 1 and page.locator("#saved").inner_text().startswith("Saved"), (calls, page.locator("#saved").inner_text())
    page.locator("main .bar input").first.fill("Renamed again"); page.click("#tabs [data-tab=forms]"); wait(900)          # leaving at once still saves
    assert js("current") == "forms" and calls.count("flows/update") == 2
    assert js("api('flows/list').then(r => r.flows.map(f => f.name))")[0] == "Renamed again"
    # when it cannot be saved, it says so and asks before leaving
    js("([t, a]) => go(t, a)", ["automations", {"sub": "flows", "flow_id": editor.split("/")[-1]}]); page.locator("main .bar input").first.wait_for(); wait(500)
    page.route("**/wa/flows/update", lambda r: r.fulfill(json={"ok": False, "error": "No connection."}))
    page.locator("main .bar input").first.fill("Lost?"); wait(2200); assert "Not saved" in page.locator("#saved").inner_text()
    page.click("#tabs [data-tab=forms]"); wait(700); assert "Leave without saving?" in dialog().inner_text(); click(dialog(), "Cancel"); assert where() == editor
    page.go_back(); wait(700); assert "Leave without saving?" in dialog().inner_text(); click(dialog(), "Cancel"); assert where() == editor
    page.unroute("**/wa/flows/update"); click(page.locator("main"), "Save"); page.click("#tabs [data-tab=forms]"); wait(700); assert js("current") == "forms"

    # a form that is not published saves itself; a published one is kept in the browser until Save
    forms = js("api('forms/list').then(r => r.forms.map(f => [f.id, f.status]))")
    for want in ("draft", "published"):
        fid = next(i for i, s in forms if s == want); calls.clear()
        js("id => go('forms', {form_id: id})", fid); page.locator("main .bar input").first.wait_for(); wait(600)
        page.locator("main .bar input").first.fill("New name " + want); wait(2300)
        assert calls.count("forms/update") == (want == "draft"), (want, calls)
        js("go('contacts')"); wait(700); assert js("current") == "contacts"
        js("id => go('forms', {form_id: id})", fid); page.locator("main .bar input").first.wait_for(); wait(600)
        assert page.locator("main .bar input").first.input_value() == "New name " + want
    assert "Carrying on" in page.locator("main").inner_text(); click(page.locator("main"), "Start again"); wait(700)
    assert page.locator("main .bar input").first.input_value() != "New name published"
    did = next(i for i, s in forms if s == "draft"); js("id => go('forms', {form_id: id})", did); page.locator("main .bar input").first.wait_for(); wait(600)
    page.locator("[data-where=''] .fieldhead input:not([type=checkbox])").first.fill("A label that is much too long to be allowed"); click(page.locator("main"), "Check")
    assert page.locator("[data-where=''] .why").count() == 1, (page.locator("main .why").count(), js("api('forms/check', {form_id: location.hash.split('/')[1]})"), js("[...document.querySelectorAll('[data-where]')].map(n=>n.dataset.where)")); page.locator("[data-where=''] .why").scroll_into_view_if_needed(); shot("12_form_error")

    # a new template: kept as you type, and Meta's point is under the message box
    js("go('templates')"); wait(700); click(page.locator("main"), "New template")
    body = dialog().locator("textarea").first; body.fill("{{1}} hello"); wait(1500)
    assert dialog().locator("label:has(textarea) .why").count() >= 1, dialog().inner_text(); shot("13_template_error")
    page.keyboard.press("Escape"); wait(300); assert page.locator("dialog[open]").count() == 0
    page.reload(); wait(1800); click(page.locator("main"), "New template"); assert dialog().locator("textarea").first.input_value() == "{{1}} hello" and "Carrying on" in dialog().inner_text()
    click(dialog(), "Start again"); assert dialog().locator("textarea").first.input_value() == ""; page.keyboard.press("Escape"); wait(300)
    js("go('contacts')"); wait(900); page.locator("main button", has_text="Add contact").first.click(); wait(400)
    dialog().locator("input").first.fill("Someone"); page.keyboard.press("Escape"); wait(300)
    assert "Throw this away?" in dialog().inner_text(); click(dialog(), "Throw it away"); assert page.locator("dialog[open]").count() == 0

    # find anything
    page.keyboard.press("Control+k"); wait(500); page.keyboard.type("quick rep"); wait(400); page.keyboard.press("Enter"); wait(700)
    assert where() == "#settings/replies", where()
    page.click("#find"); wait(300); shot("4_find"); page.keyboard.press("Escape"); wait(300)

    # a campaign: four steps, the last one shows who, when and the cost before anything is sent
    calls.clear(); js("void newCampaign()"); dialog().locator(".steps").wait_for(); wait(600)
    for step in range(3):
        for box in dialog().locator("input[name^=val]:visible").all():
            box.fill("hello")
        label = "Next" if step < 2 else "Check it"
        click(dialog(), label); wait(900)
        assert not dialog().locator(".note.bad:visible").count() or step == 2, dialog().inner_text()
    assert all(x.strip() for x in dialog().locator(".wa-media").all_inner_texts()), "an empty picture box in the preview"
    words = dialog().inner_text(); shot("5_review")
    assert "Who" in words and "₹" in words and "campaigns/launch" not in calls, words
    click(dialog(), "Back"); wait(300); assert "campaigns/cancel" in calls
    click(dialog(), "Check it"); wait(900)
    dialog().locator(".foot button").last.click(); wait(1500)
    assert calls.count("campaigns/launch") == 1 and where().startswith("#campaigns/"), (where(), calls)


def every_page(page, js, wait, shot, width, height=844):
    # no script error, nothing off the edge
    places = [t for t in js("ORDER")] + ["automations/" + s for s in ("flows", "agents", "auto", "replies")] + ["settings/" + s for s in js("SETTINGS.map(s=>s[0])")]
    page.set_viewport_size({"width": width, "height": height}); js("IB.cur=null"); faults = []
    for place in places:
        js("p=>{const [t,a]=placeOf('#'+p); go(t,a)}", place); wait(450)
        wide = js("Math.max(document.documentElement.scrollWidth-innerWidth, document.getElementById('main').scrollWidth-document.getElementById('main').clientWidth)")
        assert wide <= 1, f"{place} is {wide}px too wide at {width}"
        text = page.locator("main").inner_text()
        assert "[object" not in text and "undefined" not in text, (place, text[:300])
        nameless = js("""() => [...document.querySelectorAll('header button, #tabs button, #bottom button, main button, main input, main select, main textarea')].filter(n => n.offsetParent && n.type !== 'hidden'
            && !(n.getAttribute('aria-label') || n.title || n.textContent.trim() && n.tagName === 'BUTTON' || n.placeholder || n.labels && [...n.labels].some(l => l.textContent.trim()))).map(n => n.outerHTML.slice(0, 160))""")
        faults += [(place, "has no name", n) for n in nameless]
        small = js("""() => [...document.querySelectorAll('header button, #bottom button, main button, main select, main input:not([type=checkbox]):not([type=radio])')].filter(n => n.offsetParent && !n.closest('.tchip'))
            .filter(n => n.getBoundingClientRect().height < 43.5).map(n => n.outerHTML.slice(0, 160))""") if width == 390 else []
        faults += [(place, "too small to touch", n) for n in small]
        if width == 390 and place in ("inbox", "contacts", "campaigns"):
            shot("6_phone_" + place)
    assert not faults, "\n".join(map(str, faults))


def part_wide(page, js, wait, shot, dialog, click, where, calls):
    every_page(page, js, wait, shot, 1280)
    # inside Prism Today: it opens where it was left, and the unread number is in the browser tab
    page.set_viewport_size({"width": 1280, "height": 860}); js("setAddress('#templates')"); page.goto(page.url.split("/wa")[0]); wait(1500)
    js("openWA()"); wait(3500); inside = page.frame_locator("#waFrame")
    assert "Templates" in inside.locator("#tabs .cur").inner_text(); shot("8_inside")
    js("openWA({tab: 'inbox'})"); wait(1800); assert page.title().startswith("("), page.title()
    page.set_viewport_size({"width": 390, "height": 844}); wait(500); shot("9_inside_phone")
    assert js("(() => { const f = document.querySelector('#waFrame').getBoundingClientRect(), w = document.querySelector('#wa').getBoundingClientRect(); return f.top === w.top && f.bottom === w.bottom; })()"), "the page does not fill its place in Prism"
    # a phone keyboard over an open chat (only the outer page is told of it): both pages shrink, so the name and the typing box stay in view
    inside.locator(".crow").first.click(); inside.locator("#cedit").click(); wait(300)
    js("Object.defineProperty(visualViewport, 'height', {configurable: true, get: () => 480}); visualViewport.dispatchEvent(new Event('resize'))"); wait(400); shot("9_inside_typing")
    name, box = inside.locator(".thead").bounding_box(), inside.locator(".composer").bounding_box()
    assert name["y"] >= 0 and box["y"] + box["height"] <= 480, (name, box)
    js("delete visualViewport.height; visualViewport.dispatchEvent(new Event('resize'))"); wait(300)
    assert not js("document.body.classList.contains('typing')") and page.locator("#waFrame").bounding_box()["height"] > 700


def part_phone(page, js, wait, shot, dialog, click, where, calls):
    every_page(page, js, wait, shot, 390)
    js("go('contacts')"); wait(900); card = page.locator(".ctable tbody tr").first
    assert "Mobile" in card.evaluate("n => [...n.children].map(c => c.dataset.label).join()") and card.locator("td:visible").count() >= 4
    page.locator(".phonehead select").select_option("name asc"); wait(700); names = page.locator(".ctable td.bold").all_inner_texts(); assert names == sorted(names), names
    js("go('inbox')"); wait(700); page.locator(".crow").first.click(); wait(900); shot("7_phone_chat")
    assert not page.locator("#bottom").is_visible() and page.locator("#tmsgs").is_visible()
    page.go_back(); wait(900); assert page.locator(".clist").is_visible() and page.locator("#bottom").is_visible()


def part_tablet(page, js, wait, shot, dialog, click, where, calls):
    every_page(page, js, wait, shot, 768, 1024)
    every_page(page, js, wait, shot, 844, 390)                                              # a phone held sideways is still a phone
    js("go('inbox')"); wait(600); assert page.locator("#bottom").is_visible() and not page.locator("#tabbar").is_visible()
    page.locator(".crow").first.click(); wait(900); box = page.locator("#tmsgs").bounding_box(); assert box["height"] > 100, box
    page.set_viewport_size({"width": 320, "height": 640}); wait(300); every_page(page, js, wait, shot, 320, 640)
    js("go('contacts')"); wait(500); assert js("parseFloat(getComputedStyle(document.querySelector('main input[type=search]')).fontSize)") >= 16      # an iPhone zooms in on anything smaller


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
            browser = p.chromium.launch(channel="chrome", args=MIC)
        except Exception:
            browser = p.chromium.launch(args=MIC)
        main(browser.new_page(viewport={"width": 1280, "height": 860}), f"http://127.0.0.1:{port}")
        browser.close()
    print(PART + ": ALL CHECKS PASSED", flush=True)
    door.close()
    os._exit(0)                         # the server threads may still be writing; do not wait for them
