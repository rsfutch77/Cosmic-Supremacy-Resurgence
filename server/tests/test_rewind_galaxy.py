"""
test_rewind_galaxy.py: a live galaxy put back to an earlier turn
================================================================
    python server\\tests\\test_rewind_galaxy.py

`fixtures/messages` m0 and m2 are one galaxy at turns 180 and 181. A galaxy is
played to 181, restored at 180 into a folder, and the copy put back over it.
The run uses a folder galaxy, and a Firebase one too when the emulators are up
(`FIRESTORE_EMULATOR_HOST` and `STORAGE_EMULATOR_HOST` set).
"""
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import canonical                                                # noqa: E402
import restore_galaxy                                           # noqa: E402
import rewind_galaxy                                            # noqa: E402
import save_parser as sp                                        # noqa: E402
import turn_store                                               # noqa: E402

FIX = os.path.join(HERE, 'fixtures', 'messages')
CIVS = ['GoodGuy', 'BadGuy']
PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def quiet(*_a, **_k):
    pass


def refused(name, fn):
    try:
        fn()
        check(f'{name} is refused', False, True)
    except SystemExit:
        check(f'{name} is refused', True, True)


def played(live, m0, m2):
    """`live` played to 181 with orders, notes and a scan on both turns."""
    live.start(m0, CIVS, turn_seconds=14400, turn=180)
    live.submit('GoodGuy', 180, m0)
    live.ask_scan('GoodGuy', 180, 0, [1])
    live.archive(180, {'turn': 180, 'published': 181})
    live.put_note('BadGuy', 180, ['a refused order'])
    live.publish(181, m2)
    live.submit('BadGuy', 181, m2)
    live.ask_scan('BadGuy', 181, 0, [2])
    live.update_state({turn_store.END_NOTICE_KEY: {'turn': 181, 'voted': 1,
                                                   'of': 2, 'at': 0}})


