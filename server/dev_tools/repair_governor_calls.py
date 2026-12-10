"""
repair_governor_calls.py: a civ's Run Governor calls follow its renumbered governors
    python server/dev_tools/repair_governor_calls.py firebase://cs-resurgence/galaxy-one tmog66 \\
        --renumbered 327:331 328:332 ...
    python server/dev_tools/repair_governor_calls.py ... --write

Before v0.9.2 the referee renumbered a new governor whose id was taken but left
the Run Governor calls naming it under the submitted id. The referee's log
gives each pair, as "governor NEW: 'name' taken, submitted as OLD and
renumbered".

Only the governors renumbered in that batch are rewritten, since only they
were written under the submitted ids. Without `--write` it shows each call
before and after and writes nothing. With it the current turn is republished
in place (`reseat`), which keeps the copy it replaces.

A submission sent against the replaced copy is judged against the republished
turn, so its unrepaired governors would read as edits and undo the repair.
`--write` also rewrites the civ's stored submission for the turn, each
governor that holds the unrepaired calls taking the repaired record. A client
still open on the replaced copy sends unrepaired governors again until the
player reopens the turn.
"""
import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
for d in (SERVER, HERE):
    if d not in sys.path:
        sys.path.insert(0, d)

import canonical                                                # noqa: E402
import inject_civ as icv                                        # noqa: E402
import merge_orders as mo                                       # noqa: E402
import turn_store                                               # noqa: E402


def pair(text):
    old, _, new = text.partition(':')
    return int(old), int(new)


def calls(record):
    return [struct.unpack_from('<I', record, at)[0]
            for at in mo.governor_calls(record)]


def repaired(blob, civ_oid, renumbered, log=print):
    """The blob with the calls in the renumbered governors rewritten, and the
    number of calls changed."""
    records = mo.governors_of(blob, civ_oid)
    if records is None:
        raise SystemExit(f'civ {civ_oid} has no readable GOVS')
    names = {oid: mo.read_governor(r)[0].decode('latin1') for oid, r in records}
    written = set(renumbered.values())
    missing = written - set(names)
    if missing:
        raise SystemExit(f'governor(s) {sorted(missing)} not held by civ '
                         f'{civ_oid}')
    out, changed = [], 0
    for oid, record in records:
        if oid in written:
            fixed = mo.with_calls_renumbered(record, renumbered)
            was, now = calls(record), calls(fixed)
            changed += sum(a != b for a, b in zip(was, now))
            if was:
                log(f'  governor {oid} {names[oid]!r}:')
                for a, b in zip(was, now):
                    log(f'    runs {a} {names.get(a, "(none)")!r}'
                        + (f' -> {b} {names.get(b, "(none)")!r}' if a != b
                           else ''))
            record = fixed
        out.append(record)
    return mo.set_governors(blob, civ_oid, out), changed


def repaired_submission(sub, unrepaired, civ_oid, renumbered, log=print):
    """The submission with each call in a renumbered governor that is still
    the unrepaired turn's call in the same place renumbered, and how many
    were. A call the player chose again this turn names a governor by its
    real id and is kept, as is every other edit."""
    before = dict(mo.governors_of(unrepaired, civ_oid) or [])
    records = mo.governors_of(sub, civ_oid)
    if records is None:
        return sub, 0
    written = set(renumbered.values())
    out, taken = [], 0
    for oid, record in records:
        was = before.get(oid)
        if oid in written and was is not None:
            places, old = mo.governor_calls(record), calls(was)
            if len(places) != len(old):
                log(f'  submission: governor {oid} has {len(places)} calls '
                    f'where the turn had {len(old)}; left as sent')
            else:
                fixed = bytearray(record)
                for at, prior in zip(places, old):
                    now = struct.unpack_from('<I', fixed, at)[0]
                    if now == prior and prior in renumbered:
                        struct.pack_into('<I', fixed, at, renumbered[prior])
                        taken += 1
                    elif now not in (prior, renumbered.get(prior)):
                        log(f'  submission: governor {oid} runs {now}, chosen '
                            f'this turn; kept')
                record = bytes(fixed)
        out.append(record)
    return (mo.set_governors(sub, civ_oid, out) if taken else sub), taken


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('store', help='a galaxy, e.g. firebase://cs-resurgence/galaxy-one')
    ap.add_argument('civ', help="the civ's name")
    ap.add_argument('--renumbered', nargs='+', type=pair, required=True,
                    metavar='OLD:NEW')
    ap.add_argument('--write', action='store_true',
                    help='republish the current turn; without it, show only')
    args = ap.parse_args(argv)

    import referee
    store = turn_store.open_store(args.store)
    turn = int(store.state()['turn'])
    blob = store.turn_blob(turn)
    civ = next((o['oid'] for o in icv.owner_records(blob)
                if o['name'] == args.civ), None)
    if civ is None:
        raise SystemExit(f'no civ named {args.civ!r} in turn {turn}')
    print(f'{args.store} turn {turn}, {args.civ} (object {civ})')
    renumbered = dict(args.renumbered)
    # A turn this tool republished already holds the repair: the copy it
    # replaced, repaired, is the turn.
    unrepaired = next(
        (copy for _n, copy in reversed(referee.earlier_copies(store, turn))
         if repaired(copy, civ, renumbered, log=lambda *_a: None)[0] == blob),
        None)
    if unrepaired is not None:
        fixed, changed = blob, 0
        print(f'turn {turn} already holds the repair')
    else:
        unrepaired = blob
        fixed, changed = repaired(blob, civ, renumbered)
        print(f'{changed} call(s) to rewrite in the turn')
    sub = store.submission(args.civ, turn)
    sub_fixed, taken = ((sub, 0) if sub is None else
                        repaired_submission(sub, unrepaired, civ, renumbered))
    print('no submission stored' if sub is None else
          f'{taken} call(s) to rewrite in the submission')
    if not args.write:
        return 0
    ok = True
    if changed:
        names = [o['name'] for o in icv.owner_records(fixed)]
        held = referee.views(fixed, names)
        n = store.reseat(turn, fixed, views=referee.published_views(fixed, held))
        same = store.turn_blob(turn) == fixed
        ok = ok and same
        print(f'republished turn {turn}, the copy it replaced kept as copy '
              f'{n}, canonical {canonical.canonical_hash(fixed)[:16]}; read '
              f'back ' + ('matches' if same else 'DIFFERS'))
    if taken:
        store.submit(args.civ, turn, sub_fixed)
        same = store.submission(args.civ, turn) == sub_fixed
        ok = ok and same
        print(f"rewrote {args.civ}'s submission for turn {turn}; read back "
              + ('matches' if same else 'DIFFERS'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
