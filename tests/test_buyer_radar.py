"""Buyer Radar (28-Nov-2026): the owner's "build all of these things that we discussed", from the live test
(docs/BUYER_RADAR_TEST_RESULTS.md) and his decisions (docs/BUYER_RADAR_RESEARCH_2.md):

  - Freelancer.com projects are a channel of their own ("Posted a project"): free, no key, so every customer has it;
  - an ask carries how many have already replied or bid, and its budget; fresh, little-answered asks rank first;
  - "Write a reply" drafts the answer for the owner to edit and send — Prism never posts or bids;
  - "Look again every 3 days" repeats the last full search when the owner opens Find buyers — nothing hourly,
    nothing in the background ("do it when the user needs it… and maybe once a 3 days").

No network, no real ~/.prism; no event loop is run."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication                       # noqa: E402

import core_bridge  # noqa: F401,E402
from addons.leads import buyers_controller as BC                # noqa: E402
from addons.leads import buyers_page as BP                      # noqa: E402
from addons.leads import buyers_store as BS                     # noqa: E402
from prospector import buyers as B                              # noqa: E402
from prospector import freelancer_source as FS                  # noqa: E402
from prospector import gateway as G                             # noqa: E402
from prospector import monid_sources as MS                      # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)
HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = json.load(open(os.path.join(HERE, "fixtures", "freelancer_projects.json"), encoding="utf-8"))
OFFER = B.Offer("We automate WhatsApp follow-ups for small businesses", ideal="Indian SMBs, 5-200 staff")


def _types():
    return [B.BuyerType(key="smb", name="Small businesses", needs=["automate WhatsApp replies to customer enquiries"])]


def _ask_hit(**kw):
    base = dict(id="a1", channel=B.PROJECTS, kind=B.DECLARED, who="Client on Freelancer.com", title="WhatsApp bot",
                snippet="Need a WhatsApp bot for orders", url="https://www.freelancer.com/projects/x", source="Freelancer.com",
                published=date.today().isoformat(), fit=60, intent=60, scored_by="model")
    base.update(kw)
    return B.Hit(**base)


class FreelancerProjects(unittest.TestCase):
    def test_a_real_answer_becomes_rows_with_budget_bids_and_link(self):
        rows = FS.rows(FIXTURE)
        self.assertEqual(len(rows), 3)
        first = rows[0]
        self.assertTrue(first["url"].startswith("https://www.freelancer.com/projects/"))
        self.assertEqual((first["budget"], first["replies"], first["source_name"]), ("₹400–750", 12, "Freelancer.com"))
        self.assertRegex(first["publishedDate"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn("budget ₹400–750", first["text"])
        self.assertEqual(rows[2]["budget"], "AUD 750–1,500")

    def test_a_search_asks_the_public_api_for_the_last_week_only(self):
        url = FS.url_for("whatsapp bot", days=7, num=10, now=1_000_000_000)
        self.assertIn("query=whatsapp+bot", url)
        self.assertIn(f"from_time={1_000_000_000 - 7 * 86400}", url)

    def test_a_failed_or_refused_search_is_none_never_no_buyers(self):
        self.assertIsNone(FS.run("x", get=lambda u, t: (503, {})))
        self.assertIsNone(FS.run("x", get=lambda u, t: (200, {"status": "error"})))

        def boom(u, t):
            raise OSError("no network")
        self.assertIsNone(FS.run("x", get=boom))
        now = max(p["time_submitted"] for p in FIXTURE["result"]["projects"]) + 3600
        self.assertEqual(len(FS.run("x", get=lambda u, t: (200, FIXTURE), now=now)), 3)


class TheEngine(unittest.TestCase):
    def test_projects_plan_a_short_keyword_search_on_freelancer_for_seven_days(self):
        q = B.plan_queries(OFFER, _types(), (B.PROJECTS,))
        self.assertEqual(len(q), 1)
        self.assertEqual((q[0].source, q[0].days, q[0].channel), ("freelancer", 7, B.PROJECTS))
        self.assertLessEqual(len(q[0].text.split()), 6)
        self.assertEqual(B.estimate(OFFER, _types(), (B.PROJECTS,))["free"], 1)

    def test_no_key_still_searches_freelancer_but_nothing_else(self):
        with mock.patch.dict(os.environ, {"EXA_API_KEY": "", "MONID_API_KEY": ""}), \
                mock.patch.object(G, "pooled", return_value=False):
            self.assertIsNone(B.make_search({}, (B.TENDER,)))
            search = B.make_search({}, (B.PROJECTS, B.TENDER))
            self.assertIsNotNone(search)
            with mock.patch.object(FS, "run", return_value=[{"url": "u"}]) as run:
                self.assertEqual(search(B.Query(B.PROJECTS, "k", "whatsapp bot", 8, 7, source="freelancer")), [{"url": "u"}])
            run.assert_called_once()
            self.assertIsNone(search(B.Query(B.TENDER, "k", "t")))

    def test_a_card_keeps_the_replies_and_the_budget(self):
        q = B.Query(B.PROJECTS, "smb", "whatsapp bot", 8, 7, source="freelancer")
        h = B.make_hit(FS.rows(FIXTURE)[0], q, date.today())
        self.assertEqual((h.kind, h.replies, h.budget), (B.DECLARED, 12, "₹400–750"))
        self.assertEqual(B.rule_score(h).why, "A project someone posted, with a budget, that matched what you sell.")

    def test_fresh_little_answered_asks_go_up_crowded_or_old_ones_go_down(self):
        today = date.today()
        self.assertEqual(B.freshen(_ask_hit(replies=2), today).intent, 70)
        self.assertEqual(B.freshen(_ask_hit(replies=180), today).intent, 45)
        old = (today - timedelta(days=10)).isoformat()
        self.assertEqual(B.freshen(_ask_hit(replies=2, published=old), today).intent, 50)
        tender = _ask_hit(channel=B.TENDER, replies=0)
        self.assertEqual(B.freshen(tender, today).intent, 60)                     # a bid is judged by its closing date

    def test_reddit_rows_now_say_how_many_replied(self):
        fx = json.load(open(os.path.join(HERE, "fixtures", "monid", "reddit.json"), encoding="utf-8"))
        rows = MS.rows("reddit", fx.get("output", fx))
        self.assertTrue(rows and all(isinstance(r["replies"], int) for r in rows))


class Switchers(unittest.TestCase):
    """Unhappy with a competitor: the newest 1- and 2-star Google Play reviews of the competitors' apps the owner
    pasted (28-Nov-2026 test: AiSensy had 6 one-star reviews in 30 days). Read through Monid's AnyAPI route."""
    RIVALS = OFFER.__class__(OFFER.text, ideal=OFFER.ideal,
                             rivals=("https://play.google.com/store/apps/details?id=com.aisensy.mobile&hl=en",
                                     "com.clareai.wati", "Interakt"))

    def test_a_link_or_a_package_is_read_and_a_plain_name_is_not_guessed(self):
        apps, unread = B.rival_apps(self.RIVALS)
        self.assertEqual([a for a, _ in apps], ["com.aisensy.mobile", "com.clareai.wati"])
        self.assertEqual(unread, ("Interakt",))

    def test_each_app_is_read_twice_one_star_then_two_and_only_with_monid(self):
        q = B.plan_queries(self.RIVALS, _types(), (B.SWITCHERS,), monid=True)
        self.assertEqual([(x.text, x.stars, x.days, x.source) for x in q],
                         [("com.aisensy.mobile", 1, 30, "playstore"), ("com.aisensy.mobile", 2, 30, "playstore"),
                          ("com.clareai.wati", 1, 30, "playstore"), ("com.clareai.wati", 2, 30, "playstore")])
        self.assertEqual(B.plan_queries(self.RIVALS, _types(), (B.SWITCHERS,), monid=False), [])

    def test_the_monid_body_asks_for_the_newest_reviews_of_one_star_rating(self):
        body = MS.request("playstore", "com.aisensy.mobile", days=30, num=25, stars=2)["input"]["body"]
        self.assertEqual(body, {"appId": "com.aisensy.mobile", "rating": 2, "sortBy": "newest", "recentDays": 30, "limit": 25})

    def test_a_real_answer_becomes_one_card_per_reviewer(self):
        fx = json.load(open(os.path.join(HERE, "fixtures", "monid", "playstore_reviews.json"), encoding="utf-8"))
        rows = MS.rows("playstore", fx["output"])
        self.assertEqual(len(rows), 6)
        self.assertIn("&reviewId=", rows[0]["url"])
        self.assertTrue(rows[0]["title"].startswith("1★ review of com.aisensy.mobile: "))
        self.assertEqual(rows[0]["who"], "Reviewer 1")
        self.assertEqual(len({r["title"] for r in rows}), 6)            # not folded together as duplicates
        q = B.Query(B.SWITCHERS, "", "com.aisensy.mobile", 25, 30, source="playstore", stars=1)
        h = B.make_hit(rows[0], q, date.today())
        self.assertEqual((h.kind, h.channel), (B.INFERRED, B.SWITCHERS))

    def test_the_hunt_says_which_names_it_could_not_read_and_when_monid_is_missing(self):
        res = B.hunt(self.RIVALS, "s", _types(), (B.SWITCHERS,), lambda q: [], None, monid=False)
        text = " ".join(res.notes)
        self.assertIn("could not read Interakt", text)
        self.assertIn("add your Monid key", text)

    def test_the_ai_check_never_judges_a_competitor_app(self):
        seen = []

        def ask(prompt, *a):
            seen.append(prompt)
            return json.dumps({"checks": [{"n": 0, "keep": False, "why": "no"}]})
        qs = B.plan_queries(self.RIVALS, _types(), (B.SWITCHERS, B.PROJECTS), monid=True)
        kept, _notes = B.check_queries(self.RIVALS, "s", _types(), qs, ask)
        self.assertEqual(sum(q.channel == B.SWITCHERS for q in kept), 4)
        self.assertNotIn("com.aisensy.mobile", seen[0])

    def test_the_reply_is_a_polite_move_over_message(self):
        h = _ask_hit(channel=B.SWITCHERS, kind=B.INFERRED, source="Google Play · com.aisensy.mobile")
        p = B.reply_prompt(OFFER, "s", h)
        self.assertIn("bad review of a competitor's app", p)
        self.assertIn("Never run the competitor down", p)

    def test_the_links_are_kept_and_shown_again(self):
        folder = tempfile.mkdtemp()
        BS.save_offer(folder, self.RIVALS, "s", _types())
        self.assertEqual(BS.load_offer(folder)[0].rivals, self.RIVALS.rivals)
        page = BP.BuyersPage()
        self.addCleanup(page.deleteLater)
        page.set_offer(self.RIVALS)
        self.assertEqual(page.offer().rivals, self.RIVALS.rivals)
        self.assertEqual(page.channel_boxes[B.SWITCHERS].text(), "Unhappy with a competitor")


