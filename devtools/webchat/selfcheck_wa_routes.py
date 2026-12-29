"""Every WhatsApp action the desktop can do is either used by the web page or listed here with the reason it is not.

    python devtools/webchat/selfcheck_wa_routes.py
"""
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import wa_web                                                                     # noqa: E402

# route -> why the web leaves it out. The owner, 29 Dec 2026: these come to the web once they are tested on the desktop.
NOT_ON_THE_WEB = dict.fromkeys("""
    calls/accept calls/ask_permission calls/get calls/hangup calls/history calls/incoming calls/permission calls/reject calls/settings_get
    calls/settings_save calls/start calls/voice/get calls/voice/recent calls/voice/save calls/voice/test cod/settings_get cod/settings_save
    crm/connect crm/disconnect crm/get crm/set_enabled inbox/assist lead_ads/list lead_ads/mark posts/cancel posts/list posts/schedule
    social/comments/delete social/comments/log social/comments/rules social/comments/save social/comments/set_enabled social/comments/test
    social/connect_choose social/connect_start social/connect_status social/disconnect social/ice_breakers/clear social/ice_breakers/get
    social/ice_breakers/save social/menu/clear social/menu/get social/menu/save social/status templates/create_from_library templates/meta_library
    templates/pack_status
""".split(), "waits for the desktop to be tested")


def used() -> set:
    """The routes named in a call — api("…"), act("…") or run("…"), a choice of two included — so a comment does not count."""
    out = set()
    for path in glob.glob(os.path.join(HERE, "wa-static", "*.js")):
        with open(path, encoding="utf-8") as f:
            for call in re.finditer(r"\b(?:api|act|run)\(([^,;{]*)|\bactb\([^,]*,([^,)]*)", f.read()):
                out.update(re.findall(r"""["'`]([a-z_]+(?:/[a-z_]+)+)["'`]""", call.group(1) or call.group(2) or ""))
    return out


if __name__ == "__main__":
    calls = used()
    missing = sorted(set(wa_web.ROUTES) - calls - set(NOT_ON_THE_WEB))
    stale = sorted(r for r in NOT_ON_THE_WEB if r in calls or r not in wa_web.ROUTES)
    unknown = sorted(r for r in calls if r not in wa_web.ROUTES and not r.startswith("local/"))
    assert not missing, "The web page never calls: " + ", ".join(missing)
    assert not stale, "Take these out of NOT_ON_THE_WEB: " + ", ".join(stale)
    assert not unknown, "The web page calls routes the desktop does not have: " + ", ".join(unknown)
    print("ok: all %d WhatsApp actions are on the web, except %d with a reason" % (len(wa_web.ROUTES), len(NOT_ON_THE_WEB)))
