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
in place (`reseat`), which keeps the copy it replaces, so a submission already
sent against that copy is judged against it at the tick.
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
    fixed, changed = repaired(blob, civ, dict(args.renumbered))
    print(f'{changed} call(s) to rewrite')
    if not changed or not args.write:
        return 0
    names = [o['name'] for o in icv.owner_records(fixed)]
    held = referee.views(fixed, names)
    n = store.reseat(turn, fixed, views=referee.published_views(fixed, held))
    back = store.turn_blob(turn)
    ok = back == fixed
    print(f'republished turn {turn}, the copy it replaced kept as copy {n}, '
          f'canonical {canonical.canonical_hash(fixed)[:16]}; read back '
          + ('matches' if ok else 'DIFFERS'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