class ReadLikeACarefulSalesperson(unittest.TestCase):
    """28-Nov-2026: of 45 asks that looked like buyers by their titles, 6 were. The owner: "now you know what to
    expect, what goes through filters and what isn't needed… I want the data reasoned this way." The posts below are
    the real ones from that review (shortened)."""

    def _ask(self, title, text, **kw):
        return _ask_hit(channel=B.ASKING, title=title, snippet=text, **kw)

    def test_the_real_buyer_raises_no_doubt(self):
        h = self._ask("Taking a manufacturing business to the next level — where do we start?",
                      "We run Atharva Industries… How can we automate and manage this entire process efficiently?")
        self.assertEqual(B.doubts(h), [])

    def test_an_essay_a_freebie_hunter_a_business_not_started_and_a_seller_are_doubted(self):
        cases = {
            "a story or a lesson, not a request": ("I stopped negotiating every order on IndiaMart. Here's what actually happened.", "…"),
            "wants it free or to avoid paying": ("WhatsApp Business broadcast list", "Is any way around, bypassing the payment?"),
            "a business not started yet": ("Planning to start PCB manufacturing in India", "Looking for suppliers."),
            "someone selling services, not buying": ("Looking for small n8n projects", "We offer WhatsApp and Gmail automations."),
            "someone researching or building a product, not buying": ("Would you pay for this?", "We're building a CRM for SMEs."),
        }
        for why, (title, text) in cases.items():
            self.assertIn(why, B.doubts(self._ask(title, text)), title)

    def test_without_a_model_a_doubted_ask_drops_and_says_why(self):
        h = B.rule_score(self._ask("Planning to start a PCB business", "planning to start"))
        self.assertEqual(h.intent, 30)
        self.assertIn("a business not started yet", h.why)

    def test_a_budget_too_small_to_pay_for_the_product_drops_the_project(self):
        self.assertTrue(B.budget_too_small("₹100–400"))
        self.assertTrue(B.budget_too_small("$5–10"))
        self.assertFalse(B.budget_too_small("₹1,500–12,500"))
        self.assertFalse(B.budget_too_small("AUD 750–1,500"))
        h = B.freshen(_ask_hit(budget="₹100–400", replies=6), date.today())
        self.assertEqual(h.intent, 35)
        self.assertIn("budget is too small", h.why)

    def test_the_model_reads_an_ask_whole_with_its_budget_replies_and_doubts(self):
        long_text = "We run a hydraulics factory. " * 40
        ask = _ask_hit(snippet=long_text[:1200], budget="₹600–1,500", replies=1)
        tender = _ask_hit(channel=B.TENDER, kind=B.DECLARED, snippet=long_text[:600])
        prompt = B.score_prompt("WhatsApp follow-ups", {}, [ask, tender])
        data = json.loads(prompt.split("PAGES:\n", 1)[1].split("\n\nReply with JSON", 1)[0])
        self.assertGreater(len(data[0]["text"]), B.CARD_TEXT)
        self.assertEqual((data[0]["budget"], data[0]["replies"]), ("₹600–1,500", 1))
        self.assertEqual(len(data[1]["text"]), B.CARD_TEXT)               # a tender page is read as before
        self.assertIn("read the WHOLE text", prompt)
        self.assertIn("a founder researching a market", prompt)

    def test_a_card_keeps_the_whole_post(self):
        q = B.Query(B.ASKING, "k", "x", 8, 0, source="reddit")
        row = {"url": "https://reddit.com/r/x/1", "title": "Need help", "text": "word " * 400}
        self.assertEqual(len(B.make_hit(row, q, date.today()).snippet), B.ASK_TEXT)


