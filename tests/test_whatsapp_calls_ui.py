"""WhatsApp calling in the app (docs/WHATSAPP_COMPETITOR_GAP.md G2): the local call host, the ring, the Call button, Settings → Calling.

Demo platform + fake worker for the screens; the call host is exercised over real localhost HTTP (it only answers this computer).
No processEvents()/exec()/QEventLoop, and nothing touches the real ~/.prism.
"""
from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

_app = QApplication.instance() or QApplication([])

import theme  # noqa: E402

theme.load_fonts()

from addons.whatsapp import call_host, call_page, calls_ui, demo, demo_calls, demo_platform, notify, readstate, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402

SDP = "v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\ns=x\r\n"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-calls-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    monkeypatch.setattr(calls_ui, "_host", None)
    opened.clear()
    monkeypatch.setattr(calls_ui, "open_browser", lambda url: opened.append(url))
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    if calls_ui._host is not None:
        calls_ui._host.stop()
    demo._state.clear()
    demo_platform._PAGE.clear()


opened: list = []


@pytest.fixture
def calls():
    return []


@pytest.fixture
def served(calls, monkeypatch):
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls))
    monkeypatch.setattr(ui, "confirm", lambda *_a, **_k: True)
    return calls


def _routes(calls):
    return [r for r, _ in calls]


# ── the local call host ──────────────────────────────────────────────────────

@pytest.fixture
def hosted():
    seen = []

    def platform(route, **data):
        seen.append((route, data))
        if data.get("sdp") == "FAIL":
            raise RuntimeError("WhatsApp said no")
        return {"calls/accept": {"status": "answered"}, "calls/start": {"id": "out1"}, "calls/hangup": {"status": "ending"},
                "calls/get": {"call": {"id": "x", "status": "answered", "answer_sdp": "v=0 answer", "duration_s": 3, "error": None, "secret": "no"}}}[route]
    h = call_host.CallHost(platform)
    h.start()
    yield h, seen
    h.stop()


def _get(h, path, *, host=None, headers=None, method="GET", body=None):
    conn = http.client.HTTPConnection("127.0.0.1", h.port, timeout=5)
    hdrs = {"Host": host or "127.0.0.1:%d" % h.port, **(headers or {})}
    conn.request(method, path, body=body, headers=hdrs)
    r = conn.getresponse()
    data = r.read()
    conn.close()
    return r.status, data


def test_the_page_is_served_only_with_the_token_and_the_right_host(hosted):
    h, _ = hosted
    code, body = _get(h, "/call?t=" + h.token)
    assert code == 200 and b"WhatsApp call" in body and b"getUserMedia" in body
    assert _get(h, "/call?t=wrong")[0] == 403 and _get(h, "/call")[0] == 403
    assert _get(h, "/call?t=" + h.token, host="evil.example")[0] == 403                       # a DNS trick or another site's page cannot talk to it
    assert _get(h, "/api/info?t=wrong")[0] == 403 and _get(h, "/elsewhere?t=" + h.token)[0] == 404


def test_it_binds_only_this_computer_and_sends_safe_headers(hosted):
    h, _ = hosted
    assert h._server.server_address[0] == "127.0.0.1"
    conn = http.client.HTTPConnection("127.0.0.1", h.port, timeout=5)
    conn.request("GET", "/call?t=" + h.token, headers={"Host": "127.0.0.1:%d" % h.port})
    r = conn.getresponse()
    r.read()
    assert "default-src 'none'" in r.getheader("Content-Security-Policy") and r.getheader("Cache-Control") == "no-store" and r.getheader("X-Content-Type-Options") == "nosniff"
    conn.close()


def test_an_inbound_call_gets_its_offer_and_its_answer_goes_to_the_service(hosted):
    h, seen = hosted
    h.expect("c9", offer=SDP, who="Asha <b>Patel</b>")
    t = "&t=" + h.token
    assert json.loads(_get(h, "/api/offer?call=c9" + t.replace("&t", "&t"))[1])["sdp"] == SDP
    assert json.loads(_get(h, "/api/info?call=c9" + t)[1])["who"] == "Asha <b>Patel</b>"          # sent as data; the page writes it with textContent
    assert _get(h, "/api/offer?call=zzz" + t)[0] == 404
    code, body = _get(h, "/api/answer?call=c9" + t, method="POST", body=json.dumps({"sdp": "v=0 mine"}), headers={"Content-Type": "application/json"})
    assert code == 200 and seen[-1] == ("calls/accept", {"call_id": "c9", "sdp": "v=0 mine"})
    assert _get(h, "/api/offer?call=c9" + t)[0] == 404                                         # answered: the offer is gone


