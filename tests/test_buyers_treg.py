"""Find buyers — the free Treg sources. Nothing here touches the network: `send` is a fake. The answers are made up,
in the shapes Treg's tools returned on 2-Jan-2027."""
import os
import sys
import unittest
from datetime import date
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QLineEdit                     # noqa: E402

from addons.leads.buyers_page import BuyersPage                           # noqa: E402
from prospector import buyers as B                                        # noqa: E402
from prospector import buyers_list as L                                   # noqa: E402
from prospector import gateway as G                                       # noqa: E402
from prospector import treg_sources as T                                  # noqa: E402

app = QApplication.instance() or QApplication([])
TODAY = date(2027, 1, 2)

MAPS = {"places": [
    {"title": "Acme Cartons", "place_id": "P1", "url": "http://www.acme-cartons.example/", "phone": "+910000000001",
     "address": "Estate Road, Vadodara", "category": "Packaging company", "rating": {"value": 4.2, "votes_count": 79}},
    {"title": "Beta Box Works", "place_id": "P2", "website": "https://www.facebook.com/betabox", "rating": 4.9,
     "reviews": 12, "phone": "099999 00000", "address": "Ring Road", "type": "Box maker"},
    {"title": "No id, so no card"}]}
OFFER = B.Offer(text="corrugated boxes", regions="Vadodara, India", company_kinds=("small manufacturer",),
                ideal="small manufacturers in India")
TYPES = [B.BuyerType(key="smb", name="Small manufacturers", who_decides=["Purchase manager"],
                     needs=["sturdy shipping boxes"], hiring_roles=["Dispatch executive"], triggers=["new plant"])]


def fake(answers, log=None, status=200):
    """A `send` that answers by the tool's name; anything not named is an empty answer."""
    def send(method, url, headers, body, timeout):
        tool = url.rsplit("/", 1)[1]
        if log is not None:
            log.append((method, tool, dict(body)))
        name = tool[:-len(":free")]
        if name not in answers:
            return status, {"output": {}}
        value = answers[name]
        if isinstance(value, int):
            return value, {}
        return status, value if name.startswith(("harvestapi", "scrapecreators")) else {"output": value}
    return send


class Reading(unittest.TestCase):
    def test_places_become_cards_with_their_number_and_own_site(self):
        rows = T.rows("treg_maps", MAPS)
        self.assertEqual([r["who"] for r in rows], ["Acme Cartons", "Beta Box Works"])
        self.assertEqual(rows[0]["url"], "https://www.google.com/maps/place/?q=place_id:P1")
        self.assertEqual(rows[0]["phone"], "+910000000001")
        self.assertEqual(rows[0]["website"], "http://www.acme-cartons.example/")
        self.assertIn("Rated 4.2 from 79 Google reviews", rows[0]["text"])
        self.assertEqual(rows[1]["website"], "")             # a Facebook page is not their site

    def test_dates_in_every_spelling(self):
        for given, want in (("2026-12-31T16:35:23Z", "2026-12-31"), ("Sep 12, 2025", "2025-09-12"),
                            ("4 days ago", "2026-12-29"), ("a week ago", "2026-12-26"), ("soon", "")):
            self.assertEqual(T.day(given, TODAY), want, given)

    def test_jobs_ads_and_posts(self):
        jobs = T.rows("treg_jobs", {"elements": [{"url": "https://www.linkedin.com/jobs/view/1", "title": "Buyer",
                                                  "company": {"name": "Acme"}, "postedDate": "2026-12-17T00:00:00Z",
                                                  "location": {"linkedinText": "Vadodara"}}]}, today=TODAY)
        self.assertEqual((jobs[0]["who"], jobs[0]["publishedDate"]), ("Acme", "2026-12-17"))
        ad = {"ad_url": "https://www.facebook.com/ads/library/?id=1", "page_name": "Acme", "body": "New range",
              "is_active": True, "link_url": "http://acme.example/", "start_date": "2026-10-19T07:00:00Z"}
        ads = T.rows("treg_ads", {"ads": [ad, dict(ad, is_active=False)]}, today=TODAY)
        self.assertEqual(len(ads), 1)
        post = {"url": "https://www.reddit.com/r/smallbusiness/comments/1/a/", "title": "Need boxes",
                "subreddit": "smallbusiness", "author": "a", "comments": 2, "created": "2027-01-01T00:00:00Z"}
        spam = dict(post, subreddit="u_spammer")
        self.assertEqual(len(T.rows("treg_reddit", {"posts": [post, spam]})), 1)
        x = {"url": "https://x.com/a/status/1", "text": "Need a box maker", "author": "a", "replies": 1}
        self.assertEqual(len(T.rows("treg_x", {"posts": [x, dict(x, is_repost=True)]})), 1)
        threads = T.rows("treg_threads", {"posts": [{"permalink": "https://www.threads.com/@a/post/1",
                                                      "caption": {"text": "Need boxes"}, "user": {"username": "a"},
                                                      "taken_at": 1798000000}]})
        self.assertEqual(threads[0]["who"], "@a on Threads")

    def test_only_unhappy_reviews(self):
        reviews = [{"rating": 2.0, "url": "https://www.g2.com/r/1", "disliked": "Slow support", "author": "Asha",
                    "date": "2026-12-01"},
                   {"rating": 5.0, "url": "https://www.g2.com/r/2", "text": "Lovely", "date": "2026-12-01"}]
        rows = T.rows("treg_g2", {"reviews": reviews}, subject="acme", today=TODAY)
        self.assertEqual([(r["who"], r["source_name"]) for r in rows], [("Asha", "G2 · acme")])