class TheLayoutBreathes(unittest.TestCase):
    """28-Nov-2026, the owner: the eight places were cut off in one row; with a card open the list beside it
    "is not responsive", and the card was "squeezed / cut off"."""

    def setUp(self):
        self.page = BP.BuyersPage()
        self.addCleanup(self.page.deleteLater)

    def test_the_places_to_look_sit_in_rows_of_four(self):
        # Ten places since 2-Jan-2027 (Local businesses, Running ads now): three rows, never a wider one.
        grid = self.page.channel_boxes[B.LIST].parentWidget().layout()
        rows = set()
        for ch, box in self.page.channel_boxes.items():
            for i in range(grid.count()):
                item = grid.itemAt(i)
                if item.layout() is not None:
                    for j in range(item.layout().count()):
                        if item.layout().itemAt(j).widget() is box:
                            rows.add(item.layout().getItemPosition(j)[0])
        self.assertEqual(rows, {0, 1, 2})

    def test_a_wide_list_keeps_its_buttons_beside_an_open_card(self):
        self.page._body.resize(1800, 800)
        self.page.set_hunt({"id": "x", "preview": False, "hits": [_ask_hit(replies=2, budget="₹1,500–12,500")],
                            "stats": {}, "notes": []})
        self.page.open_card(_ask_hit())
        self.assertFalse(self.page._compact)                      # 1800 - 700 leaves room for full rows
        self.page._body.resize(1300, 800)
        self.page._place_panel()
        self.assertTrue(self.page._compact)                       # 600px left: short rows

    def test_the_card_stacks_its_boxes_above_the_tabs_until_it_is_wide(self):
        panel = self.page.panel
        panel.resize(700, 800)
        panel._lay_out(panel.width() >= __import__("addons.leads.buyers_panel", fromlist=["x"]).TWO_COLUMNS_MIN)
        self.assertFalse(panel._wide)
        panel._lay_out(1000 >= __import__("addons.leads.buyers_panel", fromlist=["x"]).TWO_COLUMNS_MIN)
        self.assertTrue(panel._wide)


