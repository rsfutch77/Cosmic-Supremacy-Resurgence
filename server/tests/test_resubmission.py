"""
test_resubmission.py: the last submission before the boundary is the one taken
==============================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_resubmission.py

A player may hand a turn back early and again before the deadline (Multiplayer
Checklist M5), and after it while the referee is down (M10). Each submission replaces the one before it in the store, the
referee reads the turn's submissions at the boundary, and the merge carries the
last one's orders and none of the first's.

The orders are the civ-trait confirm, which the merge carries from a
submission and which reads back exactly. Uses the tracked turn-0 fixture `t4f`,
where neither civ has confirmed. Nothing here launches a client.
"""
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'client', 'dev_tools'),
          os.path.join(ROOT, 'server', 'dev_tools'),
          os.path.join(ROOT, 'server')):
    if d not in sys.path:
        sys.path.insert(0, d)

import merge_orders as mo                                       # noqa: E402
import referee                                                  # noqa: E402
import save_parser as sp                                        # noqa: E402
from turn_store import TurnStore                                # noqa: E402

FIX = os.path.join(HERE, 'fixtures', 'tier4')
PASS, FAIL = [], []

ME, CIV = 'DemoPlayer', 190
FIRST = (4, 0, 28, 15, 0, 0, 0, 0, 0, 0)     # the trait confirm measured live
LAST = (0, 0, 0, 0, 0, 0, 0, 0, 0, 34)       # another the budget allows


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def quiet(*_args, **_kw):
    pass


def confirmed(served, traits):
    """A submission as the client writes one after the trait prompt's OK."""
    return mo.set_setup_flag(mo.set_traits(served, CIV, traits), CIV, 'civ')


def main():
    served = sp.load_any(os.path.join(FIX, 't4f.dat'))
    budget = mo.gset_value(served, 'civilization_changes')
    check('both trait choices are ones the dialog allows',
          (mo.traits_acceptable(FIRST, budget), mo.traits_acceptable(LAST, budget)),
          ((True, ''), (True, '')))

    root = tempfile.mkdtemp(prefix='resubmit_')
    try:
        store = TurnStore(os.path.join(root, 'g'))
        turn = store.start(served, [ME, 'BadGuy'], turn_seconds=14400)
        _now, deadline = store.current()

        print('a turn handed back early, then again before the deadline')
        store.submit(ME, turn, confirmed(served, FIRST))
        check('the early submission is held', store.has_submitted(ME, turn), True)
        store.submit(ME, turn, confirmed(served, LAST))
        check('the deadline has not moved', store.current(), (turn, deadline))
        check('the second replaces the first', store.submission(ME, turn),
              confirmed(served, LAST))
        check('and it is the only one held for this player',
              store.submitted_civs(turn), [ME])

        print('the referee takes the last one at the boundary')
        read = referee.read_submissions(store, turn, store.civs(), log=quiet)
        check('the boundary reads one submission, the last',
              (list(read), read.get(ME) == confirmed(served, LAST)), ([ME], True))
        notes = {}
        out = mo.merge(store.turn_blob(turn), list(read.items()), log=quiet,
                       notes=notes)
        check('nothing is refused', notes.get(ME, []), [])
        check('the merged turn carries the last orders', mo.traits_of(out, CIV), LAST)
        check('    and none of the first', mo.traits_of(out, CIV) != FIRST, True)

        print('a turn handed in while the referee is down past the deadline (M10)')
        late = TurnStore(os.path.join(root, 'late'))
        turn = late.start(served, [ME, 'BadGuy'], turn_seconds=14400)
        late.update_state({'deadline': time.time() - 3600})
        check('the turn is an hour overdue', late.seconds_left() < 0, True)
        late.submit(ME, turn, confirmed(served, LAST))
        check('the store still takes the orders', late.has_submitted(ME, turn),
              True)
        read = referee.read_submissions(late, turn, late.civs(), log=quiet)
        check('the referee, back, reads them at the boundary it closes',
              read.get(ME) == confirmed(served, LAST), True)
        out = mo.merge(late.turn_blob(turn), list(read.items()), log=quiet)
        check('and the merged turn carries them', mo.traits_of(out, CIV), LAST)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
