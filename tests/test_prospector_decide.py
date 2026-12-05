"""Qualifying with Exa Decisions (4-Dec-2026): the why-now news search answers the case file's questions with
probabilities, so no model call scores a lead. These hold it to the same rubric qualify.py enforces:

  · hot needs Need AND Timing; warm needs fit and one real pass; everything else is cold;
  · an unsure answer is "unknown", never a pass; Need/Timing/Competition rest only on news actually found;
  · a negative signal fails Timing; a competitor already in place fails Competition;
  · the engine asks the questions on the search and makes no model call when Exa answered,
    and falls back to the model when it did not.

No network, no key, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from prospector import decide as D                    # noqa: E402
from prospector import engine as E                    # noqa: E402
from prospector import gateway as G                   # noqa: E402
from prospector.models import Lead, Signal            # noqa: E402

OFFER = "MES and shop-floor automation for discrete manufacturers"


def lead(title="Head of Digital Transformation"):
    return Lead(name="Asha Rao", title=title, company="Acme Works")


NEWS = [Signal(title="Acme Works opens a new plant in Pune", snippet="capacity doubles", url="https://n.example/1",
               published="2026-11-20", source="n.example")]


def yes(p):
    return {"type": "noul", "noul": p}


class TheQuestions(unittest.TestCase):
    def test_they_name_the_company_and_the_offer_and_ask_authority_by_title(self):
        q = D.questions(lead(), OFFER)
        self.assertIn("Acme Works", q["decisionPrompt"])
        self.assertEqual(q["questions"]["fit"]["type"], "score")
        self.assertIn(OFFER, q["questions"]["need"]["instructions"])
        self.assertIn("Head of Digital Transformation", q["questions"]["authority"]["instructions"])
        self.assertEqual(set(q["questions"]["segment"]["criteria"]), {"smb", "mid_market", "enterprise"})

    def test_no_title_no_authority_question(self):
        self.assertNotIn("authority", D.questions(lead(title=""), OFFER)["questions"])


class TheCaseFile(unittest.TestCase):
    def test_need_and_timing_sure_make_it_hot(self):
        d = D.to_dossier(lead(), NEWS, {"fit": {"type": "score", "score": 2.7, "confidence": 0.9},
                                        "need": yes(0.91), "timing": yes(0.86), "authority": yes(0.8),
                                        "segment": {"type": "choice", "choice": "mid_market",
                                                    "probabilities": {"mid_market": 0.9}}})
        by = {x.name: x for x in d.dimensions}
        self.assertEqual((d.verdict, d.status), ("hot", "ok"))
        self.assertEqual((by["Fit"].verdict, by["Need"].verdict, by["Timing"].verdict), ("pass", "pass", "pass"))
        self.assertEqual(by["Need"].source, "S1")
        # 5-Dec-2026: every line gives its reason in plain words -- the headline behind it, quoted -- and no
        # provider's name or bare percentage ("Exa: 91% yes" was all a customer saw).
        self.assertIn("“Acme Works opens a new plant in Pune”", by["Need"].evidence)
        self.assertIn("Acme Works opens a new plant", by["Timing"].evidence)
        self.assertIn("As Head of Digital Transformation", by["Authority"].evidence)
        for x in d.dimensions:
            self.assertTrue(x.evidence, x.name)
            self.assertNotIn("Exa", x.evidence)
            self.assertNotIn("%", x.evidence)
        self.assertTrue(d.summary.startswith("Mid-sized company · a clear fit for what you sell"), d.summary)
        self.assertEqual(d.opener, "")                       # Groq writes the e-mail, when one is drafted

    def test_an_unknown_line_says_why(self):
        d = D.to_dossier(lead(), NEWS, {"need": yes(0.55)})
        by = {x.name: x for x in d.dimensions}
        self.assertEqual(by["Need"].evidence, "The news found doesn't say either way.")
        bare = D.to_dossier(lead(title=""), [], {})
        bby = {x.name: x for x in bare.dimensions}
        self.assertEqual(bby["Timing"].evidence, "No recent news found about Acme Works.")
        self.assertEqual(bby["Authority"].evidence, "No job title to judge from.")
        self.assertEqual(bare.summary, "No recent news found about Acme Works.")

    def test_an_unsure_answer_is_unknown_never_a_pass(self):
        d = D.to_dossier(lead(), NEWS, {"need": yes(0.55), "timing": yes(0.4)})
        by = {x.name: x for x in d.dimensions}
        self.assertEqual((by["Need"].verdict, by["Timing"].verdict), ("unknown", "unknown"))
        self.assertEqual(d.verdict, "cold")

    def test_without_news_need_and_timing_rest_on_nothing(self):
        d = D.to_dossier(lead(), [], {"need": yes(0.95), "timing": yes(0.95),
                                      "fit": {"type": "score", "score": 3, "confidence": 0.9}})
        by = {x.name: x for x in d.dimensions}
        self.assertEqual((by["Need"].verdict, by["Timing"].verdict), ("unknown", "unknown"))
        self.assertNotEqual(d.verdict, "hot")

    def test_a_competitor_in_place_fails_competition_and_bad_news_fails_timing(self):
        bad = [Signal(title="Acme Works announces layoffs", snippet="", url="u", published="2026-11-01", source="s")]
        d = D.to_dossier(lead(), bad, {"need": yes(0.9), "timing": yes(0.9), "competition": yes(0.85)})
        by = {x.name: x for x in d.dimensions}
        self.assertEqual((by["Competition"].verdict, by["Timing"].verdict), ("fail", "fail"))
        self.assertNotEqual(d.verdict, "hot")

    def test_an_unsure_authority_is_read_from_the_title(self):
        # 5-Dec-2026: all three leads qualified that day had Authority unknown, a Managing Director among them.
        def auth(title, answers=None):
            d = D.to_dossier(lead(title=title), NEWS, answers if answers is not None else {"authority": yes(0.5)})
            return next(x for x in d.dimensions if x.name == "Authority")
        self.assertEqual(auth("Managing Director").verdict, "pass")
        self.assertEqual(auth("Plant Head").verdict, "pass")
        self.assertEqual(auth("Purchase Manager").verdict, "warn")
        self.assertEqual(auth("Graduate Engineer Trainee").verdict, "fail")
        self.assertEqual(auth("Consultant").verdict, "fail")
        self.assertEqual(auth("Quality").verdict, "unknown")
        self.assertIn("“Quality”", auth("Quality").evidence)
        # A sure answer from the news wins over the title.
        self.assertEqual(auth("Managing Director", {"authority": yes(0.1)}).verdict, "fail")

    def test_a_good_fit_and_one_pass_is_warm(self):
        d = D.to_dossier(lead(), NEWS, {"fit": {"type": "score", "score": 1.6, "confidence": 0.8},
                                        "budget": yes(0.8)})
        self.assertEqual(d.verdict, "warm")


class _Provider:
    """A news provider that can carry Decisions: what was asked, and the answers it hands back."""
    name = "exa"

    def __init__(self, answers):
        self._answers, self.asked, self.errored, self.answers = answers, [], False, None

    def decides(self):
        return True

    def fetch(self, lead, focus="", decisions=None):
        self.asked.append(decisions)
        self.answers = self._answers
        return list(NEWS)


class TheEngine(unittest.TestCase):
    def test_exa_answers_score_the_lead_and_no_model_is_called(self):
        provider = _Provider({"need": yes(0.9), "timing": yes(0.9)})
        with mock.patch.object(E.Qualifier, "qualify", side_effect=AssertionError("model called")):
            res = E.run_leads([lead()], OFFER, {}, limit=1, provider=provider)
        self.assertEqual(res.dossiers[0].verdict, "hot")
        self.assertEqual(set(provider.asked[0]["questions"]) >= {"fit", "need", "timing"}, True)

    def test_without_answers_the_model_scores_as_before(self):
        provider = _Provider({})
        with mock.patch.object(E.Qualifier, "qualify", return_value=D.to_dossier(lead(), [], {})) as q:
            E.run_leads([lead()], OFFER, {}, limit=1, provider=provider)
        self.assertEqual(q.call_count, 1)


@pytest.mark.pooled
class OnThePool(unittest.TestCase):
    def test_the_scored_search_goes_to_the_server_and_its_answers_come_back(self):
        from prospector import signals as S
        calls = []

        def server(path, body):
            op = path.rsplit("/", 1)[-1]
            calls.append((op, body))
            if op == "status":
                return {"balance": 50, "rates": {}, "ready": {"qualify_exa": True}}
            if op == "qualify-search":
                return {"result": {"results": [{"title": "Acme Works opens a plant", "url": "https://n.example/1",
                                                "publishedDate": "2026-11-20", "highlights": ["new plant"]}],
                                   "answers": {"need": yes(0.9)}}, "units": 1, "charged": 1, "balance": 49}
            raise AssertionError(path)
        G.set_transport(server)
        self.addCleanup(G.forget)
        patch = mock.patch.object(G, "_auth_body", lambda **e: {"license_id": "L", "device_fp": "D", **e})
        patch.start()
        self.addCleanup(patch.stop)
        G.status()
        provider = S.ExaSignalProvider("pool")
        self.assertTrue(provider.decides())
        got = provider.fetch(lead(), decisions=D.questions(lead(), OFFER))
        self.assertEqual(len(got), 1)
        self.assertEqual(provider.answers["need"]["noul"], 0.9)
        sent = [b for op, b in calls if op == "qualify-search"][0]
        self.assertIn("fit", sent["decisions"]["questions"])


if __name__ == "__main__":
    unittest.main()
