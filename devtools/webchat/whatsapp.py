"""Prism WhatsApp on its own, in the browser: enter a Prism key, get the WhatsApp dashboard.

    python devtools/webchat/whatsapp.py

The same front door as front.py, but after the key it opens only the WhatsApp
dashboard (no Prism Today chat around it). Port 8770, so it can run beside front.py.
"""
import os
import sys

os.environ["PRISM_WEB_ONLY"] = "whatsapp"
os.environ.setdefault("PRISM_CHAT_PORT", "8770")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import front  # noqa: E402

if __name__ == "__main__":
    sys.exit(front.main())