def run(label, open_live, work, m0, m2):
    print(f'\n{label}: played to 181, restored at 180')
    live = open_live('a')
    played(live, m0, m2)
    copy = turn_store.open_store(os.path.join(work, f'{label}-copy-a'))
    restore_galaxy.restore(live, copy, 180, log=quiet)

    refused(f'{label}: an open galaxy',
            lambda: rewind_galaxy.rewind(live, copy, log=quiet))
    live.close('the operator restores turn 180')

    said = rewind_galaxy.rewind(live, copy, dry_run=True, log=quiet)
    check(f'{label}: a dry run names the rewind', (said['from'], said['turn']),
          (181, 180))
    check(f'{label}: and writes nothing', live.state()['turn'], 181)

    t0 = time.time()
    said = rewind_galaxy.rewind(live, copy, aside='t1', log=quiet)
    state = live.state()
    check(f'{label}: the galaxy is at turn 180', state['turn'], 180)
    check(f'{label}: with the hash of turn 180', state['hash'],
          canonical.canonical_hash(m0))
    check(f'{label}: still closed', live.status(), turn_store.CLOSED)
    check(f'{label}: the deadline is a turn from now',
          abs(state['deadline'] - (t0 + 14400)) < 60, True)
    check(f'{label}: turn 181 is gone', live.has_turn(181), False)
    check(f'{label}: the archive from 180 on is gone',
          (live.archive_record(180), live.archive_record(181)), (None, None))
    check(f'{label}: the orders for 180 and 181 are gone',
          (live.submission('GoodGuy', 180), live.submission('BadGuy', 181),
           live.submitted_civs(180)), (None, None, []))
    check(f'{label}: the note for 180 is gone', live.note('BadGuy', 180), [])
    check(f'{label}: the scan from 180 stays and the one from 181 is gone',
          sorted(r['civ'] for r in live.scans_waiting()), ['GoodGuy'])
    check(f"{label}: the copy's views are served, the one without news too",
          [v for v in said['views'] if live.view_blob(v, 180) is None]
          + [turn_store.PUBLIC_VIEW not in said['views']], [False])
    check(f'{label}: each civ is served its own view of 180',
          all(live.view_blob(c, 180) == copy.view_blob(c, 180) for c in CIVS),
          True)
    check(f'{label}: the end-vote notice from 181 is dropped',
          turn_store.END_NOTICE_KEY in state, False)
    check(f'{label}: things were set aside, not deleted',
          all(said['moved'].get(k) for k in ('turns', 'archive',
                                             'submissions', 'scans')), True)

    said = rewind_galaxy.rewind(live, copy, aside='t2', log=quiet)
    check(f'{label}: a second run changes nothing',
          (live.state()['turn'], said['moved']), (180, {}))

    live.reopen()
    check(f'{label}: reopened, it takes orders for 180 again',
          bool(live.submit('BadGuy', 180, m0)), True)

    print(f'\n{label}: --keep-orders')
    live = open_live('b')
    played(live, m0, m2)
    copy = turn_store.open_store(os.path.join(work, f'{label}-copy-b'))
    restore_galaxy.restore(live, copy, 180, log=quiet)
    live.close('the operator restores turn 180')
    rewind_galaxy.rewind(live, copy, keep_orders=True, log=quiet)
    check(f'{label}: the orders for 180 stay',
          (live.submission('GoodGuy', 180) is not None,
           live.submitted_civs(180)), (True, ['GoodGuy']))
    check(f'{label}: the orders for 181 are gone',
          live.submission('BadGuy', 181), None)

    print(f'\n{label}: refusals')
    live = open_live('c')
    played(live, m0, m2)
    copy = turn_store.open_store(os.path.join(work, f'{label}-copy-c'))
    restore_galaxy.restore(live, copy, 180, log=quiet)
    live.close('the operator restores turn 180')
    live.update_state({turn_store.JOINED_KEY: {'BadGuy': {'turn': 181}}})
    refused(f'{label}: a civ that joined after the turn',
            lambda: rewind_galaxy.rewind(live, copy, log=quiet))
    live.update_state({turn_store.JOINED_KEY: {}, 'civs': CIVS + ['Third']})
    refused(f'{label}: a roster that changed since the copy',
            lambda: rewind_galaxy.rewind(live, copy, log=quiet))
    live.update_state({'civs': CIVS})
    other = turn_store.open_store(os.path.join(work, f'{label}-other'))
    other.start(m2, CIVS, turn_seconds=14400, turn=180)
    refused(f'{label}: a copy of another turn',
            lambda: rewind_galaxy.rewind(live, other, log=quiet))
    check(f'{label}: the refusals changed nothing', live.state()['turn'], 181)


def firebase_opener():
    if not (os.environ.get('FIRESTORE_EMULATOR_HOST')
            and os.environ.get('STORAGE_EMULATOR_HOST')):
        return None, []
    from google.cloud import storage
    import firebase_store
    try:
        storage.Client(project='demo-cs-rewind').create_bucket('demo-rewind')
    except Exception:                                       # noqa: BLE001
        pass
    made = []
    tag = f'rw{int(time.time())}'

    def open_live(name):
        s = firebase_store.FirebaseTurnStore('demo-cs-rewind', f'{tag}{name}',
                                             bucket='demo-rewind')
        made.append(s)
        return s
    return open_live, made


def main():
    m0, m2 = (sp.load_any(os.path.join(FIX, n + '.b64')) for n in ('m0', 'm2'))
    work = tempfile.mkdtemp()
    made = []
    try:
        run('folder', lambda n: turn_store.open_store(
            os.path.join(work, f'live-{n}')), work, m0, m2)
        open_fb, made = firebase_opener()
        if open_fb is None:
            print('\nfirebase: SKIPPED, the emulators are not up')
        else:
            run('firebase', open_fb, work, m0, m2)
    finally:
        for s in made:
            s.delete_everything()
        shutil.rmtree(work, ignore_errors=True)
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
