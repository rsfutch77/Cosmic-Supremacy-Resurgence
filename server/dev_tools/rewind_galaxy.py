"""
rewind_galaxy.py: a live galaxy put back to an earlier turn
==========================================================
    python server/dev_tools/rewind_galaxy.py firebase://cs-resurgence/sandbox ../restore/sandbox --dry-run
    python server/dev_tools/rewind_galaxy.py LIVE COPY [--keep-orders]

`COPY` is what `restore_galaxy.py` wrote from `LIVE` and the operator checked.
Its turn N becomes the live galaxy's current turn again, with the copy's views
and a fresh deadline. The turns after N, the archive records and notes from N
on, and the orders players sent for N and later are set aside under the
galaxy's `rewound/<stamp>/`, not deleted. `--keep-orders` keeps the orders
sent for N, so the referee closes N again on the same orders; without it,
players play N again.

The live galaxy must be closed (`galaxy_tool.py close`), so neither the referee
nor the relay touches it while this runs. It stays closed; `galaxy_tool.py
reopen` opens it, and the deadline counts from this run. Refused when the copy
is not of this galaxy's turn N, when the rosters differ, or when a civ joined
or was taken back after N. Running it again finishes an interrupted run.
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
for d in (SERVER, HERE):
    if d not in sys.path:
        sys.path.insert(0, d)

import turn_store                                               # noqa: E402


def problems(live, copy) -> list:
    """Why `copy` cannot be put back over `live`, or []."""
    import canonical
    import inject_civ as icv
    state, held = live.state(), copy.state()
    turn = int(held['turn'])
    out = []
    if turn_store.status_of(state) != turn_store.CLOSED:
        out.append('the live galaxy is open; close it with galaxy_tool.py '
                   'first')
    if turn > int(state['turn']):
        out.append(f'the copy is at turn {turn}, after the live galaxy\'s '
                   f'{state["turn"]}')
    elif not live.has_turn(turn):
        out.append(f'the live galaxy has no turn {turn}')
    elif (canonical.canonical_hash(live.turn_blob(turn))
          != canonical.canonical_hash(copy.turn_blob(turn))):
        out.append(f'the copy\'s turn {turn} is not the live galaxy\'s turn '
                   f'{turn}; restore it from this galaxy again')
    if list(state.get('civs') or []) != list(held.get('civs') or []):
        out.append('the rosters differ; restore the copy again')
    owners = {o['name'] for o in icv.owner_records(copy.turn_blob(turn))}
    for civ in state.get('civs') or []:
        if civ not in owners:
            out.append(f'{civ} is on the roster but not in turn {turn}')
    for key, what in ((turn_store.JOINED_KEY, 'joined'),
                      (turn_store.RECLAIMED_KEY, 'was taken back')):
        for civ, rec in sorted((state.get(key) or {}).items()):
            if isinstance(rec, dict) and int(rec.get('turn') or 0) > turn:
                out.append(f'{civ} {what} at turn {rec["turn"]}, after {turn}')
    return out


def rewind(live, copy, keep_orders=False, dry_run=False, aside=None,
           log=print) -> dict:
    """Put `copy`'s turn back over `live`, and say what happened."""
    found = problems(live, copy)
    if found:
        raise SystemExit('not rewound:\n  ' + '\n  '.join(found))
    turn = int(copy.state()['turn'])
    was = int(live.state()['turn'])
    named = (copy.state().get(turn_store.VIEWS_KEY) or {}).get(str(turn)) or []
    views = {civ: copy.view_blob(civ, turn) for civ in named}
    missing = sorted(c for c, v in views.items() if v is None)
    if missing:
        raise SystemExit(f'not rewound: the copy names views it does not hold '
                         f'({", ".join(missing)})')
    orders = 'kept' if keep_orders else 'set aside'
    done = {'from': was, 'turn': turn, 'views': sorted(views),
            'keep_orders': keep_orders}
    if dry_run:
        log(f'would put {live!r} back from turn {was} to {turn}: '
            f'{was - turn} later turn(s) set aside, the orders for {turn} '
            f'{orders}, {len(views)} views')
        return done
    aside = aside or time.strftime('%Y%m%d-%H%M%S')
    done['moved'] = live.rewind(turn, views, keep_orders=keep_orders,
                                aside=aside)
    state = live.state()
    done['aside'] = f'{turn_store.REWOUND_DIR}/{aside}'
    log(f'{live!r} is at turn {state["turn"]}, {turn_store.status_of(state)}, '
        f'deadline {time.strftime("%Y-%m-%d %H:%M", time.localtime(state["deadline"]))} '
        f'local time')
    log(f'  set aside under {done["aside"]}: '
        + (', '.join(f'{n} {k}' for k, n in sorted(done['moved'].items()))
           or 'nothing'))
    log(f'  the orders for turn {turn} were {orders}; reopen the galaxy with '
        f'galaxy_tool.py reopen')
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('live', help='the live galaxy, closed')
    ap.add_argument('copy', help='the checked copy restore_galaxy.py wrote')
    ap.add_argument('--keep-orders', action='store_true',
                    help='keep the orders sent for the copy\'s turn')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args(argv)
    rewind(turn_store.open_store(a.live), turn_store.open_store(a.copy),
           keep_orders=a.keep_orders, dry_run=a.dry_run)
    return 0


if __name__ == '__main__':
    sys.exit(main())
