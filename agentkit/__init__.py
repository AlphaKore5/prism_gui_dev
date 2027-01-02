"""The shared core of Prism Today: the agent that does the add-ons' work.

    contracts   what an add-on hands over: jobs, actions, questions
    rules       may this happen on its own, must it ask, or may it not happen
    ledger      the record of every action, and the promise nothing runs twice
    execute     take an allowed action, run it, write down how it went
    details     the business details, each missing, to be checked, or filled
    facts       what was learned from the owner's past, and what they corrected

No Qt, no engine, no add-on imports. Add-ons import this package, so that they
never need to import each other (tests/test_agentkit_boundaries.py).

Plan: docs/PRISM_TODAY_BUILD_PLAN.md, sections 3 and 4.
"""
