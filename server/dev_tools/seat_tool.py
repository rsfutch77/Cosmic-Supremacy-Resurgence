"""
seat_tool.py: the operator's hand on a galaxy's seat map
    python seat_tool.py firebase://cs-resurgence/sandbox list
    python seat_tool.py firebase://cs-resurgence/sandbox candidates
    python seat_tool.py firebase://cs-resurgence/sandbox candidates --code Ab3dE9xQ
    python seat_tool.py firebase://cs-resurgence/sandbox rebind DemoPlayer <uid>
    python seat_tool.py firebase://cs-resurgence/sandbox rebind DemoPlayer <uid> --dry-run
    python seat_tool.py firebase://cs-resurgence/sandbox bind Newcomer <uid>
    python seat_tool.py firebase://cs-resurgence/sandbox guests refuse
    python seat_tool.py firebase://cs-resurgence/sandbox guests allow

A seat is a `seats` entry on the galaxy document, `{uid: civ}`; the relay lets
a Firebase uid act as a civ only when that entry says so. The uid is per data
directory, so a reinstall or a second copy arrives with a uid that holds
nothing. `rebind` moves the seat to the new uid, in one transaction. Runs with
the operator's administrator credentials, never through the relay.

`candidates` lists every sign-in holding no seat in this galaxy, most recently
active first; a launcher refreshes its token on start and hourly. Sign-ins
seated in another galaxy are marked. `--code` narrows the listing to uids
starting with the player code the launcher shows (the first eight characters of
its uid, case-sensitive). The code names a sign-in and is not a credential.

What it refuses
---------------
  * a civ that is not on the roster, which includes one that was reclaimed
  * a civ that no uid holds, because there is no seat to move
  * a target uid that already holds a different seat in this galaxy
  * a target uid that is not a well-formed Firebase uid
  * a target uid that Firebase Auth does not know, since a typo would lock the
    player out a second time (`--no-auth-check` skips this)
  * a `rebind` to a guest, or to an account whose email is not verified, since
    a seat moves only to a verified account (`--any-sign-in` allows it)

The evidence the operator asks for before a rebind is in docs/Runbook.md.

A target that already holds this very civ changes nothing and says so.

`bind` is the same write for a civ that no uid holds, and refuses a held one:
for a civ left unseated by an interrupted join, a civ seeded by hand, or a
joiner already playing another civ. `joined` names the uid that asked.

The last move of each seat is kept under `seats_rebound`, which is outside the
store's state allowlist and never served to a player.

`guests refuse` sets `guests: refuse` on the galaxy document, and the relay
then answers a guest's every request about this galaxy with "log in to play".
It is refused while any seat's holder last wrote as a guest or has not written
since the relay began recording `seat_providers`, unless `--anyway`. `guests
allow` removes the field.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
for _d in (SERVER, HERE):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import firebase_store                                           # noqa: E402

REBOUND_KEY = 'seats_rebound'   # galaxy document field holding each seat's last move
PROVIDERS_KEY = 'seat_providers'    # uid -> sign_in_provider, written by the relay
GUESTS_KEY = 'guests'           # 'refuse' and the relay turns guests away
GUEST = 'anonymous'

# A uid becomes part of a Firestore field path, so it must be plain letters and
# digits; a dot or slash would write outside `seats`.
UID_RE = re.compile(r'^[A-Za-z0-9]{1,128}$')

IDENTITY_TOOLKIT = 'https://identitytoolkit.googleapis.com'
ADMIN_SCOPE = 'https://www.googleapis.com/auth/cloud-platform'


class SeatRefused(Exception):
    """An operator request this tool declined, with the reason as its text."""


def open_galaxy(spec: str):
    store = firebase_store.open_firebase_store(spec)
    if not store.galaxy:
        raise SeatRefused(f'{spec} names no galaxy')
    return store


def galaxy_doc(store) -> dict:
    snap = store.doc.get()
    if not snap.exists:
        raise SeatRefused(f'there is no galaxy {store.galaxy} in '
                          f'{store.project}')
    return snap.to_dict() or {}


def seats(doc: dict) -> dict:
    """`{uid: civ}` as the relay reads it."""
    return dict(doc.get('seats') or {})


def holder_of(doc: dict, civ: str):
    """The uid that holds `civ`, or None."""
    for uid, held in seats(doc).items():
        if held == civ:
            return uid
    return None


def check_rebind(doc: dict, galaxy: str, civ: str, new_uid: str,
                 bind: bool = False):
    """The uid the seat moves from, or SeatRefused. Shared by the transaction
    and a dry run.

    With `bind`, the civ must be one nobody holds and the answer is None.
    """
    if not UID_RE.match(new_uid or ''):
        raise SeatRefused(f'{new_uid!r} is not a Firebase uid')
    roster = [str(c) for c in (doc.get('civs') or [])]
    if civ not in roster:
        near = next((c for c in roster if c.lower() == civ.lower()), None)
        hint = f'; the roster has {near}' if near else ''
        raise SeatRefused(f'{civ} is not a civ in {galaxy}{hint}')
    old = holder_of(doc, civ)
    if old is None and not bind:
        raise SeatRefused(f'no sign-in holds {civ} in {galaxy}, so there is '
                          f'no seat to move; `bind` seats a civ nobody holds')
    if old is not None and bind and old != new_uid:
        raise SeatRefused(f'{civ} in {galaxy} is held by {old}; `rebind` '
                          f'moves a held seat')
    other = seats(doc).get(new_uid)
    if other is not None and other != civ:
        raise SeatRefused(f'{new_uid} already plays {other} in {galaxy}; a '
                          f'sign-in holds one seat')
    return old


def rebind(store, civ: str, new_uid: str, dry_run: bool = False,
           bind: bool = False) -> dict:
    """Move `civ`'s seat to `new_uid`, or with `bind` seat a civ nobody holds.
    Returns what was done.

    Transactional, so a concurrent first-use claim cannot leave the civ held
    twice or the target holding two seats.
    """
    def done(old, dry):
        return {'civ': civ, 'from': old, 'to': new_uid,
                'changed': old != new_uid, 'dry_run': dry}

    if dry_run:
        doc = galaxy_doc(store)
        return done(check_rebind(doc, store.galaxy, civ, new_uid, bind), True)

    from google.cloud import firestore
    from google.cloud.firestore_v1.field_path import FieldPath

    @firestore.transactional
    def _move(tx, ref):
        snap = ref.get(transaction=tx)
        if not snap.exists:
            raise SeatRefused(f'there is no galaxy {store.galaxy} in '
                              f'{store.project}')
        old = check_rebind(snap.to_dict() or {}, store.galaxy, civ, new_uid,
                           bind)
        if old == new_uid:
            return old
        # A civ name may hold a dot, so its path is quoted. A uid is plain.
        fields = {f'seats.{new_uid}': civ,
                  FieldPath(REBOUND_KEY, civ).to_api_repr():
                      {'from': old, 'to': new_uid, 'at': time.time()}}
        if old is not None:
            fields[f'seats.{old}'] = firestore.DELETE_FIELD
        tx.update(ref, fields)
        return old

    return done(_move(store.fs.transaction(), store.doc), False)


def _auth_base(project: str):
    """(url prefix, headers) for the Identity Toolkit admin API.

    The Auth emulator accepts `Bearer owner` as an administrator. Against the
    real service the request carries the operator's default credentials, with
    the galaxy's project as quota project.
    """
    emu = os.environ.get('FIREBASE_AUTH_EMULATOR_HOST')
    if emu:
        return (f'http://{emu}/identitytoolkit.googleapis.com/v1/projects/'
                f'{project}', {'Authorization': 'Bearer owner'})
    import google.auth
    import google.auth.transport.requests
    creds, _ = google.auth.default(scopes=[ADMIN_SCOPE])
    if hasattr(creds, 'with_quota_project'):
        creds = creds.with_quota_project(project)
    creds.refresh(google.auth.transport.requests.Request())
    headers = {'Authorization': f'Bearer {creds.token}',
               'x-goog-user-project': project}
    return f'{IDENTITY_TOOLKIT}/v1/projects/{project}', headers


def _auth_call(project: str, path: str, body: dict = None) -> dict:
    base, headers = _auth_base(project)
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers = dict(headers, **{'Content-Type': 'application/json'})
    req = urllib.request.Request(f'{base}/{path}', data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b'{}')


def auth_user(project: str, uid: str):
    """What Firebase Auth holds for one uid, or None when it holds nothing."""
    out = _auth_call(project, 'accounts:lookup', {'localId': [uid]})
    users = out.get('users') or []
    return users[0] if users else None


def account_problem(user: dict) -> str:
    """Why a Firebase Auth user is not a verified account, or ''."""
    if not (user or {}).get('providerUserInfo'):
        return 'a guest sign-in'
    if not user.get('emailVerified'):
        return 'an account whose email is not verified'
    return ''


def auth_users(project: str, limit: int = 5000) -> list:
    """Every Firebase Auth user in the project, up to `limit`."""
    users, token = [], None
    while len(users) < limit:
        q = {'maxResults': min(1000, limit - len(users))}
        if token:
            q['nextPageToken'] = token
        out = _auth_call(project, 'accounts:batchGet?' +
                         urllib.parse.urlencode(q))
        users.extend(out.get('users') or [])
        token = out.get('nextPageToken')
        if not token or not out.get('users'):
            break
    return users


def _epoch(value):
    """An Auth timestamp as epoch seconds. `createdAt` and `lastLoginAt` are
    milliseconds in a string; `lastRefreshAt` is an RFC 3339 time."""
    if value in (None, ''):
        return None
    try:
        return int(value) / 1000.0
    except (TypeError, ValueError):
        pass
    try:
        return datetime.datetime.fromisoformat(
            str(value).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def seated_elsewhere(store) -> dict:
    """`{uid: [(galaxy, civ), ...]}` across every other galaxy in the project."""
    out = {}
    for snap in store.fs.collection(store.prefix).stream():
        if snap.id == store.galaxy:
            continue
        for uid, civ in ((snap.to_dict() or {}).get('seats') or {}).items():
            out.setdefault(uid, []).append((snap.id, civ))
    return out


def candidates(store, users: list = None, elsewhere: dict = None) -> list:
    """Sign-ins holding no seat in this galaxy, most recently active first.

    Each row is `{uid, created, last_active, elsewhere}`, times as epoch
    seconds. `last_active` is the later of the last sign-in and the last token
    refresh.
    """
    doc = galaxy_doc(store)
    held = seats(doc)
    users = auth_users(store.project) if users is None else users
    elsewhere = seated_elsewhere(store) if elsewhere is None else elsewhere
    rows = []
    for u in users:
        uid = u.get('localId')
        if not uid or uid in held:
            continue
        times = [t for t in (_epoch(u.get('lastLoginAt')),
                             _epoch(u.get('lastRefreshAt'))) if t]
        rows.append({'uid': uid, 'created': _epoch(u.get('createdAt')),
                     'last_active': max(times) if times else None,
                     'elsewhere': elsewhere.get(uid, [])})
    rows.sort(key=lambda r: r['last_active'] or 0, reverse=True)
    return rows


def _when(epoch) -> str:
    if not epoch:
        return '-'
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(epoch))


def cmd_list(store, out) -> int:
    doc = galaxy_doc(store)
    held = seats(doc)
    by_civ = {civ: uid for uid, civ in held.items()}
    moved = doc.get(REBOUND_KEY) or {}
    providers = doc.get(PROVIDERS_KEY) or {}
    print(f'{store.galaxy}: seat_claim {doc.get("seat_claim") or "off"}, '
          f'guests {doc.get(GUESTS_KEY) or "allowed"}', file=out)
    for civ in [str(c) for c in (doc.get('civs') or [])]:
        uid = by_civ.pop(civ, None)
        line = f'  {civ:<16} {uid or "(no seat)"}'
        if uid:
            line += f'  {providers.get(uid) or "sign-in not seen yet"}'
        if civ in moved:
            line += (f'  rebound {_when(moved[civ].get("at"))} from '
                     f'{moved[civ].get("from")}')
        print(line, file=out)
    for civ, uid in sorted(by_civ.items()):
        print(f'  {civ:<16} {uid}  (not on the roster)', file=out)
    return 0


def by_code(rows: list, code: str) -> list:
    """The rows whose uid starts with a player code. Case-sensitive, as a
    uid is."""
    return [r for r in rows if r['uid'].startswith(code)]


def cmd_candidates(store, out, limit: int, code: str = None) -> int:
    if code is not None and not UID_RE.match(code):
        raise SeatRefused(f'{code!r} is not a player code; a code is the '
                          f'first characters of a uid, letters and digits')
    rows = candidates(store)
    if code is not None:
        return _by_code(store, out, rows, code)
    print(f'sign-ins holding no seat in {store.galaxy}, most recently active '
          f'first:', file=out)
    if not rows:
        print('  none', file=out)
    for r in rows[:limit]:
        print(_row_line(r), file=out)
    if len(rows) > limit:
        print(f'  ... and {len(rows) - limit} more', file=out)
    return 0


def _row_line(r) -> str:
    also = ', '.join(f'{c} in {g}' for g, c in r['elsewhere'])
    return (f'  {r["uid"]}  created {_when(r["created"])}  last active '
            f'{_when(r["last_active"])}' + (f'  plays {also}' if also else ''))


def _by_code(store, out, rows, code) -> int:
    """`candidates --code`: the sign-in a player's player code names.

    Exit status 0 for exactly one match and 1 for none or several.
    """
    found = by_code(rows, code)
    if len(found) == 1:
        print(f'the sign-in with player code {code}, holding no seat in '
              f'{store.galaxy}:', file=out)
        print(_row_line(found[0]), file=out)
        return 0
    if not found:
        held = [(u, c) for u, c in seats(galaxy_doc(store)).items()
                if u.startswith(code)]
        if held:
            print(f'no unseated sign-in has player code {code}; the '
                  f'sign-in with that code already holds '
                  f'{", ".join(c for _u, c in held)} in {store.galaxy}',
                  file=out)
        else:
            print(f'no sign-in has player code {code}. Codes are '
                  f'case-sensitive; check it with the player, and that their '
                  f'launcher has been started since it was shown.', file=out)
        return 1
    print(f'{len(found)} unseated sign-ins have a uid starting {code}, so '
          f'the code does not say which; ask the player for more of it, or '
          f'match by when they were last active:', file=out)
    for r in found:
        print(_row_line(r), file=out)
    return 1


def cmd_rebind(store, out, civ, uid, dry_run, auth_check,
               bind=False, any_sign_in=False) -> int:
    if auth_check and UID_RE.match(uid or ''):
        user = auth_user(store.project, uid)
        if user is None:
            raise SeatRefused(f'Firebase Auth in {store.project} has no user '
                              f'{uid}; check the uid, or pass --no-auth-check')
        problem = '' if bind or any_sign_in else account_problem(user)
        if problem:
            raise SeatRefused(f'{uid} is {problem}, and a seat moves only to a '
                              f'verified account; pass --any-sign-in to move '
                              f'it anyway')
    done = rebind(store, civ, uid, dry_run=dry_run, bind=bind)
    was = done['from'] or 'nobody'
    if not done['changed']:
        print(f'{uid} already holds {civ} in {store.galaxy}; nothing changed',
              file=out)
    elif dry_run:
        print(f'would move {civ} in {store.galaxy} from {was} to {uid}; '
              f'nothing written', file=out)
    elif done['from'] is None:
        print(f'seated {civ} in {store.galaxy} on {uid}, which held no seat '
              f'here before.', file=out)
    else:
        print(f'moved {civ} in {store.galaxy} from {was} to {uid}. '
              f'{was} now holds no seat here.', file=out)
    return 0


def still_guests(doc: dict) -> list:
    """(civ, why) for each seat that may still be a guest: one whose holder
    last wrote as a guest, or has not written since sign-ins were recorded."""
    providers = doc.get(PROVIDERS_KEY) or {}
    out = []
    for uid, civ in sorted(seats(doc).items(), key=lambda s: s[1]):
        provider = providers.get(uid)
        if provider == GUEST:
            out.append((civ, 'plays as a guest'))
        elif not provider:
            out.append((civ, 'has not written since sign-ins were recorded'))
    return out


def cmd_guests(store, out, setting: str, anyway: bool) -> int:
    """Turn guests away from this galaxy, or let them back."""
    doc = galaxy_doc(store)
    if setting == 'refuse' and not anyway:
        left = still_guests(doc)
        if left:
            print(f'not refusing guests in {store.galaxy}; these seats may '
                  f'still be guests, and would be locked out:', file=out)
            for civ, why in left:
                print(f'  {civ:<16} {why}', file=out)
            print('pass --anyway to refuse them regardless', file=out)
            return 1
    from google.cloud import firestore
    store.doc.update({GUESTS_KEY: 'refuse' if setting == 'refuse'
                      else firestore.DELETE_FIELD})
    print(f'guests {"refused" if setting == "refuse" else "allowed"} in '
          f'{store.galaxy}', file=out)
    return 0


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('galaxy', help='firebase://project/galaxy')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list', help='every civ on the roster and its uid')
    c = sub.add_parser('candidates',
                       help='sign-ins with no seat here, newest activity first')
    c.add_argument('--limit', type=int, default=20)
    c.add_argument('--code', help='only the sign-in whose uid starts with '
                                  'this player code, as the launcher shows '
                                  'it')
    for name, what in (('rebind', 'move a held seat to another uid'),
                       ('bind', 'seat a civ nobody holds on a uid')):
        r = sub.add_parser(name, help=what)
        r.add_argument('civ')
        r.add_argument('uid')
        r.add_argument('--dry-run', action='store_true')
        r.add_argument('--no-auth-check', action='store_true',
                       help='skip checking the uid exists in Firebase Auth')
        r.add_argument('--any-sign-in', action='store_true',
                       help='rebind to a guest or an unverified account')
    g = sub.add_parser('guests', help='refuse guests here, or allow them')
    g.add_argument('setting', choices=['refuse', 'allow'])
    g.add_argument('--anyway', action='store_true',
                   help='refuse even while a seat may still be a guest')
    args = ap.parse_args(argv)
    try:
        store = open_galaxy(args.galaxy)
        if args.cmd == 'list':
            return cmd_list(store, out)
        if args.cmd == 'guests':
            return cmd_guests(store, out, args.setting, args.anyway)
        if args.cmd == 'candidates':
            return cmd_candidates(store, out, args.limit, code=args.code)
        return cmd_rebind(store, out, args.civ, args.uid, args.dry_run,
                          not args.no_auth_check, bind=args.cmd == 'bind',
                          any_sign_in=args.any_sign_in)
    except (SeatRefused, ValueError) as exc:
        print(f'refused: {exc}', file=out)
        return 2


if __name__ == '__main__':
    sys.exit(main())