class Calling(unittest.TestCase):
    def test_every_call_is_a_free_one(self):
        log = []
        for source in T.SOURCES:
            T.run(source, "boxes", key="k", send=fake({}, log))
        T.find_person("acme.example", ["Owner"], key="k", send=fake({}, log))
        L.TregLister("k", OFFER, send=fake({}, log)).companies("box makers", "Vadodara", 5)
        self.assertTrue(log)
        self.assertEqual([tool for _m, tool, _b in log if not tool.endswith(":free")], [])

    def test_a_refused_token_a_limit_and_a_failure(self):
        with self.assertRaises(T.TregError):
            T.call("treg.web.search", {}, key="k", send=lambda *a: (401, {}))
        with self.assertRaises(T.TregLimit):
            T.call("treg.web.search", {}, key="k", send=lambda *a: (429, {}))
        self.assertIsNone(T.call("treg.web.search", {}, key="k", send=lambda *a: (500, {})))

    def test_a_customers_own_token_is_not_used_on_the_pool(self):
        with mock.patch.object(G, "pooled", return_value=True):
            self.assertFalse(B.treg_ready({"treg_token": "mine"}))     # our account, once the server says so
        with mock.patch.object(G, "pooled", return_value=False):
            self.assertTrue(B.treg_ready({"treg_token": "mine"}))