class OnCredits(unittest.TestCase):
    def test_a_freelancer_only_search_needs_no_server_lookup(self):
        """Freelancer.com is free and keyless, so a hunt over it alone runs even where the server's hunt lookup is
        not switched on. Anything else, or nothing picked, still asks first (test_leads_review_money_guards)."""
        from addons.leads.workers import BuyerHuntWorker
        w = BuyerHuntWorker(OFFER, "s", _types(), (B.PROJECTS,), {})
        got = {"failed": [], "done": []}
        w.failed.connect(got["failed"].append)
        w.done.connect(got["done"].append)
        with mock.patch.object(G, "pooled", return_value=True),                 mock.patch.object(G, "ready", lambda op: op != "hunt"),                 mock.patch.object(B, "make_search", return_value=lambda q: []),                 mock.patch.object(B, "make_ask", return_value=None):
            w.run()
        self.assertEqual(got["failed"], [])
        self.assertEqual(len(got["done"]), 1)


class TheReply(unittest.TestCase):
    def test_no_model_says_so(self):
        with self.assertRaises(B.BuyersError):
            B.draft_reply(OFFER, "s", _ask_hit(), None)

    def test_a_project_is_answered_as_a_bid_and_a_post_as_a_reply(self):
        self.assertIn("bid on a Freelancer.com project", B.reply_prompt(OFFER, "s", _ask_hit()))
        post = B.reply_prompt(OFFER, "s", _ask_hit(channel=B.ASKING, source="r/IndiaBusiness"))
        self.assertIn("reply in an online discussion", post)
        self.assertIn("No links", post)

    def test_the_text_comes_back_trimmed_and_an_empty_one_is_refused(self):
        self.assertEqual(B.draft_reply(OFFER, "s", _ask_hit(), lambda *a: '  "Hi there"  '), "Hi there")
        with self.assertRaises(B.BuyersError):
            B.draft_reply(OFFER, "s", _ask_hit(), lambda *a: "  ")


