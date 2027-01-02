"""Prism Leads on its own, in the browser: enter a Prism key, get the Leads screens.

    python devtools/webchat/leadgen.py

The same front door as front.py, but after the key it opens only Leads. Port 8773.
"""
import os
import sys

os.environ["PRISM_WEB_ONLY"] = "leads"
os.environ.setdefault("PRISM_CHAT_PORT", "8773")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import front  # noqa: E402

if __name__ == "__main__":
    sys.exit(front.main())
