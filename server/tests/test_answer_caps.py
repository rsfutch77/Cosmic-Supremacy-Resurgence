"""
test_answer_caps.py: the launcher stops reading an answer that runs too long
============================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_answer_caps.py

A relay or Storage host that answers with endless data must not fill the
player's memory (Release Checklist TUF-2). A local server answers the HTTP
store with an answer past `MAX_ANSWER_BYTES`, a turn that inflates past
`MAX_DECODED_BYTES`, and a refusal with an endless body. The login and relay
helpers in `fb_auth` and the launcher are checked on a stand-in response.
"""
import base64
import io
import json
import os
import struct
import sys
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'), os.path.join(ROOT, 'release')):
    if d not in sys.path:
        sys.path.insert(0, d)

import fb_auth                                                  # noqa: E402
import turn_store as ts                                         # noqa: E402

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def bomb() -> bytes:
    """A turn in the stored form: a size dword, then zlib of zeros past the
    cap. The dword is under the cap, so only the inflate can catch it."""
    raw = zlib.compress(b'\0' * (ts.MAX_DECODED_BYTES + 1024), 9)
    return base64.b64encode(struct.pack('<I', 1000) + raw)


class Endless(BaseHTTPRequestHandler):
    """Answers past the cap, written in pieces until the reader goes."""
    sent = {}

    def log_message(self, *_a):
        pass

    def _endless(self, code):
        self.send_response(code)
        self.send_header('Content-Type', 'application/octet-stream')
        self.end_headers()
        piece = b'A' * 65536
        n = 0
        try:
            while n < ts.MAX_ANSWER_BYTES * 4:
                self.wfile.write(piece)
                n += len(piece)
        except OSError:
            pass
        Endless.sent[self.path] = n

    def do_GET(self):
        if self.path.startswith('/state'):
            self._endless(200)
        elif self.path.startswith('/turn/'):
            body = bomb()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._endless(500)


def raises(fn, kind):
    try:
        fn()
        return 'nothing raised'
    except kind:
        return True
    except Exception as exc:                                # noqa: BLE001
        return f'{type(exc).__name__}: {exc}'


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Endless)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    store = ts.HttpTurnStore(f'http://127.0.0.1:{server.server_port}')
    try:
        print('\nthe HTTP store')
        check('an answer past the cap is refused',
              raises(lambda: store._get('/state'), ts.AnswerTooLarge))
        check('and reading stopped near the cap',
              Endless.sent.get('/state', 0) < ts.MAX_ANSWER_BYTES * 4, True)
        check('a turn that inflates past the cap is refused',
              raises(lambda: store.turn_blob(3), ts.AnswerTooLarge))
        try:
            store._get('/refused')
            said = 'nothing raised'
        except Exception as exc:                            # noqa: BLE001
            said = ts._error_of(exc)
        check('an endless refusal is read only to its cap', said, '')
    finally:
        server.shutdown()

    print('\nthe stand-in helpers')
    big = io.BytesIO(b'{' + b' ' * (ts.MAX_ANSWER_BYTES + 10))
    check('read_capped refuses past its limit',
          raises(lambda: ts.read_capped(big), ts.AnswerTooLarge))
    check('and reads one byte past it, not the rest', big.tell(),
          ts.MAX_ANSWER_BYTES + 1)
    small = io.BytesIO(b'{"a": 1}')
    check('a short answer reads whole', ts.read_capped(small), b'{"a": 1}')
    login = io.BytesIO(b' ' * (fb_auth.MAX_ANSWER_BYTES + 10))
    check('a login answer past its cap is a failed call',
          raises(lambda: fb_auth.read_capped(login), ValueError))
    check('a login answer under it reads',
          json.loads(fb_auth.read_capped(io.BytesIO(b'{"ok": 1}'))), {'ok': 1})
    import launcher
    relay = io.BytesIO(b' ' * (launcher.RELAY_ANSWER_LIMIT + 10))
    check("a relay reply past the launcher's cap is refused",
          raises(lambda: launcher.read_relay_answer(relay), ValueError))
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
