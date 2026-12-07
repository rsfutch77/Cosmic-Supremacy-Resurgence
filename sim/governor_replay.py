"""
Replay a real-client trace in the simulator
===========================================
    python -m sim.governor_replay growth_only [--when before|after] [--turns N]
                                  [--governors "G:\\My Drive\\...\\Governors"]

Loads `server/tests/fixtures/governors/traces/<name>.dat` into the simulator,
builds the governors the save holds from their Markdown files, then ticks the
simulator and compares the player's planets with `<name>.jsonl`, the real
client's state every turn. `--when` is where in the turn the governors run:
before the tick, after it, or both (the default; the manual's tick order
runs governors first and again after combat). Prints the first turn each field disagrees and a
table of the fields that differ.
"""
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'server', 'dev_tools'))

import save_parser as sp                                         # noqa: E402
import gov_md                                                    # noqa: E402

from sim import governors as gv                                  # noqa: E402
from sim import load as sl                                       # noqa: E402
from sim import tick as tk                                       # noqa: E402

TRACES = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'governors', 'traces')
DRIVE = r'G:\My Drive\Gaming\Cosmic Supremacy\Governors'
FIELDS = ('pop', 'jobs', 'food', 'production', 'progress', 'recruit', 'facilities')


def saved_governors(blob, owner_index=0):
    """(object id, name) of the governors the save's GOVS holds."""
    t = [s for s in sp.flatten(sp.parse_blob(blob)) if s.tag == b'GOVS'][owner_index]
    off, out = t.payload + 4, []
    while off < t.end:
        w = struct.unpack_from('<I', blob, off + 4)[0]
        size = w & sp.SIZE_MASK
        gid = struct.unpack_from('<I', blob, off + 8)[0]
        n = struct.unpack_from('<I', blob, off + 8 + 9 + 8 + 0)[0]
        name = blob[off + 8 + 9 + 8 + 4: off + 8 + 9 + 8 + 4 + n].decode('latin-1')
        out.append((gid, name))
        off += 8 + size
    return out


def saved_wealth_queue(blob, owner_index=0):
    t = [s for s in sp.flatten(sp.parse_blob(blob)) if s.tag == b'SPRQ'][owner_index]
    return struct.unpack_from('<I', blob, t.payload)[0]


def build(blob, folder, strict=True):
    held = saved_governors(blob)
    # A note the trace was recorded with replaces the current one.
    def path(n):
        old = os.path.join(TRACES, 'notes_at_recording', n + '.md')
        return old if os.path.exists(old) else os.path.join(folder, n + '.md')
    objs = {n: gov_md.read(path(n)) for _gid, n in held}
    ids = {n: gid for gid, n in held}
    return objs, ids


def state_of(g, p):
    from sim import production_name
    return None


def sim_row(g, p):
    prod = p.production
    from sim import orders as od
    return dict(
        pop=len(p.citizens),
        jobs={str(k): v for k, v in sorted(p.jobs().items())},
        food=p.food[0] if p.food else None,
        production={'WLTH': 'PilingUpWealth', 'FCLT': 'Facility',
                    'SHIP': 'ShipDesign', 'SCAN': 'Scan'}.get(prod.kind if prod else 'WLTH'),
        progress=prod.progress if prod else 0,
        recruit=p.recruit,
        facilities={str(k): v for k, v in sorted(p.facilities.items())})


def main(argv):
    name = argv[0]
    when = argv[argv.index('--when') + 1] if '--when' in argv else 'both'
    limit = int(argv[argv.index('--turns') + 1]) if '--turns' in argv else None
    folder = argv[argv.index('--governors') + 1] if '--governors' in argv else DRIVE
    dat = os.path.join(TRACES, name + '.dat')
    blob = sp.load_any(dat)
    g = sl.load_path(dat)
    objs, ids = build(blob, folder)
    civ = g.player
    designs = {'Colony Ship': min(d for d, x in g.designs.items() if x.owner == civ)}
    wealth = saved_wealth_queue(blob)
    gov_md.bind(list(objs.values()), ids, {'Wealth': wealth}, designs)
    gs = gv.GovernorSet({ids[n]: o for n, o in objs.items()}, strict=False,
                        wealth_queues=[wealth])

    rows = [json.loads(l) for l in open(os.path.join(TRACES, name + '.jsonl'))][1:]
    real = {r['turn']: r for r in rows}
    last = max(real) if limit is None else min(limit, max(real))
    bad = {f: None for f in FIELDS}
    shown = 0
    while g.turn < last:
        if when in ('before', 'both'):
            gv.run_all(g, gs, civ)
        g = tk.tick(g, copy_first=False)
        if when in ('after', 'both'):
            gv.run_all(g, gs, civ)
        if g.turn not in real:
            continue
        for rp in real[g.turn]['planets']:
            p = g.planets[rp['id']]
            mine = sim_row(g, p)
            diff = [f for f in FIELDS if mine[f] != rp[f]]
            for f in diff:
                if bad[f] is None:
                    bad[f] = g.turn
            if diff and shown < 12:
                shown += 1
                print(f'turn {g.turn} {rp["name"]}: ' + '; '.join(
                    f'{f} sim {mine[f]} real {rp[f]}' for f in diff))
    print('first difference by field:', {f: t for f, t in bad.items() if t is not None} or 'none')
    if gs.skipped:
        print('not modelled:', gs.skipped)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

