"""Nothing is ever sent twice: through two threads, a restart, or a crash."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from datetime import datetime
from decimal import Decimal

import pytest

from agentkit import ledger as L
from agentkit.contracts import Action, JobSpec, Mode, NotSent, Outcome, Risk
from agentkit.execute import approve, decline, run, submit
from agentkit.rules import OwnerSettings, Situation, Verdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = datetime(2026, 12, 10, 10, 0)
SEND = JobSpec("inquiry.send_quote", "Send a quote", Risk.SEND)
QUOTE = Action(SEND.key, "quote:INQ-0147:v1", "Send Mehta Engineering their quote",
               amount=Decimal("84252.50"), recipients=("Purchase@MehtaEng.example",),
               facts_used=("price:L-bracket",), payload={"inquiry": "INQ-0147"})
TRUSTED = OwnerSettings(modes={SEND.key: Mode.JUST_DO})
FINE = Situation(now=NOW)


@pytest.fixture
def book(tmp_path):
    return L.Ledger(str(tmp_path / "today" / "ledger.db"))


class Mailbox:
    def __init__(self):
        self.sent = []

    def send(self, action):
        self.sent.append(action.idempotency_key)
        return Outcome.DONE


def test_an_allowed_action_runs_once_however_often_it_is_offered(book):
    mail = Mailbox()
    for _ in range(3):
        submit(book, QUOTE, SEND, TRUSTED, FINE)
        run(book, QUOTE.idempotency_key, mail.send, clock=lambda: NOW)
    assert mail.sent == [QUOTE.idempotency_key]
    assert book.state(QUOTE.idempotency_key) == L.DONE


def test_what_is_read_back_is_what_was_written(book):
    submit(book, QUOTE, SEND, TRUSTED, FINE)
    assert book.get(QUOTE.idempotency_key).action == QUOTE


def test_only_one_of_many_threads_gets_to_send(book):
    submit(book, QUOTE, SEND, TRUSTED, FINE)
    mail, start = Mailbox(), threading.Barrier(8)

    def go():
        start.wait()
        run(book, QUOTE.idempotency_key, mail.send, clock=lambda: NOW)

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert mail.sent == [QUOTE.idempotency_key]


def test_prism_dying_in_the_middle_of_a_send_never_sends_it_again(book):
    """A real second process claims the action and is killed before it can say how it went."""
    submit(book, QUOTE, SEND, TRUSTED, FINE)
    dies = (
        "import os, sys\n"
        "from datetime import datetime\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from agentkit.ledger import Ledger\n"
        "assert Ledger(sys.argv[2]).claim(sys.argv[3], datetime(2026, 12, 10, 10, 0))\n"
        "os._exit(7)\n"
    )
    done = subprocess.run([sys.executable, "-c", dies, ROOT, book.path, QUOTE.idempotency_key], timeout=60)
    assert done.returncode == 7

    again = L.Ledger(book.path)             # Prism starts again
    assert again.recover(NOW) == [QUOTE.idempotency_key]
    assert again.state(QUOTE.idempotency_key) == L.UNSURE

    mail = Mailbox()
    assert submit(again, QUOTE, SEND, TRUSTED, FINE).verdict is Verdict.REFUSE
    run(again, QUOTE.idempotency_key, mail.send, clock=lambda: NOW)
    assert approve(again, QUOTE.idempotency_key, SEND, TRUSTED, FINE).verdict is Verdict.REFUSE
    assert mail.sent == []


def test_an_unknown_error_is_unsure_and_is_not_retried(book):
    submit(book, QUOTE, SEND, TRUSTED, FINE)

    def drops(action):
        raise TimeoutError("the connection dropped")

    assert run(book, QUOTE.idempotency_key, drops, clock=lambda: NOW) == L.UNSURE
    mail = Mailbox()
    run(book, QUOTE.idempotency_key, mail.send, clock=lambda: NOW)
    assert mail.sent == []
    assert "dropped" in book.history(QUOTE.idempotency_key)[-1][1]


def test_when_nothing_left_the_owner_may_try_again(book):
    submit(book, QUOTE, SEND, TRUSTED, FINE)

    def wrong_password(action):
        raise NotSent("The mail password was refused.")

    assert run(book, QUOTE.idempotency_key, wrong_password, clock=lambda: NOW) == L.FAILED
    # not by itself
    assert submit(book, QUOTE, SEND, TRUSTED, FINE).rule == "failed"
    # but with a yes
    assert approve(book, QUOTE.idempotency_key, SEND, TRUSTED, FINE).verdict is Verdict.DO
    mail = Mailbox()
    assert run(book, QUOTE.idempotency_key, mail.send, clock=lambda: NOW) == L.DONE
    assert mail.sent == [QUOTE.idempotency_key]


def test_asking_first_waits_until_the_yes(book):
    mail = Mailbox()
    assert submit(book, QUOTE, SEND, OwnerSettings(), FINE).verdict is Verdict.ASK
    run(book, QUOTE.idempotency_key, mail.send, clock=lambda: NOW)
    assert mail.sent == []
    assert [e.action.idempotency_key for e in book.in_state(L.WAITING)] == [QUOTE.idempotency_key]
    approve(book, QUOTE.idempotency_key, SEND, OwnerSettings(), FINE)
    run(book, QUOTE.idempotency_key, mail.send, clock=lambda: NOW)
    assert mail.sent == [QUOTE.idempotency_key]


def test_a_no_is_final(book):
    submit(book, QUOTE, SEND, OwnerSettings(), FINE)
    decline(book, QUOTE.idempotency_key, NOW)
    assert submit(book, QUOTE, SEND, TRUSTED, FINE).verdict is Verdict.REFUSE
    with pytest.raises(L.BadTransition):
        book.move(QUOTE.idempotency_key, L.APPROVED, NOW)


@pytest.mark.parametrize("situation", [
    Situation(now=NOW, licensed=False),
    Situation(now=NOW, missing_details=("company.bank",)),
    Situation(now=NOW, sent_today=50),
])
def test_what_cannot_happen_yet_leaves_nothing_behind(book, situation):
    """So it is offered again, cleanly, once the reason is gone."""
    submit(book, QUOTE, SEND, TRUSTED, situation)
    assert book.state(QUOTE.idempotency_key) == ""


def test_it_knows_who_has_been_written_to(book):
    assert not book.has_written_to("purchase@mehtaeng.example")
    submit(book, QUOTE, SEND, TRUSTED, FINE)
    assert not book.has_written_to("purchase@mehtaeng.example")     # not sent yet
    run(book, QUOTE.idempotency_key, Mailbox().send, clock=lambda: NOW)
    assert book.has_written_to("  purchase@mehtaeng.EXAMPLE ")


def test_a_finished_action_cannot_be_moved(book):
    submit(book, QUOTE, SEND, TRUSTED, FINE)
    run(book, QUOTE.idempotency_key, Mailbox().send, clock=lambda: NOW)
    for state in (L.APPROVED, L.RUNNING, L.FAILED, L.WAITING):
        with pytest.raises(L.BadTransition):
            book.move(QUOTE.idempotency_key, state, NOW)
