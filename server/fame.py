"""
fame.py: Galaxy Fame, awarded once when a galaxy ends

    python fame.py firebase://cs-resurgence/galaxy-one            what it would award
    python fame.py firebase://cs-resurgence/galaxy-one --award    award it

The manual's rule (`wiki/manual/fame.html` in the site mirror): a galaxy holds

    players * 20 * (1 + rank * 0.25)

points, shared by score, and pays them out at the moment it ends. `rank` is the
lowest Player-Rank the galaxy admits.

Only a Ranked galaxy awards Fame, a rank 0 one included; an Unranked galaxy has
no rank at all and a Sandbox never ends (Robert, 1 December 2026). No galaxy
can be marked Ranked yet, so none pays.

Every civ on the roster is a player here, bots included, and every score
counts toward the whole. A bot has no account, so its share is not paid. A civ
that was destroyed keeps the share its final score gives it. Each share is
rounded to a whole point.

Fame is kept per account: on Firebase in `<prefix>_fame/<uid>` as
`{total, galaxies: {galaxy: points}}`, written by `galaxy_tool.py close`; in a
folder of galaxies, in `fame.json` beside them, keyed by civ. Awarding a galaxy
twice writes the same points again. The client asks with `getplayerfame`,
which `cs_server` answers from the relay's `/<galaxy>/fame`.
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (HERE, os.path.join(HERE, 'dev_tools')):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import inject_civ as icv                                        # noqa: E402
import turn_store                                               # noqa: E402

PER_PLAYER = 20       # points a galaxy holds for each player
RANK_STEP = 0.25      # added to the multiplier per rank of the galaxy's floor
RANKED = 'ranked'     # the galaxy type that pays; not one `galaxy_tool.py type` sets yet
FAME_FILE = 'fame.json'


class NoFame(ValueError):
    """A galaxy that awards none."""


def pool(players: int, rank: int = 0) -> float:
    """The points a galaxy of `players` holds."""
    return players * PER_PLAYER * (1 + rank * RANK_STEP)


def scores(blob) -> dict:
    """{civ: score} from the turn's score list. A civ with no row scores 0."""
    got = icv.score_rows(blob)
    rows = got[1] if got else {}
    out = {}
    for o in icv.owner_records(blob):
        owner4 = struct.unpack_from('<I', blob, o['end'] - 4)[0]
        tail = rows.get(owner4)
        out[o['name']] = (max(0, struct.unpack_from('<i', tail, 0)[0])
                          if tail else 0)
    return out


def shares(blob, state, rank: int = 0) -> dict:
    """{pool, players, total, points: {civ: n}} for a galaxy ending on
    `blob`. Bots are counted and given no points."""
    roster = list((state or {}).get('civs') or [])
    bots = set(turn_store.bots_of(state))
    got = scores(blob)
    each = {c: got.get(c, 0) for c in roster}
    total = sum(each.values())
    whole = pool(len(roster), rank)
    points = {c: (round(whole * s / total) if total else 0)
              for c, s in each.items() if c not in bots}
    return {'pool': whole, 'players': len(roster), 'total': total,
            'scores': each, 'points': points}


def awards(state) -> bool:
    """Whether the galaxy pays Fame when it ends: only a Ranked one does."""
    return (state or {}).get(turn_store.TYPE_KEY) == RANKED


def check_awards(state):
    """Refuse a galaxy that awards no Fame."""
    if not awards(state):
        raise NoFame(f'only a Ranked galaxy awards Fame, and this one is '
                     f'{turn_store.galaxy_type(state).capitalize()}')


def _is_firebase(store) -> bool:
    return hasattr(store, 'fs') and hasattr(store, 'prefix')


def accounts(store) -> dict:
    """{civ: account} for the civs a player holds: a uid on Firebase, the
    civ's own name in a folder."""
    if _is_firebase(store):
        seats = (store.doc.get().to_dict() or {}).get('seats') or {}
        return {civ: uid for uid, civ in seats.items()}
    return {c: c for c in store.civs()}


