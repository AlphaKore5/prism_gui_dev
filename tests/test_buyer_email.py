"""Find buyers — "Write an e-mail" (28-Nov-2026, the owner on a Freelancer.com project: "there should be an option to
contact them not from here but from some source like mail… an option that drafts a mail according to the context").

  - the e-mail is drafted from the card's own text, never mentions where it was posted, and names the company when
    the post does ("Introduce Shree Balaji Agro Industries…");
  - the address is the one the company's OWN website publishes (contact page first), never guessed; when the site
    gives only a phone, the phone is shown instead (Shree Balaji Agro's site, 28-Nov-2026);
  - the owner opens it in their own mail, copies it, or saves the company to People with the draft as a note.
    Prism never sends it.

No network, no real ~/.prism; no event loop is run."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication                       # noqa: E402

import core_bridge  # noqa: F401,E402
from addons.leads import buyers_controller as BC                # noqa: E402
from addons.leads import buyers_page as BP                      # noqa: E402
from addons.leads import contacts as CT                         # noqa: E402
from prospector import buyers as B                              # noqa: E402
from prospector import contact_find as CF                       # noqa: E402
from prospector import gateway as G                             # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)
OFFER = B.Offer("Lead lists and WhatsApp follow-up for Indian SMBs", ideal="Indian manufacturers")


def _project(**kw):
    base = dict(id="p1", channel=B.PROJECTS, kind=B.DECLARED, who="Client on Freelancer.com",
                title="Telecalling Warm Leads for Hydraulics Cylinders",
                snippet="Introduce Shree Balaji Agro Industries and our hydraulic cylinder products. Share catalogues on "
                        "WhatsApp and follow up.", url="https://www.freelancer.com/projects/x", source="Freelancer.com")
    base.update(kw)
    return B.Hit(**base)


class TheAddressOnTheirOwnSite(unittest.TestCase):
    SITE = {
        "https://acme.in/": '<a href="/reach-us">Get in touch</a><p>Call 98765 43210</p>'
                            '<script>var id=8666666666; var u="x@sentry.io";</script>',
        "https://acme.in/reach-us": '<a href="mailto:noreply@acme.in">x</a> sales@acme.in · priya@gmail.com',
    }

    def fetch(self, url):
        return self.SITE.get(url, "")

    def test_the_contact_page_the_site_links_to_is_read_and_the_enquiry_box_wins(self):
        email, page, phones = CF.on_site("www.acme.in", self.fetch)
        self.assertEqual((email, page), ("sales@acme.in", "https://acme.in/reach-us"))
        self.assertEqual(phones, ["+919876543210"])                 # the script's id and the placeholder are not phones

    def test_no_reply_images_and_trackers_are_never_an_address(self):
        found = CF.addresses('logo@2x.png a@b.webp noreply@acme.in info@acme.in x@sentry.io')
        self.assertEqual(found, ["noreply@acme.in", "info@acme.in"])
        self.assertEqual(CF.best(found, "acme.in"), "info@acme.in")

    def test_a_site_with_only_a_phone_gives_the_phone_and_no_address(self):
        email, page, phones = CF.on_site("onlyphone.in", lambda u: "<p>+91-80 4827 4423</p>" if u.endswith(".in/") else "")
        self.assertEqual((email, page, phones), ("", "", ["+918048274423"]))

    def test_the_company_is_looked_up_by_name_and_nothing_is_guessed(self):
        r = CF.find("Acme Hydraulics", lookup=lambda name: "acme.in", fetch=self.fetch)
        self.assertEqual((r["domain"], r["email"]), ("acme.in", "sales@acme.in"))
        nothing = CF.find("Nobody Ltd", lookup=lambda name: "", fetch=self.fetch)
        self.assertEqual((nothing["domain"], nothing["email"], nothing["phones"]), ("", "", []))


class TheDraft(unittest.TestCase):
    def test_no_model_says_so(self):
        with self.assertRaises(B.BuyersError):
            B.draft_email(OFFER, "s", _project(), None)

    def test_the_company_the_post_names_is_used_when_the_card_only_says_client(self):
        ask = lambda *a: '{"company": "Shree Balaji Agro Industries", "subject": "Dealers for your cylinders", "body": "Hello"}'
        mail = B.draft_email(OFFER, "s", _project(), ask)
        self.assertEqual(mail, {"company": "Shree Balaji Agro Industries", "subject": "Dealers for your cylinders",
                                "body": "Hello"})
        named = B.draft_email(OFFER, "s", _project(who="Atharva Industries"), ask)
        self.assertEqual(named["company"], "Atharva Industries")       # a card that already names it keeps its name

    def test_the_prompt_never_mentions_where_it_was_posted_and_an_empty_answer_is_refused(self):
        self.assertIn("Do not mention the site or app where it was posted", B.email_prompt(OFFER, "s", _project()))
        with self.assertRaises(B.BuyersError):
            B.draft_email(OFFER, "s", _project(), lambda *a: '{"subject": "", "body": ""}')


class _Host:
    def __init__(self, folder):
        self.folder, self.cfg = folder, {}
        self.kept = []

        class _S:
            text = ""

            def setText(s, t):
                s.text = t
        self._status = _S()

    def _contacts_dir(self):
        return os.path.join(self.folder, "leads", "contacts")

    def _keep_as_contacts(self, leads, via, list_name=""):
        CT.save(self._contacts_dir(), leads, via=via)
        self.kept.append(list(leads))
        return True

    def _confirm_pool(self, title, lines):
        return True

    def _refresh_credits(self):
        pass


class TheScreen(unittest.TestCase):
    MAIL = {"company": "Shree Balaji Agro Industries", "domain": "shribalajiagroindustries.com", "email": "",
            "found_on": "", "phones": ["+918048274423"], "subject": "Dealers for your cylinders", "body": "Hello there"}

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.host = _Host(self.root)
        self.page = BP.BuyersPage()
        self.addCleanup(self.page.deleteLater)
        self.ctl = BC.BuyersController(self.host, self.page)
        direct = mock.patch.object(G, "pooled", return_value=False)
        direct.start()
        self.addCleanup(direct.stop)

    def test_the_card_offers_write_an_e_mail_and_runs_one_draft(self):
        started = []
        with mock.patch.object(BC, "BuyerEmailWorker") as W:
            W.return_value.start.side_effect = lambda: started.append(1)
            self.page.panel.show_hit(_project())
            self.page.panel.email_btn.click()
        self.assertEqual(started, [1])

    def test_the_window_shows_the_draft_the_phone_and_says_the_site_has_no_address(self):
        from addons.leads.buyers_reply import EmailDialog
        d = EmailDialog(_project(), self.MAIL)
        self.addCleanup(d.deleteLater)
        self.assertEqual((d.to_edit.text(), d.subject_edit.text(), d.editor.toPlainText()),
                         ("", "Dealers for your cylinders", "Hello there"))
        self.assertIn("publishes no address", d.where.text())
        self.assertIn("+918048274423", d.phones.text())

    def test_open_in_my_mail_carries_the_edited_e_mail(self):
        from addons.leads.buyers_reply import EmailDialog
        d = EmailDialog(_project(), self.MAIL)
        self.addCleanup(d.deleteLater)
        d.to_edit.setText("sales@shribalaji.in")
        d.subject_edit.setText("Hi & welcome")
        self.assertEqual(d.mailto(), "mailto:sales%40shribalaji.in?subject=Hi%20%26%20welcome&body=Hello%20there")
        opened = []
        with mock.patch("addons.leads.buyers_reply.QDesktopServices.openUrl", lambda url: opened.append(url.toString())):
            d.open_mail()
        self.assertTrue(opened and opened[0].startswith("mailto:"))

    def test_save_to_people_keeps_the_company_the_address_and_the_draft(self):
        hit = _project()
        self.ctl._current = {"id": "", "hits": [hit], "stats": {}, "notes": []}
        self.ctl._save_email(hit, {**self.MAIL, "email": "sales@shribalaji.in"})
        saved = CT.list_contacts(self.host._contacts_dir())
        self.assertEqual(len(saved), 1)
        c = saved[0]
        self.assertEqual((c.lead.company, c.lead.email), ("Shree Balaji Agro Industries", "sales@shribalaji.in"))
        self.assertIn("Subject: Dealers for your cylinders", c.notes[-1]["text"])
        self.assertEqual(hit.decision, B.ACCEPTED)


if __name__ == "__main__":
    unittest.main()
