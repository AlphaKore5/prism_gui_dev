"""Prism Email Outreach on its own, in the browser: enter a Prism key, get the Email Outreach screens.

    python devtools/webchat/outreach.py

The same front door as front.py, but after the key it opens only Email Outreach. Port 8771.
"""
import os
import sys

os.environ["PRISM_WEB_ONLY"] = "outreach"
os.environ.setdefault("PRISM_CHAT_PORT", "8771")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import front  # noqa: E402

if __name__ == "__main__":
    sys.exit(front.main())