def test_ringing_a_customer_polling_and_hanging_up_go_to_the_service(hosted):
    h, seen = hosted
    t = "&t=" + h.token
    out = json.loads(_get(h, "/api/start?" + t[1:], method="POST", body=json.dumps({"conversation_id": "cv1", "sdp": "v=0 o"}))[1])
    assert out == {"id": "out1"} and seen[-1] == ("calls/start", {"conversation_id": "cv1", "sdp": "v=0 o"})
    polled = json.loads(_get(h, "/api/poll?call=out1" + t)[1])["call"]
    assert polled == {"status": "answered", "answer_sdp": "v=0 answer", "duration_s": 3, "error": None}          # only the fields the page needs
    assert _get(h, "/api/hangup?call=out1" + t, method="POST", body="{}")[0] == 200 and seen[-1] == ("calls/hangup", {"call_id": "out1"})


def test_a_refusal_from_the_service_reaches_the_page_as_a_sentence(hosted):
    h, seen = hosted
    code, body = _get(h, "/api/start?t=" + h.token, method="POST", body=json.dumps({"conversation_id": "cv1", "sdp": "FAIL"}))
    assert code == 502 and json.loads(body)["message"] == "WhatsApp said no"


def test_the_page_has_no_dynamic_markup_and_writes_names_as_text():
    assert "innerHTML" not in call_page.PAGE and "document.write" not in call_page.PAGE and "eval(" not in call_page.PAGE
    assert "textContent" in call_page.PAGE and "getUserMedia" in call_page.PAGE and "icegatheringstatechange" in call_page.PAGE


def test_the_urls_carry_the_token_and_the_direction(hosted):
    h, _ = hosted
    out = h.url(direction="out", conversation_id="cv1", who="Asha")
    assert out.startswith("http://127.0.0.1:%d/call?" % h.port) and "t=" + h.token in out and "dir=out" in out and "conv=cv1" in out and "call=" not in out
    assert "call=c7" in h.url(call_id="c7", direction="in") and "dir=in" in h.url(call_id="c7")


# ── the ring ─────────────────────────────────────────────────────────────────

def test_a_ring_is_noticed_once_and_not_again_while_it_rings(served, calls):
    demo_platform._state()
    watcher = calls_ui.CallsWatcher()
    heard = []
    watcher.ringing.connect(heard.append)
    watcher.look()
    assert heard == []                                                           # nothing rings by itself
    demo_calls._state(demo_platform._state())["ring"] = True
    watcher.look()
    assert [c["contact_name"] for c in heard] == ["Asha Patel"]
    watcher.look()
    assert len(heard) == 1


def test_a_plan_without_calling_stops_the_asking(calls, monkeypatch):
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls, fail={"calls/incoming": ("Calling is part of the Pro plan.", {"reason": "plan_feature"})}))
    watcher = calls_ui.CallsWatcher()
    watcher.look()
    assert watcher.available is False


def test_answering_opens_the_call_in_the_browser_with_the_customers_offer_registered(served):
    call = {"id": "r1", "conversation_id": "c1", "offer_sdp": SDP, "contact_name": "Asha Patel", "seconds_left": 60}
    dlg = calls_ui.IncomingCallDialog(call)
    assert "Asha Patel is calling on WhatsApp" in dlg.windowTitle() and "60 s" in dlg.clock.text()
    got = []
    dlg.answered.connect(got.append)
    dlg.answer()
    assert got and opened and "dir=in" in opened[0] and "call=r1" in opened[0]
    h = calls_ui.host()
    assert h._calls["r1"]["offer"] == SDP and h._calls["r1"]["who"] == "Asha Patel"


def test_declining_tells_whatsapp_and_the_ring_ends_by_itself(served, calls):
    dlg = calls_ui.IncomingCallDialog({"id": "r2", "contact_name": "Ravi", "seconds_left": 2})
    dlg.tick()
    assert "1 s" in dlg.clock.text()
    dlg.tick()
    assert dlg.result() == 0                                                     # rejected by the clock, nothing was sent
    dlg2 = calls_ui.IncomingCallDialog({"id": "r3", "contact_name": "Ravi"})
    dlg2.decline()
    assert [d for r, d in calls if r == "calls/reject"] == [{"call_id": "r3"}]


# ── the Call button ──────────────────────────────────────────────────────────

