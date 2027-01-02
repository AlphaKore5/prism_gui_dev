"""What Prism may do on its own: one test for each rule (plan, section 3.3)."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from decimal import Decimal

import pytest

from agentkit.contracts import Action, JobSpec, Mode, Risk
from agentkit.rules import OwnerSettings, Situation, Verdict, decide

THURSDAY_10AM = datetime(2026, 12, 10, 10, 0)
SUNDAY_10AM = datetime(2026, 12, 13, 10, 0)

SEND = JobSpec("inquiry.send_quote", "Send a quote", Risk.SEND)
DRAFT = JobSpec("inquiry.draft_quote", "Draft a quote", Risk.PREPARE)
QUOTE = Action(SEND.key, "quote:INQ-0147:v1", "Send Mehta Engineering their quote",
               amount=Decimal("84252"), recipients=("purchase@mehtaeng.example",))
TRUSTED = OwnerSettings(modes={SEND.key: Mode.JUST_DO})
FINE = Situation(now=THURSDAY_10AM)


def verdict(action=QUOTE, job=SEND, settings=TRUSTED, situation=FINE, approved=False):
    d = decide(action, job, settings, situation, approved=approved)
    assert d.reason, "every decision says why, in words"
    return d.verdict, d.rule


def test_a_trusted_job_with_nothing_unusual_runs_by_itself():
    assert verdict() == (Verdict.DO, "automatic")


def test_a_new_customer_starts_with_everything_asking_first():
    assert verdict(settings=OwnerSettings()) == (Verdict.ASK, "ask_first")


def test_pause_stops_anything_that_reaches_outside_but_not_reading():
    paused = replace(TRUSTED, paused=True)
    assert verdict(settings=paused) == (Verdict.WAIT, "paused")
    draft = replace(QUOTE, job=DRAFT.key)
    assert verdict(draft, DRAFT, paused) == (Verdict.DO, "inward")


def test_1_not_licensed_is_refused():
    assert verdict(situation=replace(FINE, licensed=False)) == (Verdict.REFUSE, "licence")


def test_2_a_missing_detail_stops_the_job_even_after_a_yes():
    lacking = replace(FINE, missing_details=("company.bank",))
    assert verdict(situation=lacking) == (Verdict.ASK, "missing_detail")
    assert verdict(situation=lacking, approved=True) == (Verdict.ASK, "missing_detail")


@pytest.mark.parametrize("state", ["done", "running", "unsure", "cancelled"])
def test_3_what_has_happened_is_never_started_again_even_with_a_yes(state):
    again = replace(FINE, ledger_state=state)
    assert verdict(situation=again) == (Verdict.REFUSE, "already")
    assert verdict(situation=again, approved=True) == (Verdict.REFUSE, "already")


def test_3_a_failed_one_waits_for_the_owner_to_try_again():
    failed = replace(FINE, ledger_state="failed")
    assert verdict(situation=failed) == (Verdict.REFUSE, "failed")
    assert verdict(situation=failed, approved=True) == (Verdict.DO, "approved")


@pytest.mark.parametrize("risk", [Risk.SPEND, Risk.PUBLISH, Risk.COMMIT])
def test_4_spending_publishing_and_committing_always_ask_whatever_the_setting(risk):
    job = JobSpec("x.job", "A job", risk)
    action = replace(QUOTE, job=job.key)
    assert not job.may_be_automatic
    assert verdict(action, job, OwnerSettings(modes={job.key: Mode.JUST_DO})) == (Verdict.ASK, "always_ask")


def test_5_ask_first_asks():
    assert verdict(settings=OwnerSettings(modes={SEND.key: Mode.ASK_FIRST})) == (Verdict.ASK, "ask_first")


def test_6_a_price_never_confirmed_is_asked_about():
    unsure = replace(FINE, unconfirmed_facts=("price:L-bracket",))
    assert verdict(situation=unsure) == (Verdict.ASK, "unconfirmed")


def test_7_a_discount_asks():
    assert verdict(replace(QUOTE, discount=True)) == (Verdict.ASK, "discount")


def test_8_above_the_limit_asks_and_at_the_limit_does_not():
    assert verdict(replace(QUOTE, amount=Decimal("100000.01"))) == (Verdict.ASK, "amount")
    assert verdict(replace(QUOTE, amount=Decimal("100000"))) == (Verdict.DO, "automatic")


def test_9_writing_to_somebody_new_asks():
    stranger = replace(FINE, new_recipients=("someone@else.example",))
    assert verdict(situation=stranger) == (Verdict.ASK, "new_recipient")


def test_10_the_daily_limit_holds_even_after_a_yes():
    full = replace(FINE, sent_today=50)
    assert verdict(situation=full) == (Verdict.WAIT, "daily_limit")
    assert verdict(situation=full, approved=True) == (Verdict.WAIT, "daily_limit")


@pytest.mark.parametrize("moment", [SUNDAY_10AM, datetime(2026, 12, 10, 8, 59), datetime(2026, 12, 10, 19, 0)])
def test_11_outside_sending_hours_waits_unless_the_owner_pressed_send(moment):
    late = replace(FINE, now=moment)
    assert verdict(situation=late) == (Verdict.WAIT, "hours")
    assert verdict(situation=late, approved=True) == (Verdict.DO, "approved")


def test_12_done_for_you_goes_to_our_team():
    assert verdict(settings=replace(TRUSTED, done_for_you=True)) == (Verdict.TEAM, "team")


def test_a_send_with_nobody_to_send_to_is_refused():
    assert verdict(replace(QUOTE, recipients=())) == (Verdict.REFUSE, "no_recipient")


def test_an_action_cannot_borrow_another_jobs_permission():
    with pytest.raises(ValueError):
        decide(QUOTE, DRAFT, TRUSTED, FINE)


def test_money_is_never_a_float():
    with pytest.raises(TypeError):
        Action("a.b", "k", "s", amount=84252.0)


def test_an_action_without_a_key_cannot_exist():
    with pytest.raises(ValueError):
        Action("a.b", "  ", "s")