def _fame_path(store) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(store.root)),
                        FAME_FILE)


def _galaxy_id(store) -> str:
    return getattr(store, 'galaxy', None) or os.path.basename(
        os.path.abspath(store.root))


def record(store, points: dict) -> dict:
    """Write `{account: points}` for this galaxy. Returns {account: total}."""
    galaxy = _galaxy_id(store)
    out = {}
    if _is_firebase(store):
        import firebase_store
        for account, n in points.items():
            ref = firebase_store.fame_doc(store.fs, store.prefix, account)
            snap = ref.get()
            had = dict(((snap.to_dict() or {}) if snap.exists else {})
                       .get('galaxies') or {})
            had[galaxy] = int(n)
            total = sum(int(v) for v in had.values())
            ref.set({'galaxies': had, 'total': total})
            out[account] = total
        return out
    path = _fame_path(store)
    book = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            book = json.load(f)
    for account, n in points.items():
        rec = book.setdefault(account, {'galaxies': {}, 'total': 0})
        rec['galaxies'][galaxy] = int(n)
        rec['total'] = sum(int(v) for v in rec['galaxies'].values())
        out[account] = rec['total']
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(book, f, indent=2, sort_keys=True)
    return out


def fame_of(store, account: str) -> int:
    """An account's total Fame, 0 when it has none."""
    if _is_firebase(store):
        import firebase_store
        snap = firebase_store.fame_doc(store.fs, store.prefix, account).get()
        return int((snap.to_dict() or {}).get('total') or 0) \
            if snap.exists else 0
    path = _fame_path(store)
    if not os.path.exists(path):
        return 0
    with open(path, encoding='utf-8') as f:
        return int((json.load(f).get(account) or {}).get('total') or 0)


def plan(store, rank: int = 0) -> dict:
    """What ending the galaxy on its current turn awards, written nowhere.
    Adds `accounts`, {civ: account}, and `unpaid`, the civs with points and
    no account."""
    state = store.state()
    check_awards(state)
    turn = state['turn']
    got = shares(store.turn_blob(turn), state, rank)
    held = accounts(store)
    got['turn'] = turn
    got['accounts'] = {c: held[c] for c in got['points'] if c in held}
    got['unpaid'] = [c for c in got['points'] if c not in held]
    return got


def award(store, rank: int = 0) -> dict:
    """Award the galaxy's Fame. Returns the plan with `totals`, {account:
    total Fame now}."""
    got = plan(store, rank)
    got['totals'] = record(store, {acct: got['points'][civ]
                                   for civ, acct in got['accounts'].items()})
    return got


def show(got: dict, out=None) -> None:
    out = out or sys.stdout
    print(f'  turn {got["turn"]}: {got["players"]} player(s), '
          f'{got["pool"]:g} points shared by a total score of {got["total"]}',
          file=out)
    for civ, n in sorted(got['points'].items(), key=lambda kv: -kv[1]):
        who = got['accounts'].get(civ)
        note = '' if who else '  (no account, not paid)'
        total = got.get('totals', {}).get(who)
        tail = f', {total} in all' if total is not None else ''
        print(f'    {civ:<16} score {got["scores"][civ]:>8}  fame {n:>4}'
              f'{tail}{note}', file=out)
    for civ in sorted(set(got['scores']) - set(got['points'])):
        print(f'    {civ:<16} score {got["scores"][civ]:>8}  a bot, not paid',
              file=out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('galaxy', help='firebase://project/galaxy, or a folder')
    ap.add_argument('--award', action='store_true',
                    help='write it; galaxy_tool.py close does this itself')
    a = ap.parse_args(argv)
    store = turn_store.open_store(a.galaxy)
    try:
        got = award(store) if a.award else plan(store)
    except NoFame as exc:
        print(f'refused: {exc}', file=sys.stderr)
        return 2
    show(got)
    return 0


if __name__ == '__main__':
    sys.exit(main())
