"""
Prism Prospector — qualifying with Exa Decisions
────────────────────────────────────────────────
4-Dec-2026: the why-now news search a lead gets anyway now carries closed questions (Exa Decisions), and
Exa answers them from that search's results with probabilities, at no charge beyond the search. So a lead
is qualified without a model call: Groq is left to write the e-mail, and only when one is drafted.

The case file is the same one qualify.py builds — six dimensions marked pass / warn / fail / unknown, the
same rubric (hot needs Need AND Timing; warm needs fit and one real pass), the same score — so nothing that
reads a Dossier changes. What differs is where each verdict comes from:

  · Fit — a 0-3 score: how well the company matches a buyer for the seller's offer;
  · Need, Timing, Budget, Competition — yes/no questions about what the news found shows;
  · Authority — whether someone with the lead's title decides or influences such a purchase;
  · and, beside them, the company's segment (SMB / mid-market / enterprise), for the summary.

A yes/no counts only when Exa is sure (SURE either way); in between it is "unknown", never dressed up as a
pass. Need, Timing and Competition must rest on news that was actually found (the grounding rule of
qualify.py): with no results they stay unknown. A negative signal still fails Timing.
"""
from __future__ import annotations

from .models import COLD, HOT, WARM, Dimension, Dossier, FAIL, OK, PASS, UNKNOWN, WARN
from .qualify import DIMENSIONS, _MUST_CITE, _derive_score, _negative

SURE = 0.7                       # a yes/no below this either way is "unknown"
FIT_LEVELS = ["Not a buyer for this at all", "Unlikely to buy this", "Could buy this", "A clear buyer for this"]
SEGMENTS = {"smb": "A small business (under about 100 people)",
            "mid_market": "A mid-sized company (about 100 to 1,000 people)",
            "enterprise": "A large company or group (over about 1,000 people)"}
_SEGMENT_WORDS = {"smb": "small business", "mid_market": "mid-market", "enterprise": "enterprise"}


def _clip(text: str, n: int) -> str:
    return " ".join(str(text or "").split())[:n]


def questions(lead, offer: str) -> dict:
    """The Decisions block for one lead's why-now search: who it is about, and what to decide."""
    company = _clip(getattr(lead, "company", ""), 160)
    title = _clip(getattr(lead, "title", ""), 160)
    offer = _clip(offer, 1500) or "the seller's product or service"
    qs = {
        "fit": {"type": "score", "criteria": list(FIT_LEVELS), "instructions": (
            f"How well does {company} match a buyer for what the seller sells: {offer}?")},
        "need": {"type": "noul", "instructions": (
            f"Do these results show {company} has a need that this would meet: {offer}? For example expansion, "
            "new capacity, automation or digital work, or a problem it solves.")},
        "timing": {"type": "noul", "instructions": (
            f"Do these results show a recent event at {company}, in the last six months, that makes now a good "
            "time to approach them: a new plant or line, expansion, funding, a new contract, a new leader, or a "
            "stated plan?")},
        "budget": {"type": "noul", "instructions": (
            f"Do these results show {company} is investing or has money to spend now: funding, capital "
            "spending, growth or profits?")},
        "competition": {"type": "noul", "instructions": (
            f"Do these results show {company} already uses a competing product or supplier for this: {offer}?")},
        "segment": {"type": "choice", "criteria": dict(SEGMENTS),
                    "instructions": f"How big a company is {company}?"},
    }
    if title:
        qs["authority"] = {"type": "noul", "instructions": (
            f"Would a person with the title \"{title}\" at {company} decide on, or strongly influence, buying "
            f"this: {offer}?")}
    return {"decisionPrompt": (f"Answer about {company}, the company in these results. Ignore other companies "
                               "with a similar name. Judge only from what the results say.")[:5000],
            "questions": qs}