class Planning(unittest.TestCase):
    def test_treg_sources_are_asked_first(self):
        plan = B.plan_queries(OFFER, TYPES, B.CHANNELS, treg=True, exa=True)
        by = {}
        for q in plan:
            by.setdefault(q.channel, set()).add(q.source)
        self.assertEqual(by[B.LOCAL], {"treg_maps"})
        self.assertEqual(by[B.ADS], {"treg_ads", "treg_liads"})
        self.assertEqual(by[B.HIRING], {"treg_jobs"})
        self.assertEqual(by[B.NEWS], {"treg_news"})
        self.assertEqual(by[B.ASKING], {"treg_reddit", "treg_x", "treg_threads"})
        self.assertEqual(by[B.TENDER], {"exa"})
        tender = B.plan_queries(OFFER, TYPES, (B.TENDER,), treg=True, exa=False)
        self.assertEqual(tender[0].source, "treg_web")

    def test_a_sellers_advert_posted_as_a_post_is_doubted(self):
        advert = B.Hit(id="1", channel=B.ASKING, kind=B.DECLARED, who="@a", title="Custom boxes for your brand!",
                       snippet="Custom boxes for your brand! DM us to order.", url="u", source="X")
        ask = B.Hit(id="2", channel=B.ASKING, kind=B.DECLARED, who="@b", title="Need a box maker",
                    snippet="We need 500 boxes a month in Vadodara, any suggestions?", url="v", source="X")
        self.assertIn("someone selling services, not buying", B.doubts(advert))
        self.assertEqual(B.doubts(ask), [])

    def test_ads_are_searched_by_what_the_buying_companies_do(self):
        plan = B.plan_queries(OFFER, TYPES, (B.ADS,), treg=True)
        self.assertEqual({q.text for q in plan}, {"small manufacturer"})

    def test_without_a_token_the_new_places_ask_nothing_and_say_why(self):
        self.assertEqual(B.plan_queries(OFFER, TYPES, (B.LOCAL, B.ADS)), [])
        res = B.hunt(OFFER, "boxes", TYPES, (B.LOCAL, B.ADS), lambda q: [])
        self.assertTrue(any("free Treg token" in n for n in res.notes))

    def test_a_competitor_named_in_words_is_read_from_reviews(self):
        offer = B.Offer(text="t", rivals=("Acme Software", "https://www.g2.com/products/beta-crm/reviews"))
        plan = B.plan_queries(offer, TYPES, (B.SWITCHERS,), treg=True)
        self.assertEqual([(q.source, q.text) for q in plan],
                         [("treg_g2", "acme-software"), ("treg_mapreviews", "Acme Software"), ("treg_g2", "beta-crm")])

    def test_free_searches_are_not_priced(self):
        est = B.estimate(OFFER, TYPES, (B.LOCAL, B.HIRING), treg=True)
        self.assertEqual(est["free"], est["searches"])


class Hunting(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ, {"TREG_TOKEN": "", "EXA_API_KEY": "", "MONID_API_KEY": ""})
        patch.start()
        self.addCleanup(patch.stop)
        pool = mock.patch.object(G, "pooled", return_value=False)
        pool.start()
        self.addCleanup(pool.stop)

    def test_a_local_business_arrives_with_its_number_and_is_not_hidden_as_weak(self):
        def ask(prompt, purpose, json_mode=True, temperature=0.2):
            if "PLANNED SEARCHES" in prompt:
                return "{}"
            ids = [B.hit_id(T.maps_link(p)) for p in ("P1", "P2")]
            self.assertIn("Google Maps listing", prompt)
            return '{"results": [%s]}' % ", ".join(
                '{"id": "%s", "role": "buyer", "fit": 80, "intent": 5, "why": "packs goods"}' % i for i in ids)
        with mock.patch.object(T, "_send", fake({"treg.google.serp.maps": MAPS})), mock.patch.object(B, "SCORE_PAUSE", 0):
            search = B.make_search({"treg_token": "k"}, (B.LOCAL,))
            res = B.hunt(OFFER, "boxes", TYPES, (B.LOCAL,), search, ask, treg=True)
        self.assertEqual(len(res.hits), 2)
        acme = next(h for h in res.hits if h.who == "Acme Cartons")
        self.assertFalse(acme.weak)
        lead = B.to_lead(acme)
        self.assertEqual((lead.phone, lead.extra["website"]), ("+910000000001", "http://www.acme-cartons.example/"))
        self.assertEqual(B.hit_from_dict(B.asdict(acme)).phone, "+910000000001")

    def test_an_advertisers_card_is_not_taken_for_a_social_feed(self):
        self.assertFalse(B.blocked("https://www.facebook.com/ads/library/?id=1"))
        self.assertTrue(B.blocked("https://www.facebook.com/someone/posts/1"))

    def test_a_used_up_tool_falls_back_to_exa_and_is_said_once(self):
        cfg = {"treg_token": "k", "exa_api_key": "e"}
        with mock.patch.object(T, "_send", lambda *a: (429, {})), \
                mock.patch.object(B, "_exa_direct", return_value=[{"url": "u"}]):
            search = B.make_search(cfg, (B.NEWS,))
            q = B.Query(B.NEWS, "smb", "plant", source="treg_news")
            self.assertEqual(search(q), [{"url": "u"}])
            self.assertEqual(search(q), [{"url": "u"}])
        self.assertEqual(len(search.errors), 1)
        self.assertIn("news search", search.errors[0])

    def test_a_token_alone_is_enough_to_search(self):
        self.assertIsNotNone(B.make_search({"treg_token": "k"}, (B.HIRING,)))
        self.assertIsNone(B.make_search({}, (B.HIRING,)))

    def test_the_company_list_without_exa(self):
        answers = {"treg.companies.search": {"companies": [{"domain": "acme.example", "organization": "Acme"}]},
                   "treg.companies.enrich": {"name": "Acme", "description": "Makes pumps.", "employees": "11 to 50",
                                             "location": "Vadodara", "country": "IN"}}
        lister = L.TregLister("k", OFFER, send=fake(answers))
        rows = lister.companies("small manufacturer", "Vadodara", 6)
        self.assertEqual((rows[0]["name"], rows[0]["headcount"], rows[0]["hq"]), ("Acme", 11, "Vadodara, India"))
        self.assertEqual(L.gate(rows[0], OFFER), "")
        self.assertIsInstance(L.make_lister({"treg_token": "k"}), L.TregLister)
        self.assertIsInstance(L.make_lister({"treg_token": "k", "exa_api_key": "e"}), L.Lister)

    def test_the_person_is_named_and_only_a_checked_address_is_given(self):
        answers = {"treg.people.search": {"people": [{"name": "Asha Rao", "title": "Purchase manager"}]},
                   "treg.people.email.find": {"email": "asha@acme.example"},
                   "treg.people.email.verify": {"status": "valid"}}
        got = T.find_person("acme.example", ["Purchase manager"], key="k", send=fake(answers))
        self.assertEqual((got["name"], got["email"]), ("Asha Rao", "asha@acme.example"))
        answers["treg.people.email.verify"] = {"status": "risky"}
        self.assertEqual(T.find_person("acme.example", [], key="k", send=fake(answers))["email"], "")