class LookAgain(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_the_setting_is_kept(self):
        self.assertEqual(BS.load_again(self.folder), 0)
        BS.save_again(self.folder, 3)
        self.assertEqual(BS.load_again(self.folder), 3)

    def test_due_only_when_the_last_full_search_is_three_days_old(self):
        now = datetime.now().astimezone()
        old = {"created_at": (now - timedelta(days=4)).isoformat(), "preview": False}
        fresh = {"created_at": (now - timedelta(days=1)).isoformat(), "preview": False}
        preview = {"created_at": now.isoformat(), "preview": True}
        self.assertTrue(BS.again_due([preview, old], 3, now))                     # a preview is not the search to repeat
        self.assertFalse(BS.again_due([fresh, old], 3, now))
        self.assertFalse(BS.again_due([old], 0, now))                               # off
        self.assertFalse(BS.again_due([], 3, now))                                  # nothing to repeat yet


class _Host:
    def __init__(self, folder):
        self.folder, self.cfg = folder, {}

    def _contacts_dir(self):
        return os.path.join(self.folder, "leads", "contacts")

    def _confirm_pool(self, title, lines):
        return True

    def _refresh_credits(self):
        pass


class TheScreen(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.page = BP.BuyersPage()
        self.addCleanup(self.page.deleteLater)
        self.ctl = BC.BuyersController(_Host(self.root), self.page)
        direct = mock.patch.object(G, "pooled", return_value=False)
        direct.start()
        self.addCleanup(direct.stop)

    def test_the_project_channel_is_offered(self):
        self.assertEqual(self.page.channel_boxes[B.PROJECTS].text(), "Posted a project")

    def test_a_project_row_shows_its_budget_and_bids(self):
        row = self.page._row(0, _ask_hit(replies=3, budget="₹1,500–12,500"))
        texts = [w.text() for w in row.findChildren(type(self.page.estimate))]
        self.assertIn("Rs 1,500–12,500 · 3 bids", texts)          # one pill; the pill font has no rupee sign

    def test_write_a_reply_runs_one_draft_and_opens_the_reply(self):
        started = []
        with mock.patch.object(BC, "BuyerReplyWorker") as W:
            W.return_value.start.side_effect = lambda: started.append(1)
            self.page.panel.show_hit(_ask_hit())
            self.page.panel.reply_btn.click()
        self.assertEqual(started, [1])
        shown = []
        with mock.patch("addons.leads.buyers_reply.ReplyDialog.open", lambda self_: shown.append(self_.text())):
            self.ctl._on_reply(_ask_hit(), "Hello, I read your project.")
        self.assertEqual(shown, ["Hello, I read your project."])

    def test_the_reply_copies_and_opens_the_post(self):
        from addons.leads.buyers_reply import ReplyDialog
        d = ReplyDialog(_ask_hit(), "Draft")
        self.addCleanup(d.deleteLater)
        d.editor.setPlainText("Edited")
        d.copy()
        self.assertEqual(QApplication.clipboard().text(), "Edited")
        opened = []
        d.openRequested.connect(opened.append)
        d.open_btn.click()
        self.assertEqual(opened, ["https://www.freelancer.com/projects/x"])

    def test_ticking_look_again_saves_it_and_an_old_search_runs_again_on_opening(self):
        folder = self.ctl.folder()
        self.page.again_box.setChecked(True)
        self.assertEqual(BS.load_again(folder), 3)
        BS.save_offer(folder, OFFER, "s", _types())
        BS.save_hunt(folder, offer=OFFER, summary="s", types=_types(), channels=(B.PROJECTS,), preview=False,
                     result=B.HuntResult())
        fresh_page = BP.BuyersPage()
        self.addCleanup(fresh_page.deleteLater)
        ctl = BC.BuyersController(_Host(self.root), fresh_page)
        with mock.patch.object(BS, "again_due", return_value=True), mock.patch.object(ctl, "_hunt") as hunt:
            ctl.on_shown()
        self.assertTrue(fresh_page.again_box.isChecked())
        hunt.assert_called_once()
        self.assertEqual(hunt.call_args.args[3], (B.PROJECTS,))


if __name__ == "__main__":
    unittest.main()
