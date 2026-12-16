"""
test_relay_function.py: what the relay lets a player do, and what it does not
==============================================================================
    python functions/emulators.py --only firestore,storage,auth

    set FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
    set STORAGE_EMULATOR_HOST=http://127.0.0.1:9199
    set FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099
    server\\.venv\\Scripts\\python.exe server\\tests\\test_relay_function.py

`emulators.py` resolves each port before anything binds and prints the three
variables. Add `--print-env` to have it resolve and print without starting.

The emulators must run as project `demo-cs-resurgence`, which `emulators.py`
names. Without a `--project` the Auth emulator mints tokens for the live
project, and every token is refused at "a real emulator token is accepted".

Every refusal checks the status code and that the store underneath is
unchanged. The referee's store (`FirebaseTurnStore` with administrator
credentials) is the oracle: every write a player makes through the relay is
read back through it.

The emulator neither signs URLs nor checks token signatures. Signed URLs point
at the emulator's open endpoint, and the crafted tokens exercise the claim
checks only. The signature check is `firebase_admin`'s and runs only against a
real project.
"""
import base64
import json
import os
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools'),
          os.path.join(ROOT, 'functions')):
    if d not in sys.path:
        sys.path.insert(0, d)

PROJECT = os.environ.get('CS_RELAY_PROJECT') or 'demo-cs-resurgence'
BUCKET = os.environ.get('CS_RELAY_BUCKET') or f'{PROJECT}.firebasestorage.app'
AUTH_HOST = os.environ.get('FIREBASE_AUTH_EMULATOR_HOST') or '127.0.0.1:9099'

# Set before `relay` is imported, which reads them at import. The 2 KB cap
# keeps an oversized submission small.
os.environ['CS_RELAY_PROJECT'] = PROJECT
os.environ['CS_RELAY_BUCKET'] = BUCKET
os.environ['CS_RELAY_MAX_BYTES'] = '2048'
os.environ.setdefault('FIREBASE_AUTH_EMULATOR_HOST', AUTH_HOST)
# Held copies are off, so every answer reflects the referee's last write.
# test_relay_costs.py covers the held copies.
os.environ['CS_RELAY_STATE_CEILING'] = '0'
os.environ['CS_RELAY_LISTING_SECONDS'] = '0'

import galaxy_directory                                         # noqa: E402
import save_parser as sp                                        # noqa: E402
import turn_store                                               # noqa: E402
import firebase_store                                           # noqa: E402
from firebase_store import FirebaseTurnStore                     # noqa: E402
from turn_store import HttpTurnStore                             # noqa: E402

import relay                                                    # noqa: E402

# The storage emulator serves a turn over http from its own port, where the
# live relay's signed URL names storage.googleapis.com.
STORAGE_HOST = urllib.parse.urlparse(
    os.environ.get('STORAGE_EMULATOR_HOST') or 'http://127.0.0.1:9199').netloc
_store_allows = turn_store._allowed_url
turn_store._allowed_url = lambda url, base: (
    urllib.parse.urlparse(url).netloc == STORAGE_HOST
    or _store_allows(url, base))

PASS, FAIL = [], []

TURN = 7


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def section(tag, payload, version=0):
    head = (len(payload) & sp.SIZE_MASK) | (version << sp.VERSION_SHIFT)
    return tag + struct.pack('<I', head) + payload


def make_blob(turn, filler=b'.', size=60):
    """A blob carrying a turn number, which is what `check_save` reads."""
    if len(filler) < size:
        filler = (filler * size)[:size]
    return section(b'SAVE',
                   section(b'GLOB', struct.pack('<I', turn) + filler[:size]) +
                   section(b'KNPL', bytes([0xAA]) * 8))


BLOB7 = make_blob(TURN)
BLOB8 = make_blob(TURN + 1)
MINE = make_blob(TURN, b'o')
THEIRS = make_blob(TURN, b'n')
MINE8 = make_blob(TURN + 1, b'q')
MINE8_B = make_blob(TURN + 1, b'r')
# Incompressible filler, so the encoded form is over the cap.
HUGE = make_blob(TURN + 1, os.urandom(8192), size=8192)


