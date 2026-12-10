"""
Every HTTPS call the launcher makes refuses a server whose certificate is not
trusted, as an intercepting proxy's would be.

A local HTTPS server presents a self-signed certificate for 127.0.0.1. The
relay, sign-in, news, log and update calls each fail certificate checks
against it, and the same server answers when its certificate is trusted, so
the refusal is the certificate's.
"""
import datetime
import http.server
import ipaddress
import os
import ssl
import sys
import tempfile
import threading
import urllib.error
import urllib.request

import pathlib
REPO = str(pathlib.Path(__file__).resolve().parents[2])
for d in ("release", "server"):
    sys.path.insert(0, os.path.join(REPO, d))

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

import fb_auth
import launcher as L
import turn_store
import updater

fails = []


def check(label, got, want):
    ok = got == want
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        print(f"         got:  {got!r}")
        print(f"         want: {want!r}")
        fails.append(label)


def self_signed(folder):
    """(cert path, key path) for 127.0.0.1, signed by its own key."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                critical=False)
            .sign(key, hashes.SHA256()))
    cert_path = os.path.join(folder, "cert.pem")
    key_path = os.path.join(folder, "key.pem")
    with open(cert_path, "wb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as fh:
        fh.write(key.private_bytes(serialization.Encoding.PEM,
                                   serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    return cert_path, key_path


class Answer(http.server.BaseHTTPRequestHandler):
    def _ok(self):
        body = b"{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _ok

    def log_message(self, *_a):
        pass


def refused_for_certificate(call):
    """Whether `call` fails on certificate verification."""
    try:
        call()
    except ssl.SSLCertVerificationError:
        return True
    except urllib.error.URLError as exc:
        return isinstance(exc.reason, ssl.SSLCertVerificationError)
    except OSError as exc:
        return isinstance(exc, ssl.SSLCertVerificationError) or \
            isinstance(exc.__cause__ or exc.__context__,
                       ssl.SSLCertVerificationError)
    return False


def main():
    folder = tempfile.mkdtemp(prefix="tlstest_")
    cert, key = self_signed(folder)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"https://127.0.0.1:{srv.server_address[1]}"
    try:
        print("the server answers when its certificate is trusted")
        trusted = ssl.create_default_context(cafile=cert)
        with urllib.request.urlopen(f"{base}/news.json", context=trusted,
                                    timeout=5) as resp:
            check("a trusting client is answered 200", resp.status, 200)

        print("every launcher call refuses it otherwise")
        calls = {
            "the relay store": lambda: turn_store.HttpTurnStore(
                f"{base}/galaxy", timeout=5).state(),
            "sign-in (Identity Toolkit)": lambda: fb_auth.post_json(
                f"{base}/v1/accounts:signUp", {}, timeout=5),
            "the news file": lambda: L.fetch_news(f"{base}/news.json",
                                                  timeout=5),
            "a log upload": lambda: L.send_log(base, None, b"{}", timeout=5),
            "the update check": lambda: updater._open(f"{base}/releases", 5),
        }
        for label, call in calls.items():
            check(f"{label} fails certificate checks",
                  refused_for_certificate(call), True)
    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
