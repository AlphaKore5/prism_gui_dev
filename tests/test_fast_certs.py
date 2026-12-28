"""fast_certs: certificates are read once, and what is trusted is exactly what was trusted before."""
import datetime
import http.server
import os
import runpy
import ssl
import tempfile
import threading
import unittest
from unittest import mock

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

import fast_certs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _certificate(name, key, issuer=None, issuer_key=None):
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    authority = issuer is None
    b = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject if authority else issuer.subject)
         .public_key(key.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2))
         .add_extension(x509.BasicConstraints(ca=authority, path_length=None), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key((issuer_key or key).public_key()),
                        critical=False))
    if authority:
        b = b.add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True)
    else:
        b = (b.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
             .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False))
    return b.sign(issuer_key or key, hashes.SHA256())


class _Ok(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


class _Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass                                        # a refused handshake is the point of one test


class FastCerts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        ca_key, other_key, key = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
        ca = _certificate("Test CA", ca_key)
        other = _certificate("Other CA", other_key)
        leaf = _certificate("localhost", key, ca, ca_key)
        pem = serialization.Encoding.PEM
        cls.bundle = cls._write("ca.pem", ca.public_bytes(pem))
        cls.other = cls._write("other.pem", other.public_bytes(pem))
        chain = cls._write("server.pem", leaf.public_bytes(pem) + key.private_bytes(
            pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        side = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        side.load_cert_chain(chain)
        cls.server = _Server(("127.0.0.1", 0), _Ok)
        cls.server.socket = side.wrap_socket(cls.server.socket, server_side=True)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "https://localhost:%d/" % cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    @classmethod
    def _write(cls, name, data):
        path = os.path.join(cls.dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def setUp(self):
        self.assertTrue(fast_certs.install())
        was = fast_certs._context
        self.addCleanup(setattr, fast_certs, "_context", was)
        fast_certs._context = None

    def trusting(self, path):
        """requests' own list replaced by `path`, for both its file and ours."""
        for target in ("requests.certs.where", "requests.adapters.DEFAULT_CA_BUNDLE_PATH"):
            p = mock.patch(target, (lambda: path) if target.endswith("where") else path)
            p.start()
            self.addCleanup(p.stop)

    def get(self, **kw):
        with requests.Session() as s:
            s.trust_env = False
            return s.get(self.url, timeout=10, **kw)

    def test_a_listed_authority_is_trusted_and_the_list_is_read_once(self):
        self.trusting(self.bundle)
        with mock.patch.object(fast_certs, "_der", wraps=fast_certs._der) as read:
            self.assertEqual([self.get().text, self.get().text], ["ok", "ok"])
        self.assertEqual(read.call_count, 1)

    def test_an_unlisted_authority_is_still_refused(self):
        self.trusting(self.other)
        with self.assertRaises(requests.exceptions.SSLError):
            self.get()

    def test_a_caller_naming_its_own_list_keeps_it(self):
        self.trusting(self.other)
        self.assertEqual(self.get(verify=self.bundle).text, "ok")
        self.trusting(self.bundle)
        with self.assertRaises(requests.exceptions.SSLError):
            self.get(verify=self.other)

    def test_the_builds_hook_trusts_the_same_certificates_from_the_binary_form(self):
        import certifi
        before = ssl.create_default_context, ssl._create_default_https_context
        try:
            runpy.run_path(os.path.join(ROOT, "packaging", "rthook_ssl_certs.py"))
            hooked = ssl.create_default_context()
        finally:
            ssl.create_default_context, ssl._create_default_https_context = before
        plain = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        plain.load_verify_locations(cafile=certifi.where())
        self.assertEqual(sorted(hooked.get_ca_certs(binary_form=True)), sorted(plain.get_ca_certs(binary_form=True)))


if __name__ == "__main__":
    unittest.main()
