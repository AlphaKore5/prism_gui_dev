"""Analytics: the shared shape of a section (report_kit.py), the three services' answers (WhatsApp, Leads, Email, each asked for by intent), the
page that draws them, and what it can keep (a CSV, a report, an e-mail).

No processEvents()/exec()/QEventLoop, no network, and nothing touches the real ~/.prism: every folder is a temporary one and the worker that asks
the services is replaced by one that answers at once.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date, timedelta
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

_app = QApplication.instance() or QApplication([])

import report_kit as RK  # noqa: E402
from addons import names, registry  # noqa: E402
from addons.analytics import export, panel as AP, push, words  # noqa: E402

TODAY = date(2026, 12, 28)


# ── the shared shape ─────────────────────────────────────────────────────────

def test_the_range_and_the_period_before_it_are_the_same_length_and_touch():
    start, end, prev_start, prev_end = RK.windows(30, TODAY)
    assert end == TODAY and (end - start).days == 29
    assert (prev_end - prev_start).days == 29 and prev_end == start - timedelta(days=1)


def test_a_change_from_nothing_is_not_a_number():
    assert RK.change(10, 0) is None
    assert RK.change(15, 10) == pytest.approx(50.0)
    assert RK.change(5, 10) == pytest.approx(-50.0)
    assert RK.points(60, 50) == 10 and RK.points(60, 50, have_before=False) is None


def test_rupees_use_indian_grouping_and_words_not_the_sign():
    assert RK.rupees(1234567) == "Rs 12,34,567"
    assert RK.rupees(950) == "Rs 950" and RK.rupees(None) == "Rs 0"


def test_clean_survives_whatever_a_service_hands_back():
    assert RK.clean(None, "Leads")["status"] == RK.UNAVAILABLE
    raw = {"title": "X", "status": "weird", "kpis": [{"label": "A", "value": 3, "delta": "x", "unit": "?", "good": "?"}, "junk", {"value": "no label"}],
           "chart": {"bars": [1, 2, 3], "labels": ["a"], "over": [1]}, "tables": [{"headers": ["H", "I"], "rows": [["only one"], ["a", "b", "c"]]}, {"no": "headers"}],
           "notes": ["ok", "", None]}
    s = RK.clean(raw)
    assert s["status"] == RK.OK and s["title"] == "X"
    assert [k["label"] for k in s["kpis"]] == ["A"] and s["kpis"][0]["delta"] is None and s["kpis"][0]["unit"] == "%" and s["kpis"][0]["good"] == "up"
    assert s["chart"]["labels"] == ["a", "", ""] and s["chart"]["over"] == [1.0, 0.0, 0.0]
    assert s["tables"][0]["rows"] == [["only one", ""], ["a", "b"]] and len(s["tables"]) == 1
    assert s["notes"] == ["ok"]


# ── the wiring: named by intent, never imported ──────────────────────────────

def test_each_service_offers_its_numbers_once_and_analytics_asks_for_them():
    for intent, owner in ((names.REPORT_MESSAGING, "whatsapp"), (names.REPORT_PROSPECTING, "leads"), (names.REPORT_MAILING, "email")):
        assert intent in names.ALL
        who, handler = registry.offering(intent)
        assert who is not None and who.key == owner, intent
        assert callable(registry.resolve(handler))
        assert intent in registry.by_key("analytics").wants
    assert names.SEND_MAIL in registry.by_key("analytics").wants
    assert [k for k, _h, _t, _f in AP.services()] == ["whatsapp", "leads", "email"]


def test_analytics_is_on_the_rail_and_home_and_not_gated_on_a_feature_of_its_own():
    a = registry.by_key("analytics")
    assert a is not None and a.feature == "" and a.on_shelf("rail") and a.on_shelf("home")


# ── Email ────────────────────────────────────────────────────────────────────

def _ledger(folder: str, entries: list) -> dict:
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "sent.json"), "w", encoding="utf-8") as fh:
        json.dump(entries, fh)
    return {"email": {"folder": folder}}


def _mail(day: str, sent: list, failed: list = (), sender: str = "me@x.in", list_name: str = "", subject: str = "Hello") -> dict:
    return {"date": day, "time": "10:00", "from": sender, "to": [{"email": e, "name": ""} for e in sent], "subject": subject, "body": "", "sent": list(sent),
            "failed": [[e, "bounced"] for e in failed], "attachments": [], "list_name": list_name, "stopped": False}


def test_email_counts_what_went_out_and_how_it_moved():
    from addons.email import contract
    with tempfile.TemporaryDirectory() as d:
        cfg = _ledger(d, [_mail("2026-11-20", ["z@a.in"]),
                          _mail("2026-12-20", ["a@a.in", "b@a.in"], ["bad@a.in"], list_name="Pumps"),
                          _mail("2026-12-27", ["c@a.in", "d@a.in", "e@a.in"], sender="sales@x.in")])
        s = RK.clean(contract.report_numbers(cfg, 30, TODAY))
    assert s["status"] == RK.OK and s["title"] == "Email"
    k = {x["label"]: x for x in s["kpis"]}
    assert k["E-mails sent"]["value"] == "5" and k["E-mails sent"]["delta"] == pytest.approx(400.0)
    assert k["People reached"]["value"] == "5"
    assert k["Did not go through"]["value"] == "1" and k["Did not go through"]["good"] == "down"
    assert k["Sent from"]["value"] == "2"
    assert len(s["chart"]["bars"]) == 30 and sum(s["chart"]["over"]) == 5 and sum(s["chart"]["bars"]) == 6
    titles = [t["title"] for t in s["tables"]]
    assert titles == ["Latest mailings", "By mailbox", "By list"]
    assert s["tables"][0]["rows"][0][0] == "2026-12-27"
    assert any("did not go through" in n for n in s["notes"])          # 1 of 6 tried is 17%: past the line worth a word


def test_email_with_nothing_sent_says_so_instead_of_drawing_zeros():
    from addons.email import contract
    with tempfile.TemporaryDirectory() as d:
        s = RK.clean(contract.report_numbers(_ledger(d, [_mail("2026-01-02", ["a@a.in"])]), 30, TODAY))
    assert s["status"] == RK.EMPTY and "No e-mail" in s["message"] and not s["kpis"]


# ── Leads ────────────────────────────────────────────────────────────────────

def test_leads_reads_reach_replies_and_deals_from_what_is_stored():
    from prospector.models import Lead
    from addons.leads import contacts as CT, contract, deals as DL
    with tempfile.TemporaryDirectory() as d, mock.patch.object(contract, "_folder", return_value=d):
        people = [Lead(name="Asha Rao", company="Acme", email="asha@acme.in"), Lead(name="Ben Roy", company="Bolt", email="ben@bolt.in")]
        CT.save(d, people, via="list", list_name="Pumps")
        assert CT.log_sent(d, [(p, "Hello") for p in people]) == 2
        CT.set_stage(d, people[0], "Replied")
        won = DL.add(d, "Pump order", company="Acme", value=100000)
        DL.add(d, "Second", company="Bolt", value=50000)
        DL.move(d, won.id, DL.WON)
        s = RK.clean(contract.report_numbers({}, 30))
    assert s["status"] == RK.OK and s["title"] == "Leads"
    k = {x["label"]: x for x in s["kpis"]}
    assert k["People contacted"]["value"] == "2" and k["Replied"]["value"] == "1"
    assert k["Reply rate"]["value"] == "50%"
    assert k["Deals started"]["value"] == "2" and "1 won" in k["Deals started"]["detail"]
    stage_rows = {r[0]: r for r in s["tables"][0]["rows"]}
    assert "Won" in stage_rows and "Qualified" in stage_rows
    assert sum(s["chart"]["bars"]) == 2 and sum(s["chart"]["over"]) == 1


def test_leads_with_nobody_saved_is_an_empty_section():
    from addons.leads import contract
    with tempfile.TemporaryDirectory() as d, mock.patch.object(contract, "_folder", return_value=d):
        s = RK.clean(contract.report_numbers({}, 30))
    assert s["status"] == RK.EMPTY


# ── WhatsApp ─────────────────────────────────────────────────────────────────

def _dashboard(sent: int, read_rate: float, failed: int = 0) -> dict:
    day = {"day": "2026-12-27", "sent": sent, "delivered": sent, "read": int(sent * read_rate / 100), "failed": failed}
    return {"overview": {"totals": {"sent": sent, "delivered": sent, "delivered_rate": 99, "read": day["read"], "read_rate": read_rate, "failed": failed,
                                    "received": 7, "handoffs": 1, "new_chats": 4, "new_contacts": 3}, "days": [day]},
            "usage": {"totals": {"cost": 120.5, "cost_with_gst": 142.2}, "by_category": [{"category": "MARKETING", "messages": sent, "billable": sent, "rate": 0.8, "cost": 120.5}]},
            "campaigns": [{"name": "Diwali", "sent": sent, "rates": {"delivered": 99, "read": read_rate}, "replied": 5, "clicked": 2, "spend": 120.5}],
            "agents": [{"name": "Priya", "replies": 9, "chats": 5, "resolved": 4, "open_now": 1, "avg_reply_seconds": 60}],
            "optins": {"totals": {"opt_in": 3, "opt_out": 8}}, "open_chats": 2, "csat": {"count": 4, "average": 4.5, "happy_pct": 75}}


def test_whatsapp_compares_with_the_range_before_and_says_what_fell():
    from addons.whatsapp import contract
    answers = [_dashboard(200, 40), _dashboard(100, 55)]
    with mock.patch("addons.whatsapp.license_client.platform", side_effect=lambda route, **kw: answers.pop(0)) as call:
        s = RK.clean(contract.report_numbers({}, 30, TODAY))
    assert call.call_count == 2 and call.call_args_list[0].args[0] == "reports/dashboard"
    k = {x["label"]: x for x in s["kpis"]}
    assert k["Messages sent"]["value"] == "200" and k["Messages sent"]["delta"] == pytest.approx(100.0)
    assert k["Read"]["value"] == "40%" and k["Read"]["delta"] == pytest.approx(-15.0) and k["Read"]["unit"] == "pts"
    assert k["Meta spend (estimate)"]["good"] == ""
    joined = " ".join(s["notes"])
    assert "read rate is down 15 points" in joined and "opted out (8)" in joined and "2 chats are open" in joined and "4.5 out of 5" in joined
    assert [t["title"] for t in s["tables"]] == ["Latest campaigns", "Where the spend goes", "Team"]


def test_whatsapp_still_answers_when_only_the_earlier_range_cannot_be_read():
    from addons.whatsapp import contract
    calls = []

    def platform(route, **kw):
        calls.append(route)
        if len(calls) == 2:
            raise RuntimeError("slow")
        return _dashboard(50, 60)
    with mock.patch("addons.whatsapp.license_client.platform", side_effect=platform):
        s = RK.clean(contract.report_numbers({}, 7, TODAY))
    assert s["status"] == RK.OK and all(x["delta"] is None for x in s["kpis"] if x["label"] in ("Messages sent", "Read"))


def test_whatsapp_range_that_cannot_be_read_raises_for_the_worker_to_report():
    from addons.whatsapp import contract
    with mock.patch("addons.whatsapp.license_client.platform", side_effect=RuntimeError("Your WhatsApp is not connected yet.")):
        with pytest.raises(RuntimeError):
            contract.report_numbers({}, 30, TODAY)


# ── the words ────────────────────────────────────────────────────────────────

def test_a_movement_is_named_and_judged_by_which_way_is_good():
    up_good = {"delta": 12.0, "unit": "%", "good": "up"}
    assert words.delta_words(up_good, 30) == ("Up 12% on the 30 days before", "good")
    assert words.delta_words({"delta": 12.0, "unit": "%", "good": "down"}, 30)[1] == "bad"
    assert words.delta_words({"delta": -3.0, "unit": "pts", "good": "up"}, 7) == ("Down 3 points on the 7 days before", "bad")
    assert words.delta_words({"delta": 1.0, "unit": "pts", "good": "up"}, 7)[0] == "Up 1 point on the 7 days before"
    assert words.delta_words({"delta": 40.0, "unit": "%", "good": ""}, 7)[1] == "flat"
    assert words.delta_words({"delta": 0.3, "unit": "%", "good": "up"}, 7)[1] == "flat"
    assert words.delta_words({"delta": None}, 7) == ("", "")


def test_this_month_compares_the_days_so_far_with_as_many_days_before():
    assert words.days_for("month", date(2026, 12, 9)) == 9 and words.days_for("7") == 7 and words.days_for("90") == 90


# ── keeping what it says ─────────────────────────────────────────────────────

def _section() -> dict:
    return RK.section("Email", kpis=[RK.kpi("E-mails sent", "5", "in 2 mailings", delta=50.0)], chart=RK.chart("By day", "", ["1 Dec", "2 Dec"], [3, 2], [2, 2], ("Tried", "Sent")),
                      tables=[RK.table("By list", ["List", "Sent"], [["Pumps <b>", "3"]], empty="none")], notes=["Nothing has gone out for 9 days."])


def test_the_csv_holds_the_figures_the_chart_and_every_table():
    text = export.section_csv(_section(), 30)
    assert "E-mails sent,5,in 2 mailings,Up 50% on the 30 days before" in text
    assert "1 Dec,3,2" in text and "By list" in text and "Nothing has gone out" in text


def test_the_report_is_one_page_that_escapes_what_it_was_given():
    page = export.report_html([("Email", _section()), ("Leads", RK.empty("Leads", "No one is saved in Leads yet."))], "Prism report", "Last 30 days", 30, "28 Dec 2026")
    assert page.startswith("<!doctype html>") and "Pumps &lt;b&gt;" in page and "<b>" not in page.split("<h2>Email</h2>")[1].split("<h3>")[2]
    assert "No one is saved in Leads yet." in page and "<svg" in page


# ── the page ─────────────────────────────────────────────────────────────────

def _texts(widget) -> str:
    return " | ".join(l.text() for l in widget.findChildren(QLabel))


class _Sig:
    def __init__(self):
        self._fns = []

    def connect(self, fn):
        self._fns.append(fn)

    def emit(self, *a):
        for fn in list(self._fns):
            fn(*a)


def _fake_worker(answers: dict, failures: dict = None, asked: list = None):
    class W:
        def __init__(self, cfg, days, services):
            self.days, self.services = days, services
            self.loaded, self.failed = _Sig(), _Sig()

        def start(self):
            if asked is not None:
                asked.append((self.days, [k for k, _h, _t in self.services]))
            for key, _h, _t in self.services:
                if key in (failures or {}):
                    self.failed.emit(key, failures[key])
                else:
                    self.loaded.emit(key, answers[key])
    return W


_patchers: list = []


@pytest.fixture(autouse=True)
def _stop_patches():
    """The page asks its services on a worker thread; every test here swaps that worker for one that answers at once, and keeps it swapped until
    the test ends so a later reload (a new range) cannot reach a real service or the network."""
    push._last.clear()
    pushed.clear()
    yield
    while _patchers:
        _patchers.pop().stop()


pushed: list = []


class _FakePusher:
    """Stands in for the worker that tells the licence server: records what it was asked to send and sends nothing."""

    def __init__(self, days, items):
        pushed.append((days, items))

    def start(self):
        pass


def _patch(*args, **kw):
    patcher = mock.patch.object(*args, **kw)
    patcher.start()
    _patchers.append(patcher)


def _page(answers, failures=None, asked=None, licensed=None):
    _patch(AP, "ReportWorker", _fake_worker(answers, failures, asked))
    _patch(AP, "PushWorker", _FakePusher)
    _patch(AP, "licensed", **({"side_effect": licensed} if licensed else {"return_value": True}))
    p = AP.AnalyticsPanel({})
    p.reload()
    return p


def _answers() -> dict:
    return {"whatsapp": RK.clean(RK.section("WhatsApp", kpis=[RK.kpi("Messages sent", "200", "3 failed", delta=100.0)], notes=["2 chats are open right now."]), "WhatsApp"),
            "leads": RK.empty("Leads", "No one is saved in Leads yet, and there are no deals."),
            "email": RK.clean(_section(), "Email")}


def test_the_overview_shows_every_service_and_what_stands_out():
    asked = []
    p = _page(_answers(), asked=asked)
    assert asked == [(30, ["whatsapp", "leads", "email"])]
    text = _texts(p.body.parentWidget())
    assert "What stands out" in text and "WhatsApp: 2 chats are open right now." in text and "Email: Nothing has gone out for 9 days." in text
    assert "Up 100% on the 30 days before" in text and "No one is saved in Leads yet" in text


def test_a_tab_shows_that_service_in_full_and_a_range_asks_again():
    asked = []
    p = _page(_answers(), asked=asked)
    p.tabs.set_current(3)
    text = _texts(p.body.parentWidget())
    assert "By list" in text and "Pumps <b>" in text and "E-MAILS SENT" in text           # a figure's name is drawn in capitals
    p.chips.changed.emit("7")
    assert asked[-1][0] == 7


def test_one_service_failing_leaves_the_others_showing():
    p = _page(_answers(), failures={"whatsapp": "Your WhatsApp is not connected yet."})
    text = _texts(p.body.parentWidget())
    assert "Could not read these numbers: Your WhatsApp is not connected yet." in text and "E-mails sent" in text or "Email" in text
    assert [t for t, _s in p.ready()] == ["Email"]


def test_a_service_the_licence_does_not_include_says_so():
    p = _page(_answers(), licensed=lambda f: f != "leads")
    assert "Leads is not part of your plan" in _texts(p.body.parentWidget())


def test_an_answer_that_arrives_after_the_range_changed_is_ignored():
    p = _page(_answers())
    p._got(p._token - 1, "whatsapp", RK.section("WhatsApp", kpis=[RK.kpi("STALE", "1")]))
    p.tabs.set_current(1)
    assert "STALE" not in _texts(p.body.parentWidget())


def test_download_and_save_write_files_a_spreadsheet_and_a_browser_can_open():
    p = _page(_answers())
    with tempfile.TemporaryDirectory() as d:
        csv_path, html_path = os.path.join(d, "email.csv"), os.path.join(d, "report.html")
        p.download("email", csv_path)
        p.save_report(html_path)
        with open(csv_path, encoding="utf-8-sig") as fh:
            assert "E-mails sent" in fh.read()
        with open(html_path, encoding="utf-8") as fh:
            page = fh.read()
    assert "WhatsApp" in page and "Email" in page and "No one is saved in Leads yet" not in page        # a service with nothing to say is left out of the report


def test_the_report_is_e_mailed_through_whoever_offers_to_send_mail():
    p = _page(_answers())
    sent = []
    with tempfile.TemporaryDirectory() as d, mock.patch("paths.user_folder", return_value=d), \
            mock.patch.object(registry, "resolve", side_effect=lambda dotted: (lambda parent, cfg, files: sent.append(files))):
        p.email_report()
        assert len(sent) == 1 and sent[0][0].endswith(".html") and os.path.isfile(sent[0][0])


def test_with_nothing_to_report_the_buttons_say_so_instead_of_writing_an_empty_file():
    p = _page({"whatsapp": RK.empty("WhatsApp", "x"), "leads": RK.empty("Leads", "x"), "email": RK.empty("Email", "x")})
    with mock.patch.object(QMessageBox, "information") as info:
        p.save_report()
        p.email_report()
    assert info.call_count == 2


# ── telling the licence server ───────────────────────────────────────────────

def _with_a_table() -> dict:
    s = _section()
    s["tables"] = [RK.table("Latest mailings", ["Subject", "Sent"], [["Quote for Acme Valves", "3"]])]
    s["kpis"][0].update(key="sent", raw=5.0)
    return s


def test_what_leaves_the_computer_is_figures_a_chart_and_notes_never_a_table():
    out = RK.for_the_licence_server("email", _with_a_table())
    assert set(out) == {"service", "status", "message", "kpis", "chart", "notes"}
    assert out["kpis"][0]["key"] == "sent" and out["kpis"][0]["raw"] == 5.0 and out["chart"]["bars"] == [3.0, 2.0]
    assert "Acme" not in str(out) and "Quote" not in str(out)


def test_a_complete_load_reports_every_service_it_read_but_not_one_the_licence_lacks():
    p = _page(_answers(), licensed=lambda f: f != "leads")
    assert len(pushed) == 1
    days, items = pushed[0]
    assert days == 30 and [k for k, _s in items] == ["whatsapp", "email"]


def test_a_service_that_could_not_be_read_is_reported_as_such_and_reports_are_an_hour_apart():
    p = _page(_answers(), failures={"whatsapp": "Your WhatsApp is not connected yet."})
    (days, items), = pushed
    assert dict(items)["whatsapp"]["status"] == RK.UNAVAILABLE and dict(items)["whatsapp"]["message"] == "Your WhatsApp is not connected yet."
    p.reload()
    assert len(pushed) == 1                                      # not again within the hour
    push._last[30] -= 7200
    p.reload()
    assert len(pushed) == 2


def test_nothing_is_reported_while_a_service_is_still_loading():
    p = _page(_answers())
    pushed.clear()
    push._last.clear()
    p._pending = {"email"}
    p._report_up()
    assert pushed == []


def test_the_push_respects_the_customers_choice_and_never_raises():
    items = [("email", _with_a_table())]
    with mock.patch("pulse.active", return_value=False), mock.patch("licensing.client.call") as call:
        assert push.send(30, items) is False and not call.called
    with mock.patch("pulse.active", return_value=True), mock.patch("licensing.state", return_value=mock.Mock(license_id="")), \
            mock.patch("licensing.client.call") as call:
        assert push.send(30, items) is False and not call.called
    with mock.patch("pulse.active", return_value=True), mock.patch("licensing.state", return_value=mock.Mock(license_id="lic_1")), \
            mock.patch("licensing.device_fingerprint", return_value="fp-1234567"), mock.patch("licensing.client.call", side_effect=OSError("offline")):
        assert push.send(30, items) is False
    with mock.patch("pulse.active", return_value=True), mock.patch("licensing.state", return_value=mock.Mock(license_id="lic_1")), \
            mock.patch("licensing.device_fingerprint", return_value="fp-1234567"), mock.patch("licensing.client.call", return_value={"ok": True}) as call:
        assert push.send(30, items) is True
    route, body = call.call_args.args
    assert route == "/v1/analytics/snapshot" and body["license_id"] == "lic_1" and body["device_fp"] == "fp-1234567" and body["days"] == 30
    assert body["sections"][0]["service"] == "email" and "tables" not in body["sections"][0] and "Acme" not in str(body)


def test_the_handlers_name_their_figures_so_the_server_never_has_to_read_words():
    from addons.email import contract
    with tempfile.TemporaryDirectory() as d:
        cfg = _ledger(d, [_mail("2026-12-27", ["a@a.in", "b@a.in"], ["bad@a.in"])])
        s = RK.clean(contract.report_numbers(cfg, 30, TODAY))
    assert [k["key"] for k in s["kpis"]] == ["sent", "reached", "failed", "senders"]
    assert [k["raw"] for k in s["kpis"]] == [2.0, 2.0, 1.0, 1.0]
