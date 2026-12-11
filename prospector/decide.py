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

from .filters import seniority_of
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


# The words that tie a headline to a question, so a reason quotes the news that most plausibly carries the answer.
_CUES = {
    "need": ("automation", "digital", "expansion", "expand", "capacity", "upgrade", "modernis", "moderniz",
             "new plant", "new line", "efficien", "shortage", "deficit", "problem", "transformation"),
    "timing": ("new", "plant", "expansion", "expand", "launch", "funding", "raises", "contract", "order", "appoint",
               "plans", "capacity", "acquire", "acquisition", "breaks ground", "inaugurat", "commission"),
    "budget": ("invest", "crore", "₹", "rs ", "$", "million", "billion", "profit", "revenue", "funding", "capex",
               "raises", "earnings"),
    "competition": ("partner", "selects", "deploys", "implements", "uses", "platform", "vendor", "rolls out",
                    "goes live", "signs"),
}


def _headline(signals: list, key: str) -> tuple:
    """(the headline most about `key`, its source tag "S3"), or ("", "") with no news."""
    best, at, top = None, -1, -1
    for i, s in enumerate(signals or []):
        text = (str(getattr(s, "title", "") or "") + " " + str(getattr(s, "snippet", "") or "")).lower()
        hits = sum(1 for cue in _CUES.get(key, ()) if cue in text)
        if hits > top:
            best, at, top = s, i, hits
    if best is None:
        return "", ""
    title = _clip(getattr(best, "title", "") or getattr(best, "snippet", ""), 140)
    return title, f"S{at + 1}"


def _fit_reason(company: str, score: float, verdict: str) -> str:
    if verdict == PASS:
        return f"{company} looks like a clear buyer for what you sell (fit {score:.1f} of 3)."
    if verdict == WARN:
        return f"{company} could buy what you sell, but it is not a clear match (fit {score:.1f} of 3)."
    return f"{company} does not look like a buyer for what you sell (fit {score:.1f} of 3)."


# What each line says when the news found answers it, does not, or there was none. {h} is the headline quoted.
_SAYS = {
    ("need", PASS): "The news shows a need your offer meets: “{h}”.",
    ("need", FAIL): "Nothing in the recent news shows a need for what you sell.",
    ("timing", PASS): "Something is happening now: “{h}”.",
    ("timing", FAIL): "No recent event that makes now a good time to approach them.",
    ("budget", PASS): "They are investing or growing: “{h}”.",
    ("budget", FAIL): "No sign in the recent news that they are spending now.",
    ("competition", PASS): "No sign they already use a competing product.",
    ("competition", FAIL): "They seem to use something similar already: “{h}”.",
}


# 5-Dec-2026: all three leads qualified that day had Authority "unknown" -- Exa wasn't sure -- though one was a
# Managing Director. When the answer is unsure, the title's own level decides it.
_DECIDES = frozenset({"owner", "founder", "c_suite", "partner", "vp", "head", "director"})
_JUNIOR = frozenset({"entry", "intern"})


def _authority_from_title(title: str) -> Dimension:
    levels = seniority_of(title)
    if levels & _DECIDES:
        return Dimension("Authority", PASS, f"As {title}, a senior role, they likely decide on or strongly "
                                            "influence a purchase like this.", "")
    if "manager" in levels:
        return Dimension("Authority", WARN, f"As {title}, they likely influence a purchase like this but may "
                                            "not sign it off.", "")
    if levels & _JUNIOR:
        return Dimension("Authority", FAIL, f"As {title}, they are unlikely to decide on a purchase like "
                                            "this.", "")
    return Dimension("Authority", UNKNOWN, f"Can't tell from the title “{title}” whether they decide on a "
                                           "purchase like this.", "")


