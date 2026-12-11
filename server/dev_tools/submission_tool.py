"""
submission_tool.py: the operator holds a submission out of the current turn
===========================================================================
    python submission_tool.py firebase://cs-resurgence/galaxy-one list
    python submission_tool.py firebase://cs-resurgence/galaxy-one save Duke duke.b64
    python submission_tool.py firebase://cs-resurgence/galaxy-one hold Duke
    python submission_tool.py firebase://cs-resurgence/galaxy-one release Duke

For a turn the referee cannot process: the worker retries it and emails a
`referee-repeat` alert, and the galaxy waits. `list` names who submitted the
current turn and who is held. `save` keeps a civ's submission on disk for
diagnosis. `hold` makes the referee leave that civ's submission out of the
current turn on its next try; the player is told in their note
(`referee.HELD_NOTE`) and the archive records it as dropped. `release` takes a
hold back before the turn closes. The submission itself is not deleted.

The holds are the galaxy state's `held_submissions`, never served to a player.
See `docs/Runbook.md`, "A turn that will not process".
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
for _d in (SERVER, HERE):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import turn_store                                               # noqa: E402

KEY = turn_store.HELD_KEY


class SubmissionRefused(Exception):
    """An operator request this tool declined, with the reason as its text."""


def held(store) -> tuple:
    """(current turn, the civs held out of it)."""
    turn, _deadline = store.current()
    return turn, turn_store.held_civs(store.state(), turn)


def submitted(store) -> list:
    turn, _deadline = store.current()
    return sorted(c for c in store.civs()
                  if store.submission(c, turn) is not None)


def _write(store, turn: int, civs: list) -> list:
    # Only the current turn is kept; a hold on a turn that closed is spent.
    store.update_state({KEY: {str(turn): sorted(civs)} if civs else {}})
    return held(store)[1]


def hold(store, civ: str) -> list:
    turn, now = held(store)
    if civ not in store.civs():
        raise SubmissionRefused(f'{civ} is not on the roster')
    if civ in now:
        raise SubmissionRefused(f'{civ} is already held out of turn {turn}')
    if store.submission(civ, turn) is None:
        raise SubmissionRefused(f'{civ} has not submitted turn {turn}')
    return _write(store, turn, now + [civ])


def release(store, civ: str) -> list:
    turn, now = held(store)
    if civ not in now:
        raise SubmissionRefused(f'{civ} is not held out of turn {turn}')
    return _write(store, turn, [c for c in now if c != civ])


def save(store, civ: str, path: str) -> int:
    turn, _deadline = store.current()
    blob = store.submission(civ, turn)
    if blob is None:
        raise SubmissionRefused(f'{civ} has not submitted turn {turn}')
    with open(path, 'wb') as f:
        f.write(blob)
    return len(blob)


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('galaxy', help='firebase://project/galaxy, or a directory')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list', help='who submitted the current turn, who is held')
    p = sub.add_parser('save', help='write a civ\'s submission to a file')
    p.add_argument('civ')
    p.add_argument('path')
    p = sub.add_parser('hold', help='leave a civ\'s submission out of the '
                                    'current turn')
    p.add_argument('civ')
    p = sub.add_parser('release', help='take a hold back')
    p.add_argument('civ')
    args = ap.parse_args(argv)
    store = turn_store.open_store(args.galaxy)
    try:
        if args.cmd == 'save':
            n = save(store, args.civ, args.path)
            print(f'  wrote {n:,} bytes to {args.path}', file=out)
            return 0
        if args.cmd == 'hold':
            hold(store, args.civ)
        elif args.cmd == 'release':
            release(store, args.civ)
    except SubmissionRefused as exc:
        print(f'refused: {exc}', file=sys.stderr)
        return 2
    turn, now = held(store)
    print(f'  turn {turn}: submitted {", ".join(submitted(store)) or "none"}',
          file=out)
    print(f'  held out: {", ".join(now) or "none"}', file=out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
