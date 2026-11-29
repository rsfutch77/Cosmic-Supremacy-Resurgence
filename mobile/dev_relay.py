"""Runs the relay on this PC against the Firebase emulators, with two
galaxies for the companion app to read.

    python functions/emulators.py --only firestore,storage,auth
    (in another window, with the three variables emulators.py prints)
    server\\.venv\\Scripts\\python.exe mobile\\dev_relay.py
    server\\.venv\\Scripts\\python.exe mobile\\dev_relay.py --next
    server\\.venv\\Scripts\\python.exe mobile\\dev_relay.py --fixture unruled\\tw1.b64

    adb reverse tcp:8095 tcp:8095
    adb reverse tcp:9099 tcp:9099
    adb reverse tcp:9199 tcp:9199

The app built with `bundle_app.py --dev` signs in to the Auth emulator and
reads this relay. Both galaxies hold the turn-181 fixture, GoodGuy and BadGuy,
with each civ's own view; the test account sits in one as GoodGuy and in the
other as BadGuy. `--next` publishes each galaxy's next turn, with the same
views, to show the app a new turn. `--fixture` serves another fixture under
`server\\tests\\fixtures` in place of `d9`, with the same flag on `--next`;
`unruled\\tw1` fills every Recon list. Nothing here reaches a real project.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for d in (os.path.join(ROOT, 'server'), os.path.join(ROOT, 'server', 'dev_tools'),
          os.path.join(ROOT, 'functions')):
    if d not in sys.path:
        sys.path.insert(0, d)

PROJECT = 'demo-cs-resurgence'
os.environ.setdefault('FIREBASE_AUTH_EMULATOR_HOST', '127.0.0.1:9099')
os.environ.setdefault('FIRESTORE_EMULATOR_HOST', '127.0.0.1:8080')
os.environ.setdefault('STORAGE_EMULATOR_HOST', 'http://127.0.0.1:9199')
os.environ['CS_RELAY_PROJECT'] = PROJECT
os.environ['CS_RELAY_BUCKET'] = f'{PROJECT}.firebasestorage.app'
AUTH_HOST = os.environ['FIREBASE_AUTH_EMULATOR_HOST']

import save_parser as sp                                        # noqa: E402
import fog                                                      # noqa: E402
from firebase_store import FirebaseTurnStore                     # noqa: E402
import relay                                                    # noqa: E402

PORT = 8095
FIXTURE = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'diplomacy', 'd9.b64')
CIVS = ['GoodGuy', 'BadGuy']
# The emulator's test account, and the civ it plays in each galaxy.
EMAIL = 'companion@example.test'
PASSWORD = 'Companion1'
GALAXIES = {'companion_dev': 'GoodGuy', 'companion_dev_2': 'BadGuy'}


def toolkit(call, payload):
    url = (f'http://{AUTH_HOST}/identitytoolkit.googleapis.com/v1/'
           f'accounts:{call}?key=fake-api-key')
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def account_uid():
    """The test account's uid, made on first run."""
    who = {'email': EMAIL, 'password': PASSWORD, 'returnSecureToken': True}
    try:
        return toolkit('signUp', who)['localId']
    except urllib.error.HTTPError:
        return toolkit('signInWithPassword', who)['localId']


_VIEWS = {}


def views(blob):
    """Each civ's view of the fixture, projected once (about 10 s each)."""
    if not _VIEWS:
        for civ in CIVS:
            print(f'projecting {civ}\'s view')
            _VIEWS[civ] = fog.project(blob, civ, log=lambda *_: None)
    return _VIEWS


def store_of(galaxy):
    return FirebaseTurnStore(PROJECT, galaxy, bucket=os.environ['CS_RELAY_BUCKET'])


def seed(uid):
    blob = sp.load_any(FIXTURE)
    for galaxy, civ in GALAXIES.items():
        store = store_of(galaxy)
        state = store.doc.get()
        if state.exists and (state.to_dict() or {}).get('turn'):
            print(f'{galaxy}: turn {state.to_dict()["turn"]}, kept')
        else:
            first = store.start(blob, CIVS, turn_seconds=6 * 3600)
            store.publish(first + 1, blob, views=views(blob))
            print(f'{galaxy}: started at turn {first + 1}')
        store.doc.set({'name': galaxy.replace('_', ' ').title(),
                       'seats': {uid: civ}}, merge=True)


def publish_next():
    blob = sp.load_any(FIXTURE)
    for galaxy in GALAXIES:
        store = store_of(galaxy)
        turn = store.state()['turn'] + 1
        store.publish(turn, blob, views=views(blob))
        print(f'{galaxy}: published turn {turn}')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f'  {self.command} {self.path.split("?")[0]} -> {args[1] if len(args) > 1 else ""}')

    def _run(self):
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else b''
        status, headers, out = relay.handle(self.command, self.path,
                                            dict(self.headers), body)
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_HEAD = do_POST = _run


def main(argv):
    global FIXTURE
    if '--fixture' in argv[1:]:
        FIXTURE = os.path.join(ROOT, 'server', 'tests', 'fixtures',
                               argv[argv.index('--fixture') + 1])
    if '--next' in argv[1:]:
        publish_next()
        return 0
    seed(account_uid())
    httpd = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print(f'relay on http://127.0.0.1:{PORT}; sign in as the account in this file')
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
