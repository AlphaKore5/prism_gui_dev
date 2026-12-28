"""Load the trusted certificate list once, the fast way, for every web call.

Each new HTTPS connection `requests` opens reads certifi's list again from its text file: 0.5 to 1.1 s on Windows
(measured 28-Dec-2026), which every licence, Leads and WhatsApp call paid on top of its own time. The same
certificates in binary form load in 0.03 s, and one loaded context serves every later connection.

What is trusted does not change. A caller that names its own bundle (verify="...", or REQUESTS_CA_BUNDLE, which
requests turns into that) or switches checking off is left exactly as it was. If anything here fails, calls are made
as before, only slower.
"""
from __future__ import annotations

import re
import ssl
import threading

_lock = threading.Lock()
_context: ssl.SSLContext | None = None
_installed = False


def _der(path: str) -> bytes:
    with open(path, encoding="ascii", errors="ignore") as f:
        blocks = re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", f.read(), re.S)
    return b"".join(ssl.PEM_cert_to_DER_cert(b) for b in blocks)


def context() -> ssl.SSLContext:
    """The one context, built on first use: urllib3's own defaults with requests' certificate list."""
    global _context
    with _lock:
        if _context is None:
            from requests.certs import where
            from urllib3.util.ssl_ import create_urllib3_context
            ready = create_urllib3_context()
            ready.load_verify_locations(cadata=_der(where()))
            _context = ready
        return _context


def install() -> bool:
    """Make every requests call use context(). Idempotent; False (and nothing changed) if it cannot."""
    global _installed
    if _installed:
        return True
    try:
        from requests.adapters import HTTPAdapter
        build, verify_cert = HTTPAdapter.build_connection_pool_key_attributes, HTTPAdapter.cert_verify
        context()                                       # fails here, not inside somebody's call

        def build_connection_pool_key_attributes(self, request, verify, cert=None):
            host, pool = build(self, request, verify, cert)
            if verify is True and host.get("scheme") == "https":
                pool["ssl_context"] = context()
            return host, pool

        def cert_verify(self, conn, url, verify, cert):
            verify_cert(self, conn, url, verify, cert)
            if verify is True:
                conn.ca_certs = conn.ca_cert_dir = None  # already in the context: do not read the file again

        HTTPAdapter.build_connection_pool_key_attributes = build_connection_pool_key_attributes
        HTTPAdapter.cert_verify = cert_verify
        _installed = True
    except Exception:                                   # noqa: BLE001 - slower calls beat no calls
        return False
    return True
