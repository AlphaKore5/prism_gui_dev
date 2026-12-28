"""What this customer's Lead Generation plan includes, for the screens to ask.

The plan comes from the licence server with the balance (prospector.gateway.status). Until it has spoken, or when
the licence has no plan, nothing is locked here; the server refuses what a plan leaves out either way. Sequences,
Deals and the fit score run on this computer, so for those this is the only lock."""
from __future__ import annotations

import i18n
from prospector import gateway


def allows(part: str) -> bool:
    """`part` is "research", "sequences", "buyers" or "list_check"."""
    return gateway.plan_allows(part)


def locked_message(part: str) -> str:
    feature = {"research": i18n.t("AI research"), "sequences": i18n.t("Sequences and deals"),
               "buyers": i18n.t("Find buyers"), "list_check": i18n.t("The list check")}[part]
    return i18n.t("{feature} is not part of your {plan} plan. Ask Alphakore to change your plan.").format(
        feature=feature, plan=gateway.plan_name())