def sign_up():
    """A new anonymous user from the Auth emulator: (uid, id token).

    The same call the launcher's `fb_auth` makes, with the emulator's stand-in
    API key.
    """
    url = (f'http://{AUTH_HOST}/identitytoolkit.googleapis.com/v1/'
           f'accounts:signUp?key=fake-api-key')
    req = urllib.request.Request(
        url, data=json.dumps({'returnSecureToken': True}).encode('utf-8'),
        headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        out = json.loads(r.read())
    return out['localId'], out['idToken']


def craft_token(**claims):
    """An unsigned token with whatever claims are asked for.

    The signature is placeholder text, which the emulator verifier ignores.
    """
    base = {'aud': PROJECT,
            'iss': f'https://securetoken.google.com/{PROJECT}',
            'sub': 'crafted', 'user_id': 'crafted',
            'exp': int(time.time()) + 3600}
    base.update(claims)

    def part(obj):
        raw = json.dumps(obj).encode('utf-8')
        return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')

    return f'{part({"alg": "none"})}.{part(base)}.xxx'


class RelayHandler(BaseHTTPRequestHandler):
    """`relay.handle` behind a socket, so `HttpTurnStore` can reach it.

    Stands in for the Cloud Functions adapter in `main.py`.
    """

    def log_message(self, fmt, *args):
        pass

    def _run(self):
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else b''
        # The query goes too, as `main.py` passes it.
        url = urllib.parse.urlparse(self.path)
        path = url.path + (f'?{url.query}' if url.query else '')
        status, headers, out = relay.handle(
            self.command, path, dict(self.headers), body)
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = _run
    do_POST = _run


def status_of(exc_or_none):
    """The HTTP status a call refused with, or None when it did not refuse."""
    return getattr(exc_or_none, 'code', None)


def refusal(fn, *a, **kw):
    """Call something and hand back the HTTPError it raised, or None."""
    try:
        fn(*a, **kw)
    except urllib.error.HTTPError as exc:
        return exc
    except Exception as exc:                                    # noqa: BLE001
        return exc
    return None


def body_of(exc):
    try:
        return json.loads(exc.read()).get('error', '')
    except Exception:                                           # noqa: BLE001
        return ''


def main():
    if not os.environ.get('FIRESTORE_EMULATOR_HOST'):
        print('SKIPPED: no FIRESTORE_EMULATOR_HOST. This run says nothing '
              'about the relay.')
        return 0

    galaxy = f'relay_{int(time.time())}'
    referee = FirebaseTurnStore(PROJECT, galaxy, bucket=BUCKET)
    roster = ['DemoPlayer', 'Neighbor', 'Third']
    referee.start(BLOB7, roster, turn_seconds=1800)

    uid_a, token_a = sign_up()
    uid_b, token_b = sign_up()
    uid_c, token_c = sign_up()
    uid_d, token_d = sign_up()
    referee.doc.set({'seats': {uid_a: 'DemoPlayer', uid_b: 'Neighbor'}},
                    merge=True)

    httpd = ThreadingHTTPServer(('127.0.0.1', 0), RelayHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}/{galaxy}'
    player_a = HttpTurnStore(base, token=lambda: token_a)
    player_b = HttpTurnStore(base, token=lambda: token_b)
    player_c = HttpTurnStore(base, token=lambda: token_c)
    anonymous = HttpTurnStore(base)

    root = f'http://127.0.0.1:{httpd.server_address[1]}'

    try:
        run(referee, galaxy, base, player_a, player_b, player_c, anonymous,
            {'a': (uid_a, token_a), 'b': (uid_b, token_b),
             'c': (uid_c, token_c), 'd': (uid_d, token_d)})
        run_catalog(referee, galaxy, root, token_a, token_c)
        run_me(referee, galaxy, {'a': (uid_a, token_a), 'b': (uid_b, token_b),
                                 'c': (uid_c, token_c), 'd': (uid_d, token_d)})
        run_guests()
        run_views(referee, galaxy, token_a, token_b)
        run_first_use_views(referee, galaxy, base, token_a)
        run_fame(referee, galaxy, player_a, player_c, uid_a, uid_c, token_a)
        run_hardening(galaxy, token_a)
    finally:
        httpd.shutdown()
        httpd.server_close()
        n = referee.delete_everything()
        print(f'  removed {n} object(s) and document(s) from {galaxy}')

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    for name in FAIL:
        print(f'  failed: {name}')
    return 1 if FAIL else 0


def run_fame(referee, galaxy, player_a, player_c, uid_a, uid_c, token_a):
    import fame
    print('\nFame, and the fields only the referee reads')
    docs = [firebase_store.fame_doc(referee.fs, referee.prefix, u)
            for u in (uid_a, uid_c)]
    try:
        check('a sign-in with no Fame reads 0', player_a.fame(), 0)
        fame.record(referee, {uid_a: 12})
        check('a sign-in reads its own Fame', player_a.fame(), 12)
        check('and no one else\'s', player_c.fame(), 0)
        check('a caller with no token is refused',
              relay.handle('GET', f'/{galaxy}/fame', {}, b'')[0], 401)
        referee.update_state({turn_store.END_NOTICE_KEY: {'turn': 7},
                              turn_store.TYPE_KEY: turn_store.UNRANKED})
        code, _h, body = relay.handle(
            'GET', f'/{galaxy}/state',
            {'Authorization': f'Bearer {token_a}'}, b'')
        state = json.loads(body)
        check('/state leaves out the end-vote notice',
              (code, turn_store.END_NOTICE_KEY in state), (200, False))
        check('and serves the galaxy type', state.get(turn_store.TYPE_KEY),
              turn_store.UNRANKED)
    finally:
        referee.update_state({turn_store.END_NOTICE_KEY: None})
        for d in docs:
            d.delete()


def run(referee, galaxy, base, player_a, player_b, player_c, anonymous, ids):
    uid_a, token_a = ids['a']
    uid_b, _token_b = ids['b']
    uid_c, token_c = ids['c']
    uid_d, token_d = ids['d']

    def call(method, path, token=None, body=b''):
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        return relay.handle(method, f'/{galaxy}{path}', headers, body)

    print('who is asking')
    check('a request with no token is refused',
          call('GET', '/state')[0], 401)
    check('and the store is still only reachable as the referee',
          referee.state()['turn'], 7)
    check('a request whose token is not a token is refused',
          call('GET', '/state', 'not-a-token')[0], 401)
    # A token from another Firebase project is validly signed; only `aud`
    # rejects it.
    check('a token minted for another project is refused',
          call('GET', '/state', craft_token(aud='demo-somewhere-else'))[0],
          401)
    check('a token minted by something else is refused',
          call('GET', '/state', craft_token(iss='https://example.test/x'))[0],
          401)
    check('an expired token is refused',
          call('GET', '/state', craft_token(exp=int(time.time()) - 60))[0],
          401)
    # Shows the refusals above are not refusing every token.
    check('a real emulator token is accepted',
          call('GET', '/state', token_a)[0], 200)

    print('an email account plays once its address is verified')
    unverified = craft_token(sub=uid_a, user_id=uid_a, email_verified=False,
                             firebase={'sign_in_provider': 'password'})
    verified = craft_token(sub=uid_c, user_id=uid_c, email_verified=True,
                           firebase={'sign_in_provider': 'password'})
    code, _h, body = call('POST', f'/submission/{TURN}/DemoPlayer', unverified,
                          base64.b64encode(MINE))
    check('an unverified email account may not submit, even to its own seat',
          (code, json.loads(body).get('error')), (403, relay.UNVERIFIED))
    check('and nothing of it reached the store',
          referee.submission('DemoPlayer', TURN), None)
    code, _h, body = call('POST', '/join', unverified,
                          json.dumps({'name': 'Unverified'}).encode('utf-8'))
    check('nor ask to join',
          (code, json.loads(body).get('error')), (403, relay.UNVERIFIED))
    check('and no request is waiting', referee.join_requests(), [])
    check('it still reads the galaxy',
          call('GET', '/state', unverified)[0], 200)
    # Refused for the seat, not the address: the check above let it through.
    code, _h, body = call('POST', f'/submission/{TURN}/DemoPlayer', verified,
                          base64.b64encode(MINE))
    check('a verified one is judged on its seat as usual',
          (code, 'no seat' in json.loads(body).get('error', '')), (403, True))

    print('what any signed-in caller may read')
    state = player_a.state()
    check('state holds exactly the five fields the interface names',
          sorted(state), ['civs', 'deadline', 'hash', 'turn', 'turn_seconds'])
    # The seat map would tell every player which uid is which civ.
    check('and not the seat map beside them', 'seats' in state, False)
    check('current() is the turn the referee published',
          player_a.current()[0], 7)
    # The relay never carries a turn blob: these bytes came from Cloud Storage
    # in the base64 wire form and were decoded by the store.
    check('a turn blob comes back through Storage as it went in',
          player_a.turn_blob(7), BLOB7)
    check('has_turn is True for a published turn', player_a.has_turn(7), True)
    check('has_turn is False for one that was not',
          player_a.has_turn(99), False)
    check('a missing turn raises FileNotFoundError',
          type(refusal(player_a.turn_blob, 99)).__name__, 'FileNotFoundError')
    check('the archive of a turn nobody archived is None',
          player_a.archive_record(7), None)

    print('a uid with no seat')
    # The Games tab's view of a galaxy this player has not joined.
    check('an unseated caller reads the clock', player_c.current()[0], 7)
    check('an unseated caller reads a published turn',
          player_c.turn_blob(7), BLOB7)
    refused = refusal(player_c.submit, 'DemoPlayer', 7, MINE)
    check('an unseated caller may not submit as anyone',
          status_of(refused), 403)
    check('and is told that it holds no seat',
          'no seat' in body_of(refused), True)
    check('nothing of theirs reached the store',
          referee.submission('DemoPlayer', 7), None)

    # Under `first-use` a seat binds on the first submission, so a seatless
    # player must be able to ask whether it has already played. Only the
    # submission route writes a submission, and it needs a seat, so a seatless
    # caller has none.
    check('an unseated caller asking for its own submission is told there '
          'is none, rather than refused',
          player_c.submission('DemoPlayer', 7), None)
    check('and the same for a note', player_c.note('DemoPlayer', 7), [])
    denied = refusal(player_a.submission, 'Neighbor', 7)
    check('while a seated caller reading another civ is still refused',
          status_of(denied), 403)
    check('and told which civ it actually plays',
          'DemoPlayer' in body_of(denied), True)

    print('a seated player submits')
    where = player_a.submit('DemoPlayer', 7, MINE)
    check('submit names where it landed',
          bool(where) and 'DemoPlayer' in where, True)
    # The referee reads the object back, so this shows the bytes landed.
    check('the referee reads back exactly what was submitted',
          referee.submission('DemoPlayer', 7), MINE)
    check('has_submitted sees it through the relay',
          player_a.has_submitted('DemoPlayer', 7), True)
    check('and the submission list names them',
          json.loads(call('GET', '/submissions/7', token_a)[2]),
          ['DemoPlayer'])

    print('a seated player may not be another player')
    refused = refusal(player_a.submit, 'Neighbor', 7, THEIRS)
    check('submitting as another civ is refused', status_of(refused), 403)
    check('and the refusal names the seat this caller does hold',
          'DemoPlayer' in body_of(refused), True)
    check('and nothing was written for that civ',
          referee.submission('Neighbor', 7), None)
    refused = refusal(player_a.submission, 'Neighbor', 7)
    check('reading another player submission is refused',
          status_of(refused), 403)
    check('and reading their own is not',
          player_a.submission('DemoPlayer', 7), MINE)
    player_b.submit('Neighbor', 7, THEIRS)
    check('the other player submits for themselves',
          referee.submission('Neighbor', 7), THEIRS)
    # The read rule still holds once the object exists.
    check('and it is still unreadable by the first',
          status_of(refusal(player_a.submission, 'Neighbor', 7)), 403)

    print('only the referee publishes')
    for method, path, what in (
            ('POST', '/turn/8', 'publishing a turn'),
            ('POST', '/start', 'starting a galaxy'),
            ('POST', '/archive/7', 'writing an archive record'),
            ('POST', '/note/7/DemoPlayer', 'leaving a note')):
        code, _h, body = call(method, path, token_a, b'anything')
        check(f'{what} through the relay is refused', code, 403)
        check(f'and {what} says the referee does it, not the caller',
              'referee' in json.loads(body)['error'], True)
    check('the clock did not move', referee.current()[0], 7)
    check('and no turn 8 was written', referee.has_turn(8), False)
    # The ticket names the relay's own route, so a body posted there is a
    # submission.
    ticket = json.loads(call('GET', '/upload/submission/7/DemoPlayer',
                             token_a)[2])
    check('the upload ticket names the relay route, a POST, and no commit',
          (ticket['url'], ticket['method'], ticket['encoding'],
           ticket['commit']),
          ('/submission/7/DemoPlayer', 'POST', 'b64', None))
    check('a body posted straight to the submission route is taken',
          call('POST', '/submission/7/DemoPlayer', token_a,
               sp.encode_save(MINE))[0], 200)
    check('and is what the referee reads',
          referee.submission('DemoPlayer', 7), MINE)
    # The query is cut off before the path is routed, so `/start?civ=A` is
    # still a refused route (403).
    check('a query does not turn a refused route into an unknown one',
          call('POST', '/start?civ=A&seconds=60', token_a, BLOB8)[0], 403)

    print('a submission is for the turn being played')
    referee.publish(8, BLOB8)
    refused = refusal(player_a.submit, 'DemoPlayer', 7, MINE)
    # The turn is taken from the galaxy document, so a stale ticket cannot
    # write into a turn the referee has closed.
    check('a submission for the previous turn is refused',
          status_of(refused), 409)
    check('and the refusal names the turn being played',
          'turn 8' in body_of(refused), True)
    check('the closed turn still holds what it held',
          referee.submission('DemoPlayer', 7), MINE)
    player_a.submit('DemoPlayer', 8, MINE8)
    check('and a submission for the current turn is taken',
          referee.submission('DemoPlayer', 8), MINE8)

    print('a submission is capped and has to be a save')
    refused = refusal(player_a.submit, 'DemoPlayer', 8, HUGE)
    check('an oversized submission is refused', status_of(refused), 413)
    # Every refusal comes before the write, so the earlier submission stands.
    check('and the submission it was sent over still stands',
          referee.submission('DemoPlayer', 8), MINE8)
    check('and the galaxy document still says they have submitted',
          firebase_store.submitted_of(referee.doc.get().to_dict(), 8),
          ['DemoPlayer'])

    code, _h, body = call('POST', ticket_url(call, token_a, 8, 'DemoPlayer'),
                          token_a, b'this is not a save at all')
    check('a submission that is not a save is refused', code, 400)
    check('and says so rather than raising',
          'not a save' in json.loads(body)['error'], True)
    check('and does not replace the one before it',
          referee.submission('DemoPlayer', 8), MINE8)

    code, _h, body = call('POST', ticket_url(call, token_a, 8, 'DemoPlayer'),
                          token_a, sp.encode_save(make_blob(3)))
    # A real save of the wrong turn: parsing alone is not enough.
    check('a save of another turn is refused', code, 400)
    check('and does not replace it either',
          referee.submission('DemoPlayer', 8), MINE8)
    player_a.submit('DemoPlayer', 8, MINE8_B)
    check('and a good one still goes through afterwards',
          referee.submission('DemoPlayer', 8), MINE8_B)
    player_a.submit('DemoPlayer', 8, MINE8)

    print('who has submitted is answered without listing the bucket')
    # A launcher asks this every poll. Listings are counted at the relay's
    # Storage client, so any listing the route makes is seen.
    under = relay.store_for(galaxy)
    client = under.gcs
    listed = []
    real_list = client.list_blobs

    def counting_list(*a, **kw):
        listed.append(kw.get('prefix'))
        return real_list(*a, **kw)

    client.list_blobs = counting_list
    try:
        check('the relay names who has submitted for the current turn',
              json.loads(call('GET', '/submissions/8', token_a)[2]),
              ['DemoPlayer'])
        check('has_submitted through the relay is True for them',
              player_a.has_submitted('DemoPlayer', 8), True)
        check('and False for a player who has not',
              player_b.has_submitted('Neighbor', 8), False)
        check('and none of those three polls listed the bucket', listed, [])
        # A past turn is answered from the submission documents.
        check('a past turn is answered from the stored submissions',
              json.loads(call('GET', '/submissions/7', token_a)[2]),
              ['DemoPlayer', 'Neighbor'])
        check('and that did not list the bucket either', listed, [])
        # Shows the counter can see a listing at all.
        under._objects(7)
        check('CONTROL: a listing made on purpose is counted', len(listed), 1)
    finally:
        client.list_blobs = real_list
    check('the relay has no listing of its own',
          hasattr(relay, '_submitted_civs'), False)
    check('the document agrees with the stored submissions for the current '
          'turn', referee.submitted_civs(8), referee.listed_civs(8))
    # A commit that read turn 7 and landed after the publish of turn 8 must
    # neither count for turn 8 nor hide the turn-7 submissions.
    referee.record_submitted('Third', 7)
    check('a commit landing after the publish is not read as this turn',
          'Third' in referee.submitted_civs(8), False)
    check('and a past turn is still answered from the stored submissions',
          referee.submitted_civs(7), ['DemoPlayer', 'Neighbor'])

    print('notes go to the player they were left for')
    reasons = ['system 193: rename DROPPED, not a majority']
    referee.put_note('DemoPlayer', 8, reasons)
    check('a player reads their own note', player_a.note('DemoPlayer', 8),
          reasons)
    check('and not another player note',
          status_of(refusal(player_b.note, 'DemoPlayer', 8)), 403)
    check('a turn with no note for them is not a refusal',
          player_b.note('Neighbor', 8), [])

    print('a player reads only their own lines of the archive')
    record = {'turn': 7, 'published': 8, 'closed_at': 1700000000.0,
              'submitted': ['DemoPlayer', 'Neighbor'], 'missing': ['Third'],
              'dropped': [], 'ignored': ['Stranger'],
              'refused': {'DemoPlayer': reasons, 'Neighbor': ['other']},
              'joined': [{'uid': uid_a, 'key': uid_a, 'name': 'DemoPlayer',
                          'outcome': 'granted'},
                         {'uid': uid_b, 'key': uid_b, 'name': 'Neighbor',
                          'outcome': 'granted'}],
              'hash_in': 'aa', 'hash_submissions': {'DemoPlayer': 'bb'},
              'scans': ['s1'], 'arms': {'Neighbor': [3]},
              'end_votes': ['Neighbor']}
    referee.archive(7, record)
    check('the referee still reads the whole record',
          referee.archive_record(7), record)
    check('a player reads their own lines', player_a.archive_record(7),
          {'turn': 7, 'published': 8, 'closed_at': 1700000000.0,
           'submitted': ['DemoPlayer'], 'missing': [], 'dropped': [],
           'end_votes': [], 'refused': {'DemoPlayer': reasons},
           'joined': [record['joined'][0]]})
    mine_b = player_b.archive_record(7)
    check('another player is served theirs',
          (mine_b['refused'], mine_b['end_votes'],
           [o['uid'] for o in mine_b['joined']]),
          ({'Neighbor': ['other']}, ['Neighbor'], [uid_b]))
    check('no uid but the caller\'s is served',
          uid_a in json.dumps(mine_b), False)
    check('a seatless caller is served no record',
          player_c.archive_record(7), None)

    print('a seat the operator did not bind')
    refused = refusal(player_c.submit, 'Third', 8, MINE8)
    # First-use seat claims are off unless the operator turns them on.
    check('claiming a seat is refused until the operator allows it',
          status_of(refused), 403)
    referee.doc.set({'seat_claim': 'first-use'}, merge=True)
    # A read never claims a seat under first-use. A seatless caller has no
    # note, so the read answers empty.
    check('a read answers empty rather than claiming',
          player_c.note('Third', 8), [])
    check('and no seat was bound by the attempt',
          (referee.doc.get().to_dict().get('seats') or {}).get(uid_c), None)
    player_c.submit('Third', 8, MINE8)
    check('with first-use allowed, an unheld civ is taken',
          referee.submission('Third', 8), MINE8)
    doc = referee.doc.get().to_dict()
    check('and the seat is written down rather than assumed each time',
          (doc.get('seats') or {}).get(uid_c), 'Third')
    # The recorded claim stops a second caller taking the same civ.
    player_d = HttpTurnStore(base, token=lambda: token_d)
    refused = refusal(player_d.submit, 'Third', 8, MINE8)
    check('a second caller may not take a seat that is held',
          status_of(refused), 403)
    check('and is told the seat is held rather than that it does not exist',
          'already held' in body_of(refused), True)
    refused = refusal(player_c.submit, 'DemoPlayer', 8, MINE8)
    check('and the first caller is now that civ and no other',
          status_of(refused), 403)
    refused = refusal(player_d.submit, 'NotInTheRoster', 8, MINE8)
    check('a civ that is not in the roster cannot be claimed',
          status_of(refused), 403)
    check('and is told it is not a civ here',
          'not a civ' in body_of(refused), True)
    check('the referee still sees the roster it started with',
          referee.civs(), ['DemoPlayer', 'Neighbor', 'Third'])

    print('the token does not follow a redirect off site')
    # Cloud Storage refuses a signed URL request that also carries an
    # Authorization header, and `urllib` copies headers onto a redirect. The
    # emulator ignores the header, so only this check covers the handler.
    handler = turn_store._drop_auth_on_redirect()()
    req = urllib.request.Request('http://one.test/a')
    req.add_header('Authorization', 'Bearer secret')
    same = handler.redirect_request(req, None, 302, 'Found', {},
                                    'http://one.test/b')
    other = handler.redirect_request(req, None, 302, 'Found', {},
                                     'http://two.test/b')
    check('a redirect within the relay keeps the token',
          [v for k, v in same.headers.items() if k.lower() == 'authorization'],
          ['Bearer secret'])
    check('a redirect to Cloud Storage does not',
          [v for k, v in other.headers.items()
           if k.lower() == 'authorization'], [])

    print('the launcher sends no header when it has no identity')
    # A token callable that answers None, or no callable at all, sends no
    # Authorization header.
    check('a store with no token is refused by the relay rather than crashing',
          status_of(refusal(anonymous.state)), 401)
    empty = HttpTurnStore(base, token=lambda: None)
    check('and a token callable that answers None is the same thing',
          status_of(refusal(empty.state)), 401)

    print('what the relay carries and what it does not')
    # A submission is served from its document with the blob's ETag; a
    # matching If-None-Match gets 304 and no body.
    code, headers, body = call('GET', '/submission/8/DemoPlayer', token_a)
    check('a submission is served as its wire form, with its tag',
          (code, sp.decode_save(body), headers.get('ETag')),
          (200, MINE8, f'"{turn_store.submission_tag(MINE8)}"'))
    code, _h, body = relay.handle(
        'GET', f'/{galaxy}/submission/8/DemoPlayer',
        {'Authorization': f'Bearer {token_a}',
         'If-None-Match': headers['ETag']}, b'')
    check('asked with that tag, it is 304 and sends nothing', (code, body),
          (304, b''))
    code, _h, body = relay.handle(
        'GET', f'/{galaxy}/submission/8/DemoPlayer',
        {'Authorization': f'Bearer {token_a}',
         'If-None-Match': f'"{turn_store.submission_tag(MINE8_B)}"'}, b'')
    check('asked with another tag, it sends the bytes',
          (code, sp.decode_save(body) if code == 200 else None),
          (200, MINE8))

    print('a name taken over after a reclaim reads nothing from before its seat')
    referee.put_note('DemoPlayer', 8, ['an earlier holder\'s note'])
    code, _h, _b = call('GET', '/note/8/DemoPlayer', token_a)
    check('a seat reads its own note', code, 200)
    referee.update_state({turn_store.JOINED_KEY: {'DemoPlayer': {'turn': 9}}})
    check('seated at turn 9, its turn 8 note is not served',
          call('GET', '/note/8/DemoPlayer', token_a)[0], 404)
    check('nor its turn 8 submission',
          call('GET', '/submission/8/DemoPlayer', token_a)[0], 404)
    check('nor its turn 8 archive lines',
          call('GET', '/archive/8', token_a)[0], 404)
    from google.cloud import firestore
    referee.update_state({turn_store.JOINED_KEY: firestore.DELETE_FIELD})
    check('and a seat from the start reads it again',
          call('GET', '/note/8/DemoPlayer', token_a)[0], 200)

    # The turn blob grows with the galaxy, so it is served from Storage by
    # redirect.
    code, headers, body = call('GET', '/turn/8', token_a)
    check('a turn download is a redirect, not a body', code, 302)
    check('and carries no bytes of the blob', body, b'')
    check('and points at Cloud Storage rather than at the relay',
          headers['Location'].startswith(
              os.environ['STORAGE_EMULATOR_HOST'].rstrip('/')), True)

    run_joins(referee, galaxy, call, ids)
    run_scans(referee, call, ids, player_a)


def run_scans(referee, call, ids, player_a):
    """Scans through the relay: asked by a seat for its own civ, answered by
    the referee alone, delivered or cancelled by the civ that asked.

    Each check reads back through the referee's store.
    """
    _uid_a, token_a = ids['a']
    _uid_b, token_b = ids['b']
    turn = referee.current()[0]

    def waiting():
        return [r['id'] for r in referee.scans_waiting()]

    print('a scan is asked by a seat for its own civ')
    sid = player_a.ask_scan('DemoPlayer', turn, 0, [384])
    rec = referee.scan(sid)
    check('the launcher files a scan', waiting(), [sid])
    check('as the request the client sent',
          (rec['civ'], rec['turn'], rec['type'], rec['targets'], rec['state']),
          ('DemoPlayer', turn, 0, [384], 'asked'))
    request = turn_store.scan_request(0, [384])
    check('a scan for another civ is refused',
          call('POST', f'/scan/{turn}/Neighbor', token_a, request)[0], 403)
    check('a scan for a turn not being played is refused',
          call('POST', f'/scan/{turn - 1}/DemoPlayer', token_a, request)[0],
          409)
    check('a request that does not read as one is refused',
          call('POST', f'/scan/{turn}/DemoPlayer', token_a, b'\x01\0\0\0')[0],
          400)
    check('a request past the size cap is refused',
          call('POST', f'/scan/{turn}/DemoPlayer', token_a,
               b'\0' * (relay.MAX_SCAN_BYTES + 1))[0], 413)
    check('and none of them filed anything', waiting(), [sid])

    print('a scan is read and moved only by the civ that asked')
    check('the asker reads it back', player_a.scan(sid)['state'], 'asked')
    check('another seat reads it as missing',
          call('GET', f'/scan/{sid}', token_b)[0], 404)
    check('a player may not answer it',
          call('POST', f'/scan/{sid}/answered', token_a)[0], 403)
    check('another seat may not cancel it',
          call('POST', f'/scan/{sid}/cancelled', token_b)[0], 404)
    check('and it is still waiting', waiting(), [sid])
    referee.move_scan(sid, turn_store.SCAN_ANSWERED, answer=b'\x01\x02')
    check('the referee\'s answer reaches the asker as bytes',
          (player_a.scan(sid)['state'], player_a.scan(sid)['answer']),
          ('answered', b'\x01\x02'))
    check('the asker marks it delivered',
          player_a.move_scan(sid, 'delivered')['state'], 'delivered')
    check('and the referee counts it delivered on this turn',
          [r['id'] for r in referee.delivered_scans(turn, 'DemoPlayer')],
          [sid])
    check('a delivered scan is not cancelled after',
          player_a.move_scan(sid, 'cancelled')['state'], 'delivered')

    print('a scan given up on is never charged')
    other = player_a.ask_scan('DemoPlayer', turn, 2, [677, 678])
    check('the asker cancels it while it waits',
          player_a.move_scan(other, 'cancelled')['state'], 'cancelled')
    late = referee.move_scan(other, turn_store.SCAN_ANSWERED, answer=b'late')
    check('an answer that comes after leaves it cancelled', late['state'],
          'cancelled')
    check('and only the delivered scan counts',
          [r['id'] for r in referee.delivered_scans(turn)], [sid])
    check('a path that is not a scan id is missing',
          call('GET', '/scan/not-a-scan', token_a)[0], 404)

    print('a civ may have only so many scans waiting')
    held = [player_a.ask_scan('DemoPlayer', turn, 0, [384])
            for _ in range(relay.SCANS_WAITING_PER_CIV)]
    code, _h, body = call('POST', f'/scan/{turn}/DemoPlayer', token_a, request)
    check('one more is refused', code, 429)
    check('and says why', json.loads(body)['error'], relay.SCANS_WAITING)
    check('and filed nothing', sorted(waiting()), sorted(held))
    player_a.move_scan(held[0], 'cancelled')
    check('once one is cancelled another may be asked',
          call('POST', f'/scan/{turn}/DemoPlayer', token_a, request)[0], 200)
    for sid in [r['id'] for r in referee.scans_waiting()]:
        player_a.move_scan(sid, 'cancelled')


def run_hardening(galaxy, token_a):
    """Headers, errors and the unsigned-token path."""
    print('\nhardening')
    headers = {'Authorization': f'Bearer {token_a}'}
    code, out, _body = relay.handle('GET', f'/{galaxy}/state', headers, b'')
    check('a JSON answer says nosniff',
          (code, out.get('X-Content-Type-Options')), (200, 'nosniff'))
    code, out, _body = relay.handle('GET', f'/{galaxy}/turn/{TURN}', headers,
                                    b'')
    check('a redirect says nosniff', out.get('X-Content-Type-Options'),
          'nosniff')

    for name in ('..', '.', '_catalog', 'a\\b', 'x' * 2000, 'no-such-galaxy'):
        code, _out, body = relay.handle('GET', f'/{name}/state', headers, b'')
        check(f'a galaxy named {name[:12]!r} is a 404', code, 404)
        check('whose answer is short', len(body) < 200, True)
    check('a galaxy that does not exist is not kept',
          'no-such-galaxy' in relay._STORES, False)
    check('nor a name that cannot be a galaxy',
          [g for g in relay._STORES if not relay.galaxy_id_ok(g)],
          [relay.CATALOG] if relay.CATALOG in relay._STORES else [])
    check('a real galaxy is kept', galaxy in relay._STORES, True)

    route = relay._route

    def broken(*_a):
        raise KeyError('seats of uid-secret')
    relay._route = broken
    try:
        code, _h, body = relay.handle('GET', f'/{galaxy}/state', headers, b'')
    finally:
        relay._route = route
    error = json.loads(body)['error']
    check('an unexpected error is a 500', code, 500)
    check('which names no exception and no detail',
          ('KeyError' in error, 'uid-secret' in error), (False, False))
    check('and carries a reference',
          error.startswith(relay.UNEXPECTED.split('{')[0]), True)

    import contextlib
    import io

    def logged(*request):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = relay.handle(*request)[0]
        return code, [json.loads(line) for line in err.getvalue().splitlines()
                      if line.startswith('{')]

    code, lines = logged('POST', f'/{galaxy}/submission/{TURN - 1}/DemoPlayer',
                         headers, b'x')
    check('a refusal writes one log line',
          (code, [(r['message'], r['status']) for r in lines]),
          (code, [('refused', code)]))
    check('naming the caller by player code, the route and the reason',
          (lines[0]['caller'], lines[0]['path'].startswith(f'/{galaxy}/'),
           bool(lines[0]['reason'])),
          (lines[0]['caller'], True, True))
    check('the player code is eight characters', len(lines[0]['caller']), 8)
    check('and the line holds no token', token_a in json.dumps(lines), False)
    code, lines = logged('GET', f'/{galaxy}/state',
                         {'Authorization': 'Bearer not-a-token'}, b'')
    check('a refused token is logged with no caller', (code, lines[0]['caller']),
          (401, ''))
    code, lines = logged('GET', f'/{galaxy}/turn/{TURN + 50}', headers, b'')
    check('a turn not out yet (404) is not logged', (code, lines), (404, []))

    def answered(method, path, headers, body):
        relay._CALLER.set('abcd1234')
        return 200, {}, b''
    relay._route = answered
    try:
        code, lines = logged('POST', f'/{galaxy}/arms', headers, b'x')
        _c, read = logged('GET', f'/{galaxy}/state', headers, b'')
    finally:
        relay._route = route
    check('an accepted write writes one log line',
          [(r['message'], r['severity'], r['status'], r['method'], r['caller'])
           for r in lines],
          [('accepted', 'INFO', 200, 'POST', 'abcd1234')])
    check('and an accepted read writes none', read, [])

    saved = os.environ['CS_RELAY_PROJECT']
    os.environ['CS_RELAY_PROJECT'] = 'cs-resurgence'
    try:
        relay.verify_claims(token_a)
        refused = None
    except relay.Refused as exc:
        refused = exc.code
    finally:
        os.environ['CS_RELAY_PROJECT'] = saved
    check('unsigned tokens are not read for a project that is not demo-',
          refused, 500)


def run_views(referee, galaxy, token_a, token_b):
    """A seat named in a turn's views is served its own; see `fog`."""
    def location(token, turn):
        code, headers, _body = relay.handle(
            'GET', f'/{galaxy}/turn/{turn}',
            {'Authorization': f'Bearer {token}'}, b'')
        return code, urllib.parse.unquote(headers.get('Location', ''))

    print('each seat is served its own view of a turn')
    public = turn_store.PUBLIC_VIEW
    turn = referee.state()['turn'] + 1
    shared, view = make_blob(turn), make_blob(turn, filler=b'v')
    referee.publish(turn, shared, views={'DemoPlayer': view,
                                         public: make_blob(turn, filler=b'p')})
    code, where = location(token_a, turn)
    check('a seat with a view is sent to it',
          (code, referee.view_object('DemoPlayer', turn) in where), (302, True))
    code, where = location(token_b, turn)
    check('a roster seat the views do not name is sent to the turn, which is '
          'its view', (code, referee.turn_object(turn) in where), (302, True))
    _uid, token_e = sign_up()
    code, where = location(token_e, turn)
    check('a sign-in with no seat is sent to the view without news',
          (code, referee.view_object(public, turn) in where), (302, True))
    check('the referee reads the view back',
          referee.view_blob('DemoPlayer', turn), view)
    check('and None for a civ given none', referee.view_blob('Neighbor', turn),
          None)
    referee.publish(turn + 1, make_blob(turn + 1))
    check('the next publish keeps the last turn\'s views',
          referee._has(referee.view_object('DemoPlayer', turn)), True)
    code, where = location(token_a, turn)
    check('so a launcher asking for it as the turn changes still gets its own',
          (code, referee.view_object('DemoPlayer', turn) in where), (302, True))
    code, where = location(token_a, turn + 1)
    check('a current turn published with no views sends every seat to the turn',
          (code, referee.turn_object(turn + 1) in where), (302, True))
    referee.publish(turn + 2, make_blob(turn + 2))
    check('the publish after that keeps them for the replay',
          (referee._has(referee.view_object('DemoPlayer', turn)),
           referee._has(referee.view_object(public, turn))), (True, True))
    code, _where = location(token_a, turn)
    check('but the turn route no longer serves them', code, 403)
    code, _where = location(token_a, turn + 1)
    check('and an earlier turn with no views is not served whole', code, 403)


def run_first_use_views(referee, galaxy, base, token_a):
    """A first-use player reads the unheld civ it names before it claims it."""
    def location(token, turn, civ=None):
        q = f'?civ={urllib.parse.quote(civ)}' if civ else ''
        code, headers, _body = relay.handle(
            'GET', f'/{galaxy}/turn/{turn}{q}',
            {'Authorization': f'Bearer {token}'}, b'')
        return code, urllib.parse.unquote(headers.get('Location', ''))

    print('a first-use player is served the civ it names before claiming it')
    public = turn_store.PUBLIC_VIEW
    doc = referee.doc.get().to_dict()
    # Fourth has a view and nobody holds it; Fifth is on the roster with none.
    referee.doc.set({'seat_claim': 'first-use',
                     'civs': list(doc.get('civs') or []) + ['Fourth', 'Fifth']},
                    merge=True)
    turn = referee.state()['turn'] + 1
    fourth = make_blob(turn, filler=b'f')
    referee.publish(turn, make_blob(turn),
                    views={'DemoPlayer': make_blob(turn, filler=b'v'),
                           'Fourth': fourth,
                           public: make_blob(turn, filler=b'p')})
    uid_e, token_e = sign_up()
    code, where = location(token_e, turn, 'Fourth')
    check('a seatless sign-in naming an unheld civ is sent to its view',
          (code, referee.view_object('Fourth', turn) in where), (302, True))
    player_e = HttpTurnStore(base, token=lambda: token_e)
    check('the launcher\'s served_turn gets that view\'s bytes',
          player_e.served_turn('Fourth', turn), fourth)
    check('and the read claims nothing',
          uid_e in (referee.doc.get().to_dict().get('seats') or {}), False)
    code, where = location(token_e, turn)
    check('naming no civ is still the view without news',
          (code, referee.view_object(public, turn) in where), (302, True))
    code, where = location(token_e, turn, 'DemoPlayer')
    check('naming a held civ is the view without news',
          (code, referee.view_object(public, turn) in where), (302, True))
    code, where = location(token_e, turn, 'Nobody')
    check('naming a civ off the roster is the view without news',
          (code, referee.view_object(public, turn) in where), (302, True))
    code, where = location(token_e, turn, 'Fifth')
    check('naming a roster civ with no view is the view without news, not the '
          'whole turn', (code, referee.view_object(public, turn) in where),
          (302, True))
    code, where = location(token_a, turn, 'Fourth')
    check('a seated caller naming another civ is sent to its own',
          (code, referee.view_object('DemoPlayer', turn) in where), (302, True))

    # A seat taken while this instance holds the document is not served.
    location(token_e, turn, 'Fourth')
    uid_f, token_f = sign_up()
    referee.doc.set({'seats': {uid_f: 'Fourth'}}, merge=True)
    _uid, token_g = sign_up()
    code, where = location(token_g, turn, 'Fourth')
    check('once Fourth is claimed, another sign-in naming it is not sent to it',
          (code, referee.view_object(public, turn) in where), (302, True))
    code, where = location(token_f, turn, 'Fourth')
    check('while the sign-in that claimed it is',
          (code, referee.view_object('Fourth', turn) in where), (302, True))

    referee.doc.set({'seat_claim': '', 'seats': {uid_f: None}}, merge=True)
    relay.forget_doc(referee)
    code, where = location(token_e, turn, 'Fourth')
    check('with first-use off, naming an unheld civ is the view without news',
          (code, referee.view_object(public, turn) in where), (302, True))


def run_catalog(referee, galaxy, root, token_a, token_c):
    """The galaxy listing route and the directory over it.

    A listing row may say only what `/state` may say about a galaxy.
    """
    def call(method, path, token=None):
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        return relay.handle(method, path, headers, b'')

    print('the listing, which is about no galaxy')
    check('a listing with no token is refused', call('GET', '/')[0], 401)
    check('and one with a token that is not a token is refused',
          call('GET', '/', 'not-a-token')[0], 401)
    referee.update_state({turn_store.NOTICE_KEY: 'Before you join\n===\n- x\n'})
    code, _headers, body = call('GET', '/', token_a)
    check('a signed-in caller gets a listing', code, 200)
    rows = json.loads(body)['galaxies']
    mine = [r for r in rows if r['id'] == galaxy]
    check('the galaxy the referee started is in it', len(mine), 1)
    row = mine[0]
    # A row is built from the `/state` allowlist, so it carries no uid to civ
    # mapping.
    check('a row carries no seat map', 'seats' in row, False)
    check('and not the record of who was seated when',
          turn_store.JOINED_KEY in row, False)
    check('a row leaves out the join notice, which /state serves',
          turn_store.NOTICE_KEY in row, False)
    code, _headers, body = call('GET', f'/{galaxy}/state', token_a)
    check('and /state serves the galaxy\'s own join notice',
          (code, json.loads(body).get(turn_store.NOTICE_KEY)),
          (200, 'Before you join\n===\n- x\n'))
    referee.update_state({turn_store.NOTICE_KEY: None})
    check('a row says which galaxy it is', row.get('id'), galaxy)
    check('and carries the turn the referee published',
          row.get('turn'), referee.state()['turn'])

    print('the directory a launcher holds over it')
    directory = galaxy_directory.open_directory(root, token=lambda: token_a)
    check('an https spec opens the HTTP directory',
          type(directory).__name__, 'HttpGalaxyDirectory')
    listed = {g.id: g for g in directory.galaxies(player='DemoPlayer')}
    check('it lists the galaxy', galaxy in listed, True)
    g = listed[galaxy]
    check('a row is joined for a player who holds a civ', g.joined, True)
    check('and not for one who does not',
          directory.galaxy(galaxy, player='Nobody').joined, False)
    check('players is how many civs the galaxy has',
          g.players, len(referee.state()['civs']))
    check('joining is how many requests are waiting',
          g.joining, len(referee.join_requests()))
    check('and the listing row says the same without naming anyone',
          row.get(turn_store.JOINING_KEY), len(referee.join_requests()))
    check('the row names a store back through this same relay',
          g.store, f'{root}/{galaxy}')
    # The store a row names is one the player can open.
    played = directory.store(galaxy)
    check('and that store reads the same turn the row showed',
          played.state()['turn'], g.turn)
    check('galaxy() answers None for one that is not there',
          directory.galaxy('no-such-galaxy'), None)

    print('what a player may not do to the listing')
    check('a POST to the listing is not a route',
          call('POST', '/', token_a)[0], 404)
    # Registering, opening and closing a galaxy are the operator's.
    check('registering through the relay is refused',
          type(refusal(directory.register, galaxy)).__name__,
          'NotImplementedError')
    check('and so is opening or closing a galaxy',
          type(refusal(directory.set_status, galaxy, 'closed')).__name__,
          'NotImplementedError')
    other = galaxy_directory.open_directory(root, token=lambda: token_c)
    check('another signed-in caller sees the same galaxies',
          sorted(r.id for r in other.galaxies()),
          sorted(r.id for r in directory.galaxies()))


def run_guests():
    """How each seat signed in, the switch that turns guests away, and a
    guest's seats and waiting joins moving to an account. On three galaxies
    of its own."""
    stamp = int(time.time())
    one, two = f'guests1_{stamp}', f'guests2_{stamp}'
    three = f'guests3_{stamp}'
    ref1 = FirebaseTurnStore(PROJECT, one, bucket=BUCKET)
    ref2 = FirebaseTurnStore(PROJECT, two, bucket=BUCKET)
    ref3 = FirebaseTurnStore(PROJECT, three, bucket=BUCKET)
    ref1.start(BLOB7, ['Alpha', 'Beta'], turn_seconds=1800)
    ref2.start(BLOB7, ['Gamma', 'Delta'], turn_seconds=1800)
    ref3.start(BLOB7, ['Epsilon'], turn_seconds=1800)
    guest_uid, guest = sign_up()
    linked_uid, linked_guest = sign_up()
    acct_uid = f'acct{stamp}'
    google = {'sign_in_provider': 'google.com'}
    account = craft_token(sub=acct_uid, user_id=acct_uid, firebase=google)
    # The same uid after its guest linked Google.
    linked = craft_token(sub=linked_uid, user_id=linked_uid, firebase=google)
    unverified = craft_token(sub=f'pw{stamp}', user_id=f'pw{stamp}',
                             email_verified=False,
                             firebase={'sign_in_provider': 'password'})
    ref1.doc.set({'seats': {guest_uid: 'Alpha', linked_uid: 'Beta'}},
                 merge=True)
    ref2.doc.set({'seats': {guest_uid: 'Gamma', acct_uid: 'Delta'}},
                 merge=True)

    def lodge(name):
        ref3.request_join({'name': name, 'uid': guest_uid,
                           'requested_at': time.time(),
                           'requested_turn': TURN})

    lodge('Newbie')

    def call(method, path, token=None, body=b''):
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        return relay.handle(method, path, headers, body)

    def doc(ref):
        return ref.doc.get().to_dict() or {}

    def move(token, body):
        return call('POST', f'/{relay.GUEST_ROUTE}', token, body)

    try:
        print('guests: how each seat signed in')
        check('a guest\'s submission is taken',
              call('POST', f'/{one}/submission/{TURN}/Alpha', guest,
                   MINE)[0], 200)
        check('and its provider is recorded with the seat',
              doc(ref1).get(relay.PROVIDERS_KEY, {}).get(guest_uid),
              'anonymous')
        check('the record is not served with the state',
              relay.PROVIDERS_KEY in json.loads(
                  call('GET', f'/{one}/state', guest)[2]), False)
        call('POST', f'/{one}/submission/{TURN}/Beta', linked_guest, THEIRS)
        check('a guest that linked Google keeps its uid and seat',
              call('POST', f'/{one}/submission/{TURN}/Beta', linked,
                   THEIRS)[0], 200)
        check('and the record follows it to the new provider',
              doc(ref1).get(relay.PROVIDERS_KEY, {}).get(linked_uid),
              'google.com')

        print('guests: the switch')
        ref1.doc.update({relay.GUESTS_KEY: relay.GUESTS_REFUSE})
        code, _h, body = call('GET', f'/{one}/state', guest)
        check('with `guests: refuse` a guest is refused the state', code, 403)
        check('in the sentence the launcher looks for',
              'log in to play' in json.loads(body).get('error', ''), True)
        before = ref1.submission('Alpha', TURN)
        check('and a guest\'s submission is refused',
              call('POST', f'/{one}/submission/{TURN}/Alpha', guest,
                   make_blob(TURN, b'z'))[0], 403)
        check('leaving the stored one as it was',
              ref1.submission('Alpha', TURN), before)
        check('an account still plays there',
              call('GET', f'/{one}/state', linked)[0], 200)
        check('a guest still plays a galaxy without the switch',
              call('GET', f'/{two}/state', guest)[0], 200)
        check('and still gets the listing', call('GET', '/', guest)[0], 200)
        ref1.doc.update({relay.GUESTS_KEY: 'allow'})
        check('any other value lets guests back',
              call('GET', f'/{one}/state', guest)[0], 200)

        print('guests: moving a guest\'s seats to an account')
        body = json.dumps({'guest': guest}).encode('utf-8')
        check('a guest bearer is refused', move(guest, body)[0], 403)
        check('an unverified email account is refused',
              move(unverified, body)[0], 403)
        check('a body naming an account, not a guest, is refused',
              move(account, json.dumps({'guest': linked}).encode())[0], 403)
        check('a body that is not JSON is refused',
              move(account, b'not json')[0], 400)
        check('one naming no guest is refused',
              move(account, b'{}')[0], 400)
        check('and none of those moved a seat',
              (doc(ref1)['seats'].get(guest_uid),
               doc(ref2)['seats'].get(guest_uid)), ('Alpha', 'Gamma'))
        code, _h, out = move(account, body)
        got = json.loads(out)
        check('both tokens move the seats', code, 200)
        check('the answer names each seat moved, and each waiting join',
              got.get('moved'), [{'galaxy': one, 'civ': 'Alpha'},
                                 {'galaxy': three, 'civ': 'Newbie',
                                  'waiting': True}])
        check('and each kept, with why',
              [(k['galaxy'], k['civ']) for k in got.get('kept') or []],
              [(two, 'Gamma')])
        after = doc(ref1)
        check('the account holds the seat and the guest does not',
              (after['seats'].get(acct_uid), guest_uid in after['seats']),
              ('Alpha', False))
        check('the move is recorded as the relay\'s',
              {k: after['seats_rebound']['Alpha'].get(k)
               for k in ('from', 'to', 'by')},
              {'from': guest_uid, 'to': acct_uid, 'by': 'relay'})
        served = call('GET', f'/{one}/state', account)[2].decode('utf-8')
        check('the move is not served with the state (M15)',
              'seats_rebound' in served, False)
        check('and the state names neither sign-in',
              (guest_uid in served, acct_uid in served), (False, False))
        check('and the seat now reads as the account\'s provider',
              (after[relay.PROVIDERS_KEY].get(acct_uid),
               guest_uid in after[relay.PROVIDERS_KEY]),
              ('google.com', False))
        check('a galaxy where the account already plays is left alone',
              doc(ref2)['seats'],
              {guest_uid: 'Gamma', acct_uid: 'Delta'})
        check('the guest can no longer submit the moved seat',
              call('POST', f'/{one}/submission/{TURN}/Alpha', guest,
                   MINE)[0], 403)
        check('the account can',
              call('POST', f'/{one}/submission/{TURN}/Alpha', account,
                   MINE)[0], 200)
        again = json.loads(move(account, body)[2])
        check('a second move finds nothing more to move',
              (again.get('moved'), len(again.get('kept') or [])), ([], 1))
        check('the waiting join is filed under the account now',
              (ref3.join_request(guest_uid),
               (ref3.join_request(acct_uid) or {}).get('name'),
               (ref3.join_request(acct_uid) or {}).get('uid')),
              (None, 'Newbie', acct_uid))
        check('and the account reads it back through the relay',
              json.loads(call('GET', f'/{three}/join',
                              account)[2]).get('state'), 'waiting')
        lodge('Newbie2')
        third = json.loads(move(account, body)[2])
        check('a guest join where the account is already waiting is kept',
              [(k['galaxy'], k['civ'], k['why'])
               for k in third.get('kept') or [] if k['galaxy'] == three],
              [(three, 'Newbie2',
                'this account is already waiting to join here')])
        check('and both requests stay where they were',
              ((ref3.join_request(guest_uid) or {}).get('name'),
               (ref3.join_request(acct_uid) or {}).get('name')),
              ('Newbie2', 'Newbie'))
        check('the route takes only a POST',
              call('GET', f'/{relay.GUEST_ROUTE}', account)[0], 404)
    finally:
        for ref in (ref1, ref2, ref3):
            ref.delete_everything()


def run_joins(referee, galaxy, call, ids):
    """Joins through the relay: the one request from a caller with no seat.

    Each check reads back through the referee's store.
    """
    uid_a, token_a = ids['a']
    uid_c, token_c = ids['c']
    uid_d, token_d = ids['d']

    def lodge(token, **fields):
        return call('POST', '/join', token, json.dumps(fields).encode('utf-8'))

    print('a join is the one request from somebody with no seat')
    code, _h, body = lodge(token_d, name='Newcomer', build='0.1.0+dev',
                           uid='somebody-elses-uid', requested_at=0.0)
    check('an unseated caller may lodge a join', code, 200)
    waiting = referee.join_requests()
    check('and the referee sees it waiting',
          [r['key'] for r in waiting], [uid_d])
    # A request filed under another player's uid would take that player's next
    # seat.
    check('filed under the uid in the token and not the one in the body',
          waiting[0]['uid'], uid_d)
    check('carrying the name that was asked for', waiting[0]['name'],
          'Newcomer')
    check('and the turn the galaxy is actually playing',
          waiting[0]['requested_turn'], referee.current()[0])
    # `requested_at` decides which of two joins gets the last free planet, so
    # the caller may not set it.
    check('and a clock the caller did not set',
          waiting[0]['requested_at'] > 1.0, True)
    # A join is granted by the worker on the authoritative blob; lodging one
    # binds nothing.
    check('lodging a join takes no seat',
          (referee.doc.get().to_dict().get('seats') or {}).get(uid_d), None)
    check('and adds nobody to the roster', referee.civs(),
          ['DemoPlayer', 'Neighbor', 'Third'])

    print('a request is read back by the caller that lodged it')
    check('the caller reads their own request',
          json.loads(call('GET', '/join', token_d)[2])['state'], 'waiting')
    # The route answers about the caller only, so it does not reveal who else
    # is asking to join.
    check('another caller sees nothing of it',
          json.loads(call('GET', '/join', token_a)[2])['state'], 'none')
    check('and may not ask for it by key',
          call('GET', f'/join/{uid_d}', token_a)[0], 403)
    check('the caller may ask for it by its own key',
          json.loads(call('GET', f'/join/{uid_d}', token_d)[2])['name'],
          'Newcomer')
    # The relay has no route listing waiting joins: that list would name
    # everyone trying to join.
    check('there is no route here that lists what is waiting',
          call('GET', '/joins', token_d)[0], 403)

    print('the worker answers a join, and nobody else does')
    code, _h, body = call('POST', f'/join/{uid_d}', token_d,
                          b'{"outcome": "granted"}')
    check('a caller may not answer its own request', code, 403)
    check('and says the worker does it at a boundary',
          'worker' in json.loads(body)['error'], True)
    check('and nothing was answered', referee.join_answer(uid_d), None)
    check('the request is still waiting',
          [r['key'] for r in referee.join_requests()], [uid_d])

    print('who may ask, and for what name')
    code, _h, body = lodge(token_a, name='Another')
    # A seated player lodging a join would be asking for a second empire.
    check('a caller already on the roster is refused', code, 409)
    check('and is told which seat it holds',
          'DemoPlayer' in json.loads(body)['error'], True)
    check('a name already seated is refused', lodge(token_d,
                                                    name='DemoPlayer')[0], 409)
    check('and so is the same name spelled differently',
          lodge(token_d, name='demoplayer')[0], 409)
    check('and the request that was waiting is untouched',
          referee.join_request(uid_d)['name'], 'Newcomer')
    lodge(token_d, name='Newcomer2')
    check('pressing Join again replaces rather than joining',
          [r['name'] for r in referee.join_requests()], ['Newcomer2'])

    print('a seat that was reclaimed is not a seat')
    # A reclaim leaves the uid in `seats`, so whether a caller may ask again is
    # decided by the roster.
    referee.update_state({'civs': ['DemoPlayer', 'Neighbor']})
    check('the reclaimed player may ask for a seat again',
          lodge(token_c, name='Third')[0], 200)
    check('and the referee sees both requests',
          sorted(r['key'] for r in referee.join_requests()),
          sorted([uid_c, uid_d]))
    # The seat map still names Third for this uid, as a reclaim leaves it. A
    # write from it is refused with the reclaim details.
    referee.update_state({turn_store.RECLAIMED_KEY: {
        'Third': {'turn': 8, 'missed': 12}}})
    now_turn = referee.current()[0]
    code, _h, body = call('POST', f'/submission/{now_turn}/Third', token_c,
                          sp.encode_save(make_blob(now_turn)))
    check('a reclaimed seat may not submit', code, 403)
    check('and is told it was reclaimed, when and after how many misses',
          all(w in body.decode('utf-8', 'replace')
              for w in ('reclaimed', 'turn 8', '12 missed', 'join again')),
          True)
    referee.update_state({turn_store.RECLAIMED_KEY: {}})
    referee.update_state({'civs': ['DemoPlayer', 'Neighbor', 'Third']})

    print('what a join request may not be')
    big = 'y' * (relay.MAX_JOIN_BYTES + 100)
    check('an oversized join request is refused',
          lodge(token_d, name='Newcomer2', build=big)[0], 413)
    check('one that is not JSON is refused',
          call('POST', '/join', token_d, b'not json at all')[0], 400)
    check('one that names nobody is refused', lodge(token_d, build='x')[0],
          400)
    check('one with no token at all is refused',
          call('POST', '/join', None, b'{"name": "Nobody"}')[0], 401)
    referee.update_state({'min_build': '0.9.0'})
    code, _h, body = lodge(token_d, name='Newcomer3', build='0.8.9')
    check('one from a build below the galaxy\'s min_build is refused',
          (code, '0.9.0' in json.loads(body)['error']), (426, True))
    check('as is one that names no build', lodge(token_d, name='Newcomer3')[0],
          426)
    check('a build at the minimum may ask',
          relay.turn_store.build_below_minimum('0.9', {'min_build': '0.9.0'}),
          False)
    check('and the relay and the launcher agree on the order',
          [relay.turn_store.build_below_minimum(b, {'min_build': '0.1.10'})
           for b in ('0.1.9+dev', '0.1.10', '0.2', 'x')],
          [True, False, False, True])
    referee.update_state({'min_build': None})
    check('and none of them changed what is waiting',
          [r['name'] for r in referee.join_requests()
           if r['key'] == uid_d], ['Newcomer2'])

    print('a refused player is told, which is where J3 stopped')
    referee.answer_join(uid_d, {'key': uid_d, 'name': 'Newcomer2',
                                'outcome': 'refused',
                                'reason': 'this galaxy had no room'})
    out = json.loads(call('GET', '/join', token_d)[2])
    check('the answer reaches the player through the same door',
          out['state'], 'answered')
    # A refused player is on no roster and cannot read the worker's note, so
    # the reason arrives here.
    check('and carries the reason rather than only the outcome',
          out['answer']['reason'], 'this galaxy had no room')
    check('the request is no longer waiting',
          [r['key'] for r in referee.join_requests()], [uid_c])
    check('and another caller cannot read that answer',
          call('GET', f'/join/{uid_d}/answer', token_a)[0], 403)

    print('a refused player who asks again is waiting, not refused')
    # Answering a request consumes it, so a waiting request is always newer
    # than any answer on file and is reported first.
    lodge(token_d, name='Newcomer3')
    out = json.loads(call('GET', '/join', token_d)[2])
    check('the second request is what the player reads back',
          (out['state'], (out.get('request') or {}).get('name')),
          ('waiting', 'Newcomer3'))
    check('while the first answer is still on file',
          referee.join_answer(uid_d)['reason'], 'this galaxy had no room')
    referee.answer_join(uid_d, {'key': uid_d, 'name': 'Newcomer3',
                                'outcome': 'refused',
                                'reason': 'this galaxy had no room'})
    check('and once that one is answered, the answer is what it reads',
          json.loads(call('GET', '/join', token_d)[2])['state'], 'answered')

    print('the record of who was seated stays behind the door')
    referee.update_state({turn_store.JOINED_KEY: {
        'Third': {'turn': 8, 'uid': uid_c, 'planet': 6, 'system': 'Tau Ceti'}}})
    # `joined` holds the uid of everyone ever seated, so `/state` leaves it out
    # along with `seats`.
    state = json.loads(call('GET', '/state', token_d)[2])
    check('the seated record is not in the state a player reads',
          turn_store.JOINED_KEY in state, False)
    check('and neither is the seat map', 'seats' in state, False)
    check('while the referee holding the galaxy still reads it',
          list(referee.state().get(turn_store.JOINED_KEY) or {}), ['Third'])

    print('a closed galaxy takes no more joins')
    referee.close('the beta ended')
    code, _h, body = lodge(token_d, name='Latecomer')
    # The relay reaches the store with admin credentials, so the closed check
    # must be on the relay's route.
    check('a join into a closed galaxy is refused', code, 409)
    check('and says the galaxy is closed',
          'closed' in json.loads(body)['error'], True)
    check('and nothing was lodged',
          [r['key'] for r in referee.join_requests()], [uid_c])
    referee.reopen()


def run_me(referee, galaxy, ids):
    """`/_me`, the account's own seats across every galaxy.

    A row names the caller's civ and nobody else's.
    """
    uid_a, token_a = ids['a']
    uid_b, token_b = ids['b']
    uid_c, token_c = ids['c']
    uid_d, token_d = ids['d']

    def mine(token):
        code, _h, body = relay.handle(
            'GET', '/_me', {'Authorization': f'Bearer {token}'}, b'')
        rows = json.loads(body).get('galaxies') if code == 200 else None
        return code, rows

    def row_for(rows, g):
        found = [r for r in rows or [] if r['id'] == g]
        return found[0] if found else None

    print('the account\'s own seats')
    check('no token is refused', relay.handle('GET', '/_me', {}, b'')[0], 401)
    code, rows = mine(token_a)
    check('a signed-in caller gets its seats', code, 200)
    row = row_for(rows, galaxy)
    check('the galaxy it sits in is listed', row is not None, True)
    check('with its own civ', row and row['civ'], 'DemoPlayer')
    check('and the turn the referee published',
          row and row['turn'], referee.state()['turn'])
    turn = referee.state()['turn']
    check('submitted says whether that civ\'s orders are in',
          row and row['submitted'],
          'DemoPlayer' in referee.submitted_civs(turn))
    check('a seat on the roster is not reclaimed',
          row and row['reclaimed'], False)
    text = json.dumps(rows)
    check('no uid appears in the answer',
          any(u in text for u in (uid_a, uid_b, uid_c, uid_d)), False)
    check('and no other civ', 'Neighbor' in text, False)
    check('the other seat sees its own civ',
          (row_for(mine(token_b)[1], galaxy) or {}).get('civ'), 'Neighbor')
    # `run` refused d's join, so it holds no seat.
    check('a caller with no seat there is not listed',
          row_for(mine(token_d)[1], galaxy), None)
    check('a POST is not a route', relay.handle(
        'POST', '/_me', {'Authorization': f'Bearer {token_a}'}, b'')[0], 404)
    check('and nothing under it is either', relay.handle(
        'GET', '/_me/device', {'Authorization': f'Bearer {token_a}'}, b'')[0],
        404)

    other = FirebaseTurnStore(PROJECT, f'{galaxy}_me', bucket=BUCKET)
    try:
        other.start(BLOB7, ['Kept'], turn_seconds=1800)
        other.doc.set({'seats': {uid_c: 'Gone'}}, merge=True)
        row = row_for(mine(token_c)[1], other.galaxy)
        check('a seat no longer on the roster is listed as reclaimed',
              (row or {}).get('reclaimed'), True)
        # a is seated in `galaxy`, not here.
        auth = {'Authorization': f'Bearer {token_a}'}
        here = other.current()[0]
        for civ in ('Kept', 'DemoPlayer'):
            got = [relay.handle(m, f'/{other.galaxy}/{p}', auth, b)[0]
                   for m, p, b in (
                       ('POST', f'submission/{here}/{civ}', b'x'),
                       ('GET', f'note/{here}/{civ}', b''),
                       ('GET', f'submission/{here}/{civ}', b''),
                       ('GET', f'archive/{here}', b''))]
            check(f'a seat in one galaxy reads and writes nothing as {civ} '
                  f'in another', [c for c in got if c < 400], [])
        # Every token here is a guest's, so the galaxy turns this one away.
        other.doc.set({relay.GUESTS_KEY: relay.GUESTS_REFUSE}, merge=True)
        check('a galaxy that refuses guests leaves a guest\'s seat out',
              row_for(mine(token_c)[1], other.galaxy), None)
    finally:
        other.delete_everything()


def ticket_url(call, token, turn, civ) -> str:
    """Where the upload ticket says a submission goes, as a launcher reads it.
    """
    ticket = json.loads(call('GET', f'/upload/submission/{turn}/{civ}',
                             token)[2])
    return ticket['url']


if __name__ == '__main__':
    sys.exit(main())