def to_dossier(lead, signals: list, answers: dict) -> Dossier:
    """The case file from Exa's answers. `answers` is the search's `decisions.answers`.

    Every line carries its reason in plain words (the owner, 5-Dec-2026: "every thing in those qualifications
    should contain reasons" -- they read "Exa: 100% yes, from the news found", and blank for anything unknown): the
    headline behind a news answer, quoted, with its source; the title behind authority; and for an unknown line,
    why it is unknown. No provider's name is shown to the customer."""
    answers = answers if isinstance(answers, dict) else {}
    n = len(signals or [])
    src = _sources(n)
    company = _clip(getattr(lead, "company", ""), 80) or "The company"
    title = _clip(getattr(lead, "title", ""), 80)
    dims = {}

    fit = answers.get("fit") or {}
    if fit.get("type") == "score" and isinstance(fit.get("score"), (int, float)) \
            and float(fit.get("confidence") or 0) >= 0.5:
        s = float(fit["score"])
        v = PASS if s >= 2.25 else WARN if s >= 1.25 else FAIL
        dims["Fit"] = Dimension("Fit", v, _fit_reason(company, s, v), src)
    else:
        dims["Fit"] = Dimension("Fit", UNKNOWN, (
            f"Not enough known about {company} to judge how well it matches what you sell." if n else
            f"No recent news found about {company}, so its match to what you sell can't be judged."), "")

    for name, key, flip in (("Need", "need", False), ("Timing", "timing", False), ("Budget", "budget", False),
                            ("Competition", "competition", True)):
        p = _yes(answers, key)
        v = _verdict_from(p, flip)
        if name in _MUST_CITE and not n:
            v = UNKNOWN                     # no news found: nothing to rest it on
        if v == UNKNOWN:
            dims[name] = Dimension(name, UNKNOWN, (
                f"No recent news found about {company}." if not n else
                "The news found doesn't say either way."), "")
            continue
        headline, tag = _headline(signals, key)
        quoted = "{h}" in _SAYS[(key, v)]
        dims[name] = Dimension(name, v, _SAYS[(key, v)].format(h=headline) if quoted and headline else
                               _SAYS[(key, v)].split(":")[0].rstrip(".") + "." if quoted else _SAYS[(key, v)],
                               tag if quoted and tag else src)

    p = _yes(answers, "authority")
    v = _verdict_from(p) if title else UNKNOWN
    if not title:
        dims["Authority"] = Dimension("Authority", UNKNOWN, "No job title to judge from.", "")
    elif v == PASS:
        dims["Authority"] = Dimension("Authority", PASS, f"As {title}, they decide on or strongly influence a "
                                                         "purchase like this.", "")
    elif v == FAIL:
        dims["Authority"] = Dimension("Authority", FAIL, f"As {title}, they are unlikely to decide on a purchase "
                                                         "like this.", "")
    else:
        dims["Authority"] = _authority_from_title(title)

    neg = _negative(signals or [])
    if neg:
        dims["Timing"] = Dimension("Timing", FAIL, f"Bad news recently: “{_clip(neg, 140)}”.",
                                   dims["Timing"].source or src)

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
    # One plain line: how big, how well they fit, and the news that matters most.
    bits = []
    if segment:
        bits.append({"small business": "Small business", "mid-market": "Mid-sized company",
                     "enterprise": "Large company"}[segment])
    fit_words = {PASS: "a clear fit for what you sell", WARN: "a possible fit for what you sell",
                 FAIL: "not a clear fit for what you sell"}
    if by["Fit"].verdict in fit_words:
        bits.append(fit_words[by["Fit"].verdict])
    if by["Need"].verdict == PASS:
        bits.append("has a need your offer meets")
    if by["Timing"].verdict == PASS:
        bits.append("something is happening there now")
    elif by["Timing"].verdict == FAIL:
        bits.append("not a good moment")
    summary = " · ".join(bits) if bits else (f"No recent news found about {company}." if not n else
                                             "The news found doesn't say enough to judge them.")
    return Dossier(lead=lead, verdict=verdict, score=_derive_score(ordered), dimensions=ordered,
                   opener="", summary=summary[:1].upper() + summary[1:],
                   signals=list(signals or []), status=OK,
                   confidence=round(min(1.0, grounded / len(_MUST_CITE)), 2))