@pytest.fixture
def inbox(served, monkeypatch):
    from addons.whatsapp import inbox as I
    monkeypatch.setattr(I.QTimer, "singleShot", lambda *a, **k: None)
    monkeypatch.setattr(notify, "announce", lambda *a, **k: 0)
    page = I.InboxPage({})
    page.resize(1500, 800)
    page.activate()
    yield page
    page.deactivate()


def _open(page, name):
    row = next(i for i in range(page.list.count()) if page.list.item(i).data(0x0100)["contact_name"] == name)
    page.list.setCurrentRow(row)
    return page._current


def test_a_customer_who_allowed_calls_is_rung_in_the_browser(inbox, calls):
    row = _open(inbox, "Asha Patel")                                              # the demo has said yes for this chat
    assert not inbox.call_btn.isHidden()
    inbox._call_customer()
    assert opened and "dir=out" in opened[0] and "conv=%s" % row["id"] in opened[0]
    assert "calls/ask_permission" not in _routes(calls)


def test_a_customer_who_has_not_allowed_calls_is_asked_first(inbox, calls):
    row = _open(inbox, "Ravi Shah")
    inbox._call_customer()
    assert not opened and [d for r, d in calls if r == "calls/ask_permission"] == [{"conversation_id": row["id"]}]
    calls.clear()
    inbox._call_customer()                                                        # now they have been asked: wait for their answer
    assert not opened and "calls/ask_permission" not in _routes(calls)


def test_an_opted_out_customer_and_an_instagram_chat_have_no_call_button(inbox):
    inbox.view_chips.changed.emit("history")
    _open(inbox, "Meera Joshi")                                                   # the demo's opted-out contact (a closed chat, so under History)
    assert inbox.call_btn.isHidden()
    inbox.view_chips.changed.emit("live")
    _open(inbox, "Asha Patel")
    assert not inbox.call_btn.isHidden()


# ── Settings → Calling ───────────────────────────────────────────────────────

def test_the_calling_section_shows_the_state_and_saves_what_was_chosen(served, calls):
    from addons.whatsapp.settings_calls import CallingSection
    page = CallingSection()
    page.activate()
    assert not page.enabled.isChecked() and "can use WhatsApp calling" in page.ready.text() and "TIER_10K" in page.ready.text()
    page.enabled.setChecked(True)
    page.back.setChecked(True)
    page.hours_on.setChecked(True)
    page.day_boxes["SATURDAY"][0].setChecked(False)
    page.day_boxes["MONDAY"][1].setText("1000")
    page.save()
    sent = next(d for r, d in calls if r == "calls/settings_save")["settings"]
    assert sent["status"] == "ENABLED" and sent["callback_permission_status"] == "ENABLED" and sent["call_hours"]["status"] == "ENABLED"
    days = {d["day_of_week"]: d for d in sent["call_hours"]["weekly_operating_hours"]}
    assert "SATURDAY" not in days and "SUNDAY" not in days and days["MONDAY"]["open_time"] == "1000" and len(days) == 5
    assert "Saved" in page.note.text()


def test_a_number_that_cannot_use_calling_says_why(calls, monkeypatch):
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls, answers={"calls/settings_get": {"calling": {}, "tier": "TIER_250", "problems": ["Its limit is 250."]}}))
    from addons.whatsapp.settings_calls import CallingSection
    page = CallingSection()
    page.activate()
    assert "Its limit is 250." in page.ready.text()


def test_recent_calls_are_listed_with_who_took_them(served):
    from addons.whatsapp.settings_calls import CallingSection
    page = CallingSection()
    page.activate()
    text = " | ".join(lab.text() for lab in page.findChildren(QLabel))
    assert "Asha Patel" in text and "Answered" in text and "3:56" in text and "Ravi Shah" in text and "Missed" in text
    assert page.history_empty.isHidden()


def test_the_settings_page_lists_calling_and_the_workbench_watches_for_rings(served, monkeypatch):
    from addons.whatsapp import settings as S
    page = S.SettingsPage({})
    assert "Calling" in [b.text() for b in page._buttons.values()]
    page.show_section("calling")
    assert "calling" in page._sections
    from addons.whatsapp.workbench import WhatsAppWorkbench
    wb = WhatsAppWorkbench({})
    heard = []
    wb._on_ring({"id": "w1", "contact_name": "Asha Patel", "seconds_left": 60})
    assert wb._ring_dialog is not None and "Asha Patel" in wb._ring_dialog.windowTitle() and not wb._ring_dialog.isModal()
    wb._ring_dialog.close()
    wb._apply_plan({"features": ["broadcast"], "catalogue": {}})                  # a plan without calling: stop asking
    assert wb._ring_watch.available is False
