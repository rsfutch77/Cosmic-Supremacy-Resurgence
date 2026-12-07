"""
penalty_tool.py: the operator records a penalty, reads a player's history,
and closes or reopens an account
    python penalty_tool.py firebase://cs-resurgence/galaxy-one add Duke warning "insults in messages"
    python penalty_tool.py firebase://cs-resurgence/galaxy-one history Duke
    python penalty_tool.py firebase://cs-resurgence/galaxy-one close Duke "repeated threats after a warning"
    python penalty_tool.py firebase://cs-resurgence/galaxy-one reopen Duke "appeal accepted"

Penalties are an admin's judgment, fitted to the offence (the community
guidelines page says so). The record is kept by sign-in, not by civ, so it
follows a player from galaxy to galaxy: `<prefix>_penalties/<uid>` holds
`{entries: [{at, galaxy, civ, kind, reason}]}`. Nothing in the relay reads
that collection, and players have no direct Firestore access, so it is never
served.

`close` disables the sign-in in Firebase Auth, so the launcher can no longer
renew its token, and records it; `reopen` undoes that. The other penalties are
carried out with their own tools and only recorded here: a mute with
`block_tool.py mute`, a removed message or a reset civilization name with
`moderation_tool.py`, a removed empire with the abandonment tools.
"""
from __future__ import annotations

import argparse
import datetime
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
for _d in (SERVER, HERE):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import seat_tool                                                # noqa: E402

PENALTIES_SUFFIX = '_penalties'     # <prefix>_penalties/<uid>: {entries}
KINDS = ('warning', 'message-block', 'message-removed', 'name-reset',
         'empire-removed', 'account-closed', 'account-reopened', 'note')


class PenaltyRefused(Exception):
    """An operator request this tool declined, with the reason as its text."""


def penalty_doc(store, uid: str):
    return store.fs.collection(store.prefix + PENALTIES_SUFFIX).document(uid)


def uid_of(store, civ: str) -> str:
    """The sign-in that holds `civ` in this galaxy."""
    doc = seat_tool.galaxy_doc(store)
    if civ not in [str(c) for c in (doc.get('civs') or [])]:
        raise PenaltyRefused(f'{civ} is not a civ in {store.galaxy}')
    uid = seat_tool.holder_of(doc, civ)
    if uid is None:
        raise PenaltyRefused(f'no sign-in holds {civ} in {store.galaxy}')
    return uid


def entry(store, civ: str, kind: str, reason: str, at: float = None) -> dict:
    if kind not in KINDS:
        raise PenaltyRefused(f'{kind!r} is not one of {", ".join(KINDS)}')
    if not (reason or '').strip():
        raise PenaltyRefused('give the reason, as the player will be told it')
    return {'at': time.time() if at is None else at, 'galaxy': store.galaxy,
            'civ': civ, 'kind': kind, 'reason': reason.strip()}


def add(store, uid: str, item: dict) -> None:
    from google.cloud import firestore
    penalty_doc(store, uid).set({'entries': firestore.ArrayUnion([item])},
                                merge=True)


def history(store, uid: str) -> list:
    snap = penalty_doc(store, uid).get()
    got = (snap.to_dict() or {}).get('entries') if snap.exists else None
    return sorted(got or [], key=lambda e: e.get('at') or 0)


def set_disabled(store, uid: str, disabled: bool) -> None:
    seat_tool._auth_call(store.project, 'accounts:update',
                         {'localId': uid, 'disableUser': disabled})


def _when(epoch) -> str:
    return datetime.datetime.fromtimestamp(
        float(epoch or 0), datetime.timezone.utc).strftime('%Y-%m-%d %H:%M')


def show(uid: str, items: list, out) -> None:
    print(f'  sign-in {uid}', file=out)
    if not items:
        print('  no penalties on record', file=out)
    for e in items:
        print(f'  {_when(e.get("at"))}  {e.get("galaxy")}/{e.get("civ")}  '
              f'{e.get("kind")}: {e.get("reason")}', file=out)


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('galaxy', help='firebase://project/galaxy')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('add', help='record a penalty')
    p.add_argument('civ')
    p.add_argument('kind', choices=KINDS)
    p.add_argument('reason')
    p = sub.add_parser('history', help='every penalty on the civ\'s sign-in, '
                                       'in any galaxy')
    p.add_argument('civ')
    for name, what in (('close', 'disable the sign-in and record it'),
                       ('reopen', 'enable the sign-in and record it')):
        p = sub.add_parser(name, help=what)
        p.add_argument('civ')
        p.add_argument('reason')
    args = ap.parse_args(argv)
    try:
        store = seat_tool.open_galaxy(args.galaxy)
        uid = uid_of(store, args.civ)
        if args.cmd == 'add':
            add(store, uid, entry(store, args.civ, args.kind, args.reason))
        elif args.cmd in ('close', 'reopen'):
            closing = args.cmd == 'close'
            item = entry(store, args.civ, 'account-closed' if closing
                         else 'account-reopened', args.reason)
            set_disabled(store, uid, closing)
            add(store, uid, item)
        show(uid, history(store, uid), out)
        return 0
    except (PenaltyRefused, seat_tool.SeatRefused) as exc:
        print(f'refused: {exc}', file=out)
        return 2


if __name__ == '__main__':
    sys.exit(main())
