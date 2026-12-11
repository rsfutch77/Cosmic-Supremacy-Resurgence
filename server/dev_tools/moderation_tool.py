"""
moderation_tool.py: the operator removes a message or a civilization name
    python moderation_tool.py firebase://cs-resurgence/galaxy-one messages Duke
    python moderation_tool.py firebase://cs-resurgence/galaxy-one drop 3f9a1c0b2d4e
    python moderation_tool.py firebase://cs-resurgence/galaxy-one rename Duke
    python moderation_tool.py firebase://cs-resurgence/galaxy-one list
    python moderation_tool.py firebase://cs-resurgence/galaxy-one cancel Duke

`messages` lists the messages in a civ's news on the current turn, each with
its key. `drop` queues a message by key, and at the next boundary every copy
of it reads as removed by an admin. `rename` queues a civ whose chosen
civilization name breaks the community guidelines; at the next boundary it
becomes `Empire <object id>` and the player is told in their note
(`moderation.py`, Multiplayer_Checklist M22).

The queue is the galaxy state's `moderation`, never served to a player. Record
the penalty with `penalty_tool.py` as well.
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

import moderation                                               # noqa: E402
import turn_store                                               # noqa: E402

KEY = moderation.KEY
SHOWN = 60


class ModerationRefused(Exception):
    """An operator request this tool declined, with the reason as its text."""


def current_blob(store) -> bytes:
    turn, _deadline = store.current()
    return store.turn_blob(turn)


def civ_messages(store, civ: str) -> list:
    if civ not in store.civs():
        raise ModerationRefused(f'{civ} is not on the roster')
    return [m for m in moderation.messages(current_blob(store))
            if m['civ'] == civ]


def queue(store, kind: str, value: str) -> dict:
    waiting = moderation.pending(store.state())
    if value in waiting[kind]:
        raise ModerationRefused(f'{value} is already queued')
    waiting[kind].append(value)
    store.update_state({KEY: waiting})
    return moderation.pending(store.state())


def drop(store, key: str) -> dict:
    if not any(m['key'] == key for m in moderation.messages(current_blob(store))):
        raise ModerationRefused(f'no message on the current turn has key {key}')
    return queue(store, moderation.MESSAGES, key)


def rename(store, civ: str) -> dict:
    import inject_civ as icv
    import merge_orders as mo
    if civ not in store.civs():
        raise ModerationRefused(f'{civ} is not on the roster')
    blob = current_blob(store)
    oid = next((o['oid'] for o in icv.owner_records(blob)
                if o['name'] == civ), None)
    got = None if oid is None else mo.civ_identity(blob, oid)
    if not got or not got[0]:
        raise ModerationRefused(f'{civ} has not chosen a civilization name')
    return queue(store, moderation.CIV_NAMES, civ)


def cancel(store, value: str) -> dict:
    waiting = moderation.pending(store.state())
    if not any(value in v for v in waiting.values()):
        raise ModerationRefused(f'{value} is not queued')
    store.update_state({KEY: {k: [x for x in v if x != value]
                              for k, v in waiting.items()}})
    return moderation.pending(store.state())


def show(waiting: dict, out) -> None:
    if not any(waiting.values()):
        print('  nothing queued', file=out)
    for key in waiting[moderation.MESSAGES]:
        print(f'  message {key} is removed at the next turn', file=out)
    for civ in waiting[moderation.CIV_NAMES]:
        print(f'  {civ}\'s civilization name is reset at the next turn',
              file=out)


def _text(raw: bytes) -> str:
    text = raw.decode('latin-1').replace('\r\n', ' / ')
    return text if len(text) <= SHOWN else text[:SHOWN - 3] + '...'


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('galaxy', help='firebase://project/galaxy, or a directory')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list', help='what is queued')
    p = sub.add_parser('messages', help='the messages in a civ\'s news')
    p.add_argument('civ')
    p = sub.add_parser('drop', help='remove a message at the next turn')
    p.add_argument('key')
    p = sub.add_parser('rename', help='reset a civilization name at the next '
                                      'turn')
    p.add_argument('civ')
    p = sub.add_parser('cancel', help='take a key or a civ off the queue')
    p.add_argument('value')
    args = ap.parse_args(argv)
    store = turn_store.open_store(args.galaxy)
    try:
        if args.cmd == 'messages':
            for m in civ_messages(store, args.civ):
                way = 'from' if m['type'] == 1 else 'sent'
                print(f'  {m["key"]}  turn {m["turn"]}  {way}  '
                      f'{_text(m["subject"])!r}: {_text(m["body"])!r}',
                      file=out)
            return 0
        if args.cmd == 'drop':
            got = drop(store, args.key)
        elif args.cmd == 'rename':
            got = rename(store, args.civ)
        elif args.cmd == 'cancel':
            got = cancel(store, args.value)
        else:
            got = moderation.pending(store.state())
    except ModerationRefused as exc:
        print(f'refused: {exc}', file=sys.stderr)
        return 2
    show(got, out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