@pytest.mark.pooled
class OnOurAccount(unittest.TestCase):
    """What customers run: no Treg token here, every search goes to Prism's server and is charged there."""

    def setUp(self):
        self.asked = []                                  # (path, body) the server got
        self.ready, self.boom = True, None
        G.set_transport(self.server)
        auth = mock.patch.object(G, "_auth_body", lambda **extra: {"license_id": "L-TEST", "device_fp": "D", **extra})
        auth.start()
        self.addCleanup(auth.stop)
        self.addCleanup(G.forget)

    def server(self, path, body):
        if path.endswith("/status"):
            return {"balance": 100, "ready": {"hunt": True, "buyer_search": self.ready},
                    "rates": {"buyer_search": {"credits": 1}, "hunt": {"credits": 1}}}
        self.asked.append((path, body))
        if self.boom:
            raise self.boom
        if path.endswith("/buyer-contact"):
            return {"result": {"person": {"name": "Asha Rao", "title": "Purchase manager",
                                          "email": "asha@acme.example"}}, "charged": 2, "balance": 98}
        return {"result": {"output": MAPS}, "charged": 1, "balance": 99}

    def test_no_token_here_and_the_server_says_when_it_is_on(self):
        self.assertEqual(T.api_key({"treg_token": "mine"}), "")          # not asked yet
        self.assertFalse(G.asked())
        G.status()
        self.assertEqual(T.api_key({"treg_token": "mine"}), T.POOL)
        self.assertTrue(B.treg_ready({}))
        self.ready = False
        G.status()
        self.assertFalse(B.treg_ready({"treg_token": "mine"}))

    def test_a_server_with_neither_lookup_means_no_model_call_and_no_search(self):
        from addons.leads.workers import BuyerHuntWorker
        asked, failed = [], []
        kind = B.BuyerType(key="m", name="Manufacturers", needs=["boxes"], triggers=["new plant"])
        w = BuyerHuntWorker(B.Offer(text="boxes", ideal="small firms"), "", [kind], (B.HIRING, B.ADS), {})
        w.failed.connect(failed.append)
        with mock.patch.object(B, "make_search", return_value=lambda q: asked.append("search") or []), \
                mock.patch.object(B, "make_ask", return_value=lambda *a, **k: asked.append("ask") or "{}"), \
                mock.patch.object(G, "status", return_value={}), \
                mock.patch.object(G, "ready", return_value=False):
            w.run()
        self.assertEqual(asked, [])
        self.assertIn("isn't switched on for your account yet", failed[0])

    def test_a_search_goes_to_our_server_with_the_tool_and_its_arguments(self):
        G.status()
        with mock.patch.object(T, "_send", side_effect=AssertionError("asked Treg from the customer's machine")):
            rows = T.run("treg_maps", "box makers in Vadodara", key=T.api_key({}))
        self.assertEqual(rows[0]["title"], "Acme Cartons")
        path, body = self.asked[-1]
        self.assertTrue(path.endswith("/v1/leads/buyer-search"))
        self.assertEqual((body["tool"], body["args"]["q"]), ("treg.google.serp.maps", "box makers in Vadodara"))
        self.assertTrue(body["idem_key"])

    def test_no_credits_stops_with_the_servers_sentence_and_a_failed_search_is_only_that(self):
        G.status()
        self.boom = G.OutOfCredits("INSUFFICIENT_CREDITS", "Not enough credits.", {"balance": 0})
        with self.assertRaises(T.TregError) as caught:
            T.call("treg.web.search", {"q": "x"}, key=T.POOL)
        self.assertEqual(str(caught.exception), "Not enough credits.")
        G.forget()
        self.boom = G.GatewayError("PROVIDER_ERROR", "It didn't work.")
        self.assertIsNone(T.call("treg.web.search", {"q": "x"}, key=T.POOL))

    def test_the_person_is_one_charged_lookup(self):
        G.status()
        who = T.find_person("www.acme.example", ["purchase manager"], key=T.api_key({}))
        self.assertEqual((who["email"], who["charged"]), ("asha@acme.example", 2))
        self.assertEqual([p.rsplit("/", 1)[1] for p, _ in self.asked], ["buyer-contact"])

    def test_the_price_counts_the_extra_searches_and_company_details(self):
        channels = (B.LIST, B.LOCAL, B.HIRING)
        plan = B.plan_queries(OFFER, TYPES, channels, treg=True)
        est = B.estimate(OFFER, TYPES, channels, treg=True, free_list=True, shared=True)
        listed = sum(1 for q in plan if q.channel == B.LIST)
        extra = sum(1 for q in plan if q.source.startswith("treg_"))
        self.assertEqual(est["free"], 0)
        self.assertEqual(est["more"], extra + listed + B.LIST_SIGNALS)
        self.assertEqual(est["details"], min(L.TregLister.DETAILS_MAX, L.TregLister.DETAILS_PER_SEARCH * listed))
        self.assertGreaterEqual(est["searches"], est["more"])

    def test_a_competitors_google_reviews_cost_two_searches(self):
        offer = B.Offer(text="crm", regions="India", rivals=("Acme Software",))
        est = B.estimate(offer, TYPES, (B.SWITCHERS,), treg=True, shared=True)
        self.assertEqual((est["searches"], est["more"]), (3, 3))

    def test_the_screen_asks_for_no_token_and_names_no_provider(self):
        page = BuyersPage()
        page.set_treg(True, shared=True)
        self.assertTrue(page.treg_edit.isHidden() and page.treg_btn.isHidden())
        self.assertIn("1 credit", page.treg_note.text())
        self.assertNotIn("Treg", page.treg_note.text())
        page.set_treg(False, shared=True)
        self.assertTrue(page.treg_note.isHidden())


class Screen(unittest.TestCase):
    def test_the_two_new_places_and_the_token_box(self):
        page = BuyersPage()
        self.assertEqual(page.channel_boxes[B.LOCAL].text(), "Local businesses")
        self.assertEqual(page.channel_boxes[B.ADS].text(), "Running ads now")
        self.assertEqual(page.treg_edit.echoMode(), QLineEdit.Password)
        self.assertIn("treg.to", page.treg_note.text())
        saved = []
        page.tregSaved.connect(saved.append)
        page.treg_edit.setText("  token-123  ")
        page.treg_btn.click()
        self.assertEqual(saved, ["token-123"])
        page.set_treg(True)
        self.assertEqual(page.treg_edit.text(), "")
        self.assertIn("at no cost", page.treg_note.text())


if __name__ == "__main__":
    unittest.main()
