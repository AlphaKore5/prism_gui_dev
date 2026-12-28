"""Sample answers for WhatsApp calling (calls.py / ops_calls.py in prism-wa), so the screens can be built, shown and tested offline.

Reached only through demo_platform.handle (PRISM_WHATSAPP_DEMO=1, never in a frozen build). Nothing rings by itself in the demo: a test (or a person trying it) sets
`p["calls"]["ring"] = True` to make one customer ring once. STDLIB ONLY.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from addons.whatsapp.license_client import PlatformError

NOW = lambda: datetime.now(timezone.utc)                                              # noqa: E731
ISO = lambda d=None: (d or NOW()).strftime("%Y-%m-%dT%H:%M:%SZ")                      # noqa: E731
OFFER = 'v=0\r\no=- 8164920698985276613 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\na=group:BUNDLE 0\r\na=extmap-allow-mixed\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111 63 9 0 8 13 110 126\r\nc=IN IP4 0.0.0.0\r\na=rtcp:9 IN IP4 0.0.0.0\r\na=candidate:2232944865 1 udp 2113937151 013e9d0f-1de1-469d-a062-4cf0334dbc0a.local 65249 typ host generation 0 network-cost 999\r\na=ice-ufrag:rQsS\r\na=ice-pwd:8HE6jHNjOyf72CEQgdYV7j4v\r\na=ice-options:trickle\r\na=fingerprint:sha-256 AE:7B:27:26:E8:11:F9:A6:28:A7:45:7D:92:0E:6A:05:71:DD:06:2D:F6:A0:04:B5:0F:8A:46:EF:69:D2:7E:C5\r\na=setup:actpass\r\na=mid:0\r\na=sendrecv\r\na=rtcp-mux\r\na=rtpmap:111 opus/48000/2\r\na=fmtp:111 minptime=10;useinbandfec=1\r\na=rtpmap:63 red/48000/2\r\na=fmtp:63 111/111\r\na=rtpmap:9 G722/8000\r\na=rtpmap:0 PCMU/8000\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:13 CN/8000\r\na=rtpmap:110 telephone-event/48000\r\na=rtpmap:126 telephone-event/8000\r\na=ssrc:134017410 cname:LyMpNZheMImmsnHL\r\n'        # a real WebRTC offer from a browser, so answering in the demo really connects the page
ANSWER = "v=0\r\no=- 3 4 IN IP4 127.0.0.1\r\ns=demo business\r\n"
_AREA = "calls"
AUTO_RING_AFTER = 25                       # seconds after the demo first asks; a test never waits this long


def _state(p: dict) -> dict:
    if _AREA not in p:
        ago = lambda **k: ISO(NOW() - timedelta(**k))                                  # noqa: E731
        p[_AREA] = {"born": time.time(), "rang": False, "ring": False, "seq": 0, "settings": {"status": "DISABLED", "call_icon_visibility": "DEFAULT", "callback_permission_status": "DISABLED"},
                    "permission": {"c1": "granted"}, "polls": {},
                    "calls": [{"id": "k1", "conversation_id": "c1", "wa_call_id": "wacid.demo1", "direction": "inbound", "status": "completed", "agent_id": "a1", "started_at": ago(hours=3),
                               "answered_at": ago(hours=3), "ended_at": ago(hours=3, minutes=-4), "duration_s": 236, "error": None,
                               "summary": "- Asked if the enclosure drawing is ready\n- We promised it by Friday", "contact_name": "Asha Patel", "contact_phone": "919812300001", "agent_name": "You"},
                              {"id": "k2", "conversation_id": "c2", "wa_call_id": "wacid.demo2", "direction": "inbound", "status": "missed", "agent_id": None, "started_at": ago(days=1),
                               "answered_at": None, "ended_at": ago(days=1), "duration_s": None, "error": None, "summary": None, "contact_name": "Ravi Shah",
                               "contact_phone": "919812300002", "agent_name": None}]}
    return p[_AREA]


def handle(route: str, d: dict, p: dict, s: dict):
    if not route.startswith("calls/"):
        return None
    st = _state(p)
    action = route.split("/", 1)[1]
    if action == "incoming":
        if not st["rang"] and time.time() - st["born"] > AUTO_RING_AFTER:      # a person trying the demo gets one ring, a while after opening it
            st["rang"] = st["ring"] = True
        if st["ring"]:
            st["ring"] = False
            st["seq"] += 1
            return {"calls": [{"id": "ring%d" % st["seq"], "conversation_id": "c1", "wa_call_id": "wacid.demoring", "started_at": ISO(), "offer_sdp": OFFER,
                               "contact_name": "Asha Patel", "contact_phone": "919812300001", "handle": "", "seconds_left": 60}]}
        return {"calls": []}
    if action == "permission":
        state = st["permission"].get(d.get("conversation_id"), "none")
        return {"state": state, "allowed": state == "granted", "expires_at": None, "permanent": state == "granted"}
    if action == "ask_permission":
        st["permission"][d.get("conversation_id")] = "requested"
        return {"state": "requested"}
    if action == "start":
        if not str(d.get("sdp") or "").startswith("v=0"):
            raise PlatformError("The call could not be set up on this computer (no session description).", "bad_sdp", {})
        st["seq"] += 1
        st["polls"]["out%d" % st["seq"]] = 0
        return {"id": "out%d" % st["seq"]}
    if action == "get":
        cid = d.get("call_id")
        if cid in st["polls"]:
            st["polls"][cid] += 1
            if st["polls"][cid] >= 2:
                return {"call": {"id": cid, "status": "answered", "answer_sdp": ANSWER, "duration_s": None, "error": None}}
            return {"call": {"id": cid, "status": "ringing", "answer_sdp": None, "duration_s": None, "error": None}}
        return {"call": {"id": cid, "status": "answered", "answer_sdp": None, "duration_s": None, "error": None}}
    if action in ("accept", "reject", "hangup"):
        if action == "accept" and not str(d.get("sdp") or "").startswith("v=0"):
            raise PlatformError("The call could not be set up on this computer (no session description).", "bad_sdp", {})
        return {"status": {"accept": "answered", "reject": "rejected", "hangup": "ending"}[action]}
    if action == "history":
        rows = [c for c in st["calls"] if not d.get("conversation_id") or c["conversation_id"] == d["conversation_id"]]
        return {"calls": [dict(c) for c in rows][: int(d.get("limit") or 50)]}
    if action == "settings_get":
        return {"calling": dict(st["settings"]), "tier": "TIER_10K", "coexistence": False, "problems": [], "outbound_blocked": False}
    if action == "settings_save":
        patch = d.get("settings") or {}
        if patch.get("status") not in (None, "ENABLED", "DISABLED"):
            raise PlatformError("Calling is ENABLED or DISABLED.", "bad_status", {})
        st["settings"].update({k: v for k, v in patch.items() if k in ("status", "call_icon_visibility", "callback_permission_status", "call_hours")})
        return {"saved": dict(patch)}
    return None
