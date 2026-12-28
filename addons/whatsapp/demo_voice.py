"""Sample answers for the AI voice agent (voice_agent.py / ops_voice.py in prism-wa), so its settings screen can be built, shown and tested offline.

Reached only through demo_platform.handle (PRISM_WHATSAPP_DEMO=1, never in a frozen build). STDLIB ONLY."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from addons.whatsapp.license_client import PlatformError

NOW = lambda: datetime.now(timezone.utc)                                              # noqa: E731
ISO = lambda d=None: (d or NOW()).strftime("%Y-%m-%dT%H:%M:%SZ")                      # noqa: E731
_AREA = "voice"
LANGUAGES = ("en-IN", "hi-IN", "gu-IN", "mr-IN", "bn-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "pa-IN", "od-IN")
VOICES = ("priya", "neha", "pooja", "ritu", "kavya", "simran", "shreya", "roopa", "shubh", "aditya", "rahul", "rohan", "amit", "dev", "ratan", "varun")


def _state(p: dict) -> dict:
    if _AREA not in p:
        ago = lambda **k: ISO(NOW() - timedelta(**k))                                  # noqa: E731
        p[_AREA] = {"bought": True, "worker": "running", "ready": True,
                    "settings": {"enabled": False, "agent_id": None, "mode": "first", "answer_after_s": 15, "language": "en-IN", "voice": "priya", "greeting": "", "handoff_text": "",
                                 "max_call_s": 300, "monthly_minutes_cap": None},
                    "agents": [{"id": "a1", "name": "Aria", "status": "published", "is_default": True}],
                    "calls": [{"id": "v1", "conversation_id": "c1", "started_at": ago(hours=5), "seconds": 142, "status": "completed", "contact_name": "Asha Patel",
                               "contact_phone": "919812300001", "summary": "The customer asked about the gift box price and delivery to Surat. It was answered; nothing is open.",
                               "transcript": "AI agent: Hello, thank you for calling Asha Sweets. How can I help you?\nCustomer: What is the price of the gift box?\nAI agent: The gift box is five hundred rupees.\n"
                                             "Customer: Do you deliver to Surat?\nAI agent: Yes, we deliver to Surat in two days."},
                              {"id": "v2", "conversation_id": "c2", "started_at": ago(days=1, hours=2), "seconds": 58, "status": "completed", "contact_name": "Ravi Shah",
                               "contact_phone": "919812300002", "summary": "The customer wanted to speak to someone about a refund. The chat was handed to the team.",
                               "transcript": "AI agent: Hello, thank you for calling Asha Sweets. How can I help you?\nCustomer: I want a refund.\nAI agent: I am sorry about that. A colleague will call you back."}]}
    return p[_AREA]


def handle(route: str, d: dict, p: dict, s: dict):
    if not route.startswith("calls/voice/"):
        return None
    st = _state(p)
    action = route.rsplit("/", 1)[1]
    seconds = sum(int(c["seconds"] or 0) for c in st["calls"])
    if action == "get":
        cap = st["settings"].get("monthly_minutes_cap")
        ceiling = min(300, cap) if cap is not None else 300
        used = round(seconds / 60.0 + 40.3, 1)
        return {"settings": dict(st["settings"]), "bought": st["bought"], "worker": st["worker"], "ready": st["ready"], "agents": [dict(a) for a in st["agents"]],
                "usage": {"seconds": int(used * 60), "minutes": used, "calls": len(st["calls"]) + 9, "allowance": 300, "cap": cap, "ceiling": ceiling, "left": round(ceiling - used, 1),
                          "month": NOW().strftime("%Y-%m")}}
    if action == "save":
        if not st["bought"]:
            raise PlatformError("The AI voice agent comes with the AI voice agent add-on.", "plan_feature", {"needs": "addon:voice_agent"})
        patch = d.get("settings") or {}
        new = {**st["settings"], **patch}
        if new["mode"] not in ("first", "backup"):
            raise PlatformError("mode is first or backup", "bad_mode", {})
        if new["language"] not in LANGUAGES:
            raise PlatformError("That language is not one the voice agent speaks.", "bad_language", {})
        if new["voice"] not in VOICES:
            raise PlatformError("That voice is not one the voice agent has.", "bad_voice", {})
        if new["enabled"] and not st["ready"]:
            raise PlatformError("Publish an AI agent first: the voice agent speaks from its knowledge and rules.", "no_agent", {})
        st["settings"] = new
        return {"settings": dict(new)}
    if action == "recent":
        return {"calls": [dict(c) for c in st["calls"]][: int(d.get("limit") or 20)]}
    if action == "test":
        text = str(d.get("text") or "").lower()
        if any(w in text for w in ("person", "human", "refund", "complaint")):
            return {"reply": "I am sorry about that. A colleague will call you back.", "handoff": True, "reason": "asked for a person"}
        if any(w in text for w in ("price", "cost", "rate")):
            return {"reply": "The gift box is five hundred rupees.", "handoff": False, "reason": ""}
        return {"reply": "Could you tell me a little more about what you need?", "handoff": False, "reason": ""}
    return None
