"""
test_penalty_tool.py: the operator records penalties and closes an account
===========================================================================
    python functions/emulators.py --only firestore,storage,auth

    set FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
    set STORAGE_EMULATOR_HOST=http://127.0.0.1:9199
    set FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099
    server\\.venv\\Scripts\\python.exe server\\tests\\test_penalty_tool.py

A player's penalty record is kept by sign-in, so one player in two galaxies
has one history. `close` disables the sign-in in the Auth emulator and
`reopen` enables it. The relay never reads the record (Multiplayer_Checklist
M21).
"""
import io
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (HERE, os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools'),
          os.path.join(ROOT, 'functions')):
    if d not in sys.path:
        sys.path.insert(0, d)

# Sets the relay's environment and imports it, so it comes first.
import test_relay_function as rf                                # noqa: E402

from firebase_store import FirebaseTurnStore                     # noqa: E402
import penalty_tool                                             # noqa: E402
import seat_tool                                                # noqa: E402

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def tool(*argv):
    """(exit code, printed text) from the command line entry."""
    out = io.StringIO()
    code = penalty_tool.main(list(argv), out=out)
    return code, out.getvalue()


def galaxy(name, civs, uid, civ):
    spec = f'firebase://{rf.PROJECT}/{name}?bucket={rf.BUCKET}'
    store = FirebaseTurnStore(rf.PROJECT, name, bucket=rf.BUCKET)
    store.start(rf.BLOB7, civs, turn_seconds=1800)
    store.doc.update({f'seats.{uid}': civ})
    return spec


def main():
    if not os.environ.get('FIRESTORE_EMULATOR_HOST'):
        print('SKIPPED: no FIRESTORE_EMULATOR_HOST. This run says nothing '
              'about penalties.')
        return 0

    stamp = int(time.time())
    uid, _token = rf.sign_up()
    one = galaxy(f'penalty_one_{stamp}', ['DemoPlayer', 'Neighbor'], uid,
                 'DemoPlayer')
    two = galaxy(f'penalty_two_{stamp}', ['Elsewhere', 'Other'], uid,
                 'Elsewhere')

    print('\nrecording')
    code, said = tool(one, 'history', 'DemoPlayer')
    check('a new player has no record', (code, 'no penalties on record' in said),
          (0, True))
    code, said = tool(one, 'add', 'DemoPlayer', 'warning', 'insults in messages')
    check('a warning is recorded', (code, 'warning: insults in messages' in said),
          (0, True))
    code, said = tool(two, 'add', 'Elsewhere', 'message-block', 'again')
    check('a block in another galaxy is recorded', code, 0)
    code, said = tool(two, 'history', 'Elsewhere')
    check('the history follows the sign-in across galaxies',
          ('DemoPlayer' in said and 'Elsewhere' in said, said.count('\n')),
          (True, 3))
    code, said = tool(one, 'add', 'Neighbor', 'warning', 'x')
    check('a civ nobody holds is refused', (code, 'no sign-in holds' in said),
          (2, True))
    code, said = tool(one, 'add', 'DemoPlayer', 'warning', '  ')
    check('a penalty with no reason is refused', code, 2)
    code, said = tool(one, 'add', 'Nobody', 'warning', 'x')
    check('a civ not on the roster is refused', code, 2)

    print('\nclosing an account')
    code, said = tool(one, 'close', 'DemoPlayer', 'threats after a warning')
    check('close is recorded', (code, 'account-closed' in said), (0, True))
    check('the sign-in is disabled in Auth',
          seat_tool.auth_user(rf.PROJECT, uid).get('disabled'), True)
    code, said = tool(one, 'reopen', 'DemoPlayer', 'appeal accepted')
    check('reopen is recorded', (code, 'account-reopened' in said), (0, True))
    check('the sign-in is enabled again',
          bool(seat_tool.auth_user(rf.PROJECT, uid).get('disabled')), False)

    print('\nnever served')
    with open(os.path.join(ROOT, 'functions', 'relay.py'),
              encoding='utf-8') as f:
        relay_src = f.read()
    check('the relay never names the penalty collection',
          penalty_tool.PENALTIES_SUFFIX in relay_src, False)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
