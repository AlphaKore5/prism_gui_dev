"""Business details and learned facts."""
from __future__ import annotations

import pytest

from agentkit.details import Details, State
from agentkit.facts import CONFIRMED, CORRECTED, Fact, Facts
from agentkit.store import StoreDamaged

PRICE = Fact("price:L-bracket", "inquiry", "L bracket is ₹310 a piece", "310", "Your quote of 3 November")


@pytest.fixture
def details(tmp_path):
    return Details(str(tmp_path / "details.json"))


@pytest.fixture
def facts(tmp_path):
    return Facts(str(tmp_path / "facts.json"))


def test_a_detail_prism_found_is_not_filled_until_the_owner_says_so(details):
    assert details.get("company.bank").state is State.MISSING
    details.found("company.bank", "HDFC, ending 4417", "Read from cheque.jpg")
    assert details.get("company.bank").state is State.CHECK
    assert details.not_filled(["company.bank"]) == ("company.bank",)
    details.confirm("company.bank")
    assert details.get("company.bank").state is State.FILLED
    assert details.get("company.bank").source == "Read from cheque.jpg"
    assert details.not_filled(["company.bank"]) == ()


def test_something_found_never_replaces_what_the_owner_typed(details):
    details.set("company.bank", "SBI, ending 1111")
    details.found("company.bank", "HDFC, ending 4417", "Read from an e-mail")
    assert details.get("company.bank").value == "SBI, ending 1111"


def test_what_the_add_ons_already_hold_is_not_asked_again(tmp_path):
    settings = {"company.name": "Aarav Precision Works"}
    details = Details(str(tmp_path / "d.json"), existing=lambda key: settings.get(key, ""))
    assert details.get("company.name").state is State.FILLED
    assert details.get("company.name").source == "Your settings"
    assert details.get("company.bank").state is State.MISSING


@pytest.mark.parametrize("key,bad", [("company.gstin", "24ABCDE"), ("company.upi", "not a upi"),
                                     ("company.name", "   ")])
def test_a_wrong_looking_value_is_refused(details, key, bad):
    with pytest.raises(ValueError):
        details.set(key, bad)
    assert details.get(key).state is State.MISSING


def test_a_gst_number_is_tidied(details):
    assert details.set("company.gstin", " 24abcde1234f1z5 ").value == "24ABCDE1234F1Z5"


def test_there_is_nothing_to_confirm_when_it_is_missing(details):
    with pytest.raises(ValueError):
        details.confirm("company.bank")


def test_details_survive_a_restart(tmp_path):
    Details(str(tmp_path / "d.json")).set("company.name", "Aarav")
    assert Details(str(tmp_path / "d.json")).get("company.name").value == "Aarav"


def test_a_learned_price_may_not_be_used_until_confirmed(facts):
    facts.learn(PRICE)
    assert facts.not_confirmed([PRICE.key]) == (PRICE.key,)
    facts.confirm(PRICE.key)
    assert facts.not_confirmed([PRICE.key]) == ()
    assert facts.get(PRICE.key).status == CONFIRMED


def test_a_correction_beats_anything_learned_later(facts):
    facts.learn(PRICE)
    facts.correct(PRICE.key, "325", "L bracket is ₹325 a piece")
    facts.learn(PRICE)                      # old mail read again
    assert facts.get(PRICE.key).value == "325"
    assert facts.get(PRICE.key).status == CORRECTED


def test_a_forgotten_fact_does_not_come_back(facts):
    facts.learn(PRICE)
    facts.forget(PRICE.key)
    facts.learn(PRICE)
    assert facts.about("inquiry") == []
    assert facts.not_confirmed([PRICE.key]) == (PRICE.key,)


def test_the_owner_can_teach_something_new(facts):
    facts.tell("rule:no-credit-shah", "payments", "no credit", "Never give Shah Traders credit")
    assert [f.text for f in facts.about("payments")] == ["Never give Shah Traders credit"]


def test_an_unknown_fact_counts_as_unconfirmed(facts):
    assert facts.not_confirmed(["price:never-seen"]) == ("price:never-seen",)


def test_a_damaged_file_is_reported_and_left_as_it_is(tmp_path):
    path = tmp_path / "facts.json"
    path.write_text("{ half a fi", encoding="utf-8")
    with pytest.raises(StoreDamaged):
        Facts(str(path)).learn(PRICE)
    assert path.read_text(encoding="utf-8") == "{ half a fi"