def _yes(answers: dict, key: str):
    a = answers.get(key) or {}
    p = a.get("noul") if a.get("type") == "noul" else None
    return float(p) if isinstance(p, (int, float)) else None


def _verdict_from(p, flip: bool = False) -> str:
    if p is None:
        return UNKNOWN
    if p >= SURE:
        return FAIL if flip else PASS
    if p <= 1 - SURE:
        return PASS if flip else FAIL
    return UNKNOWN


def _sources(n: int) -> str:
    return "" if n <= 0 else ("S1" if n == 1 else f"S1–S{n}")


def to_dossier(lead, signals: list, answers: dict) -> Dossier:
    """The case file from Exa's answers. `answers` is the search's `decisions.answers`."""
    answers = answers if isinstance(answers, dict) else {}
    n = len(signals or [])
    src = _sources(n)
    dims = {}

    fit = answers.get("fit") or {}
    if fit.get("type") == "score" and isinstance(fit.get("score"), (int, float)) \
            and float(fit.get("confidence") or 0) >= 0.5:
        s = float(fit["score"])
        v = PASS if s >= 2.25 else WARN if s >= 1.25 else FAIL
        dims["Fit"] = Dimension("Fit", v, f"Exa: fit {s:.1f} of 3 for the offer.", src)
    else:
        dims["Fit"] = Dimension("Fit", UNKNOWN, "", "")

    for name, key, flip in (("Need", "need", False), ("Timing", "timing", False), ("Budget", "budget", False),
                            ("Competition", "competition", True), ("Authority", "authority", False)):
        p = _yes(answers, key)
        v = _verdict_from(p, flip)
        if name in _MUST_CITE and not n:
            v = UNKNOWN                     # no news found: nothing to rest it on
        if v == UNKNOWN:
            dims[name] = Dimension(name, UNKNOWN, "", "")
            continue
        said = "yes" if p >= 0.5 else "no"
        dims[name] = Dimension(name, v, f"Exa: {int(round(100 * (p if said == 'yes' else 1 - p)))}% {said}, "
                                        "from the news found." if name != "Authority" else
                               f"Exa: {int(round(100 * (p if said == 'yes' else 1 - p)))}% {said}, from their title.",
                               src if name != "Authority" else "")

    neg = _negative(signals or [])
    if neg:
        dims["Timing"] = Dimension("Timing", FAIL, f"Negative signal: {neg}"[:200], dims["Timing"].source or src)

    ordered = [dims[name] for name in DIMENSIONS]
    by = {d.name: d for d in ordered}
    if by["Need"].verdict == PASS and by["Timing"].verdict == PASS:
        verdict = HOT
    elif by["Fit"].verdict in (PASS, WARN) and any(d.verdict == PASS for d in ordered):
        verdict = WARM
    else:
        verdict = COLD
    grounded = sum(1 for d in ordered if d.name in _MUST_CITE and d.verdict != UNKNOWN)

    seg = answers.get("segment") or {}
    segment = ""
    if seg.get("type") == "choice" and seg.get("choice") in SEGMENTS \
            and float((seg.get("probabilities") or {}).get(seg["choice"]) or 0) >= SURE:
        segment = _SEGMENT_WORDS[seg["choice"]]
    bits = [d.evidence.split(":", 1)[1].strip().rstrip(".") if d.name == "Fit" and d.verdict != UNKNOWN else ""
            for d in ordered[:1]]
    bits = [b for b in bits if b]
    if segment:
        bits.append(segment)
    for d in ordered[1:3]:
        if d.verdict != UNKNOWN:
            bits.append(f"{d.name.lower()} {d.verdict}")
    return Dossier(lead=lead, verdict=verdict, score=_derive_score(ordered), dimensions=ordered,
                   opener="", summary=" · ".join(bits) or "Scored by Exa from the news found.",
                   signals=list(signals or []), status=OK,
                   confidence=round(min(1.0, grounded / len(_MUST_CITE)), 2))
