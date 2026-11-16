"""
test_oracle.py: the oracle scores a simulated tick against an engine tick
=========================================================================
    server\\.venv\\Scripts\\python.exe sim\\tests\\test_oracle.py

Runs on `client/SinglePlayerGalaxy.dat` alone: a galaxy compared with itself
matches in every module, an edit to one field is counted against the module
that owns it, and the simulator's tick leaves a galaxy one turn on. Changed
fields, kinds of turn and capture chains are checked on small edits and
made-up blobs.
"""
import copy
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from sim import load as sl                                      # noqa: E402
from sim import oracle                                          # noqa: E402
from sim import tick as st_tick                                 # noqa: E402

GALAXY = os.path.join(ROOT, 'client', 'SinglePlayerGalaxy.dat')
PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def misses(result):
    return {m: dict(row['misses']) for m, row in result.items() if row['misses']}


def main():
    g = sl.load_path(GALAXY)
    snap = oracle.snapshot(g)
    same = oracle.compare(snap, snap)
    check('a galaxy matches itself', misses(same), {})
    check('every snapshot module is a known one',
          {m for m, _e, _f in snap} <= set(oracle.MODULES), True)

    moved = copy.deepcopy(g)
    ship = next(iter(moved.ships.values()))
    ship.pos = (ship.pos[0] + 5.0, ship.pos[1], ship.pos[2])
    civ = next(iter(moved.civs.values()))
    civ.credits += 7
    check('a moved ship and a credit change are each one miss',
          misses(oracle.compare(oracle.snapshot(moved), snap)),
          {'movement': {'pos': 1}, 'economy': {'credits': 1}})

    nudged = copy.deepcopy(g)
    ship = next(iter(nudged.ships.values()))
    ship.pos = (ship.pos[0] * (1 + oracle.FLOAT_TOLERANCE / 10),
                ship.pos[1], ship.pos[2])
    check('a float inside tolerance matches',
          misses(oracle.compare(oracle.snapshot(nudged), snap)), {})

    gone = copy.deepcopy(g)
    oid = next(iter(gone.ships))
    del gone.ships[oid]
    result = misses(oracle.compare(oracle.snapshot(gone), snap))
    check('a lost ship is missed by combat', result.get('combat'),
          {'exists': 1, 'condition': 1, 'crew xp': 1})

    after = st_tick.tick(g)
    check('the tick advances the turn', after.turn, g.turn + 1)
    check('the tick leaves its input alone', g.turn, 0)

    def counts(result):
        return {m: (r['moved'], r['right'], r['false'])
                for m, r in result.items() if r['moved'] or r['false']}

    moved_snap = oracle.snapshot(moved)
    check('a field neither side changed is not counted',
          counts(oracle.changes(snap, snap, snap)), {})
    check('a change the simulator matches is moved and right',
          counts(oracle.changes(snap, moved_snap, moved_snap)),
          {'movement': (1, 1, 0), 'economy': (1, 1, 0)})
    check('a change the simulator misses is moved and wrong',
          counts(oracle.changes(snap, snap, moved_snap)),
          {'movement': (1, 0, 0), 'economy': (1, 0, 0)})
    check('a change the engine did not make is false',
          counts(oracle.changes(snap, moved_snap, snap)),
          {'movement': (0, 0, 1), 'economy': (0, 0, 1)})

    check('an unchanged galaxy is a quiet turn', oracle.situations(snap, snap),
          {'quiet'})
    check('a lost ship is a battle',
          oracle.situations(snap, oracle.snapshot(gone)), {'battle'})
    settled = copy.deepcopy(g)
    planet = next(p for p in settled.planets.values() if not p.owner)
    planet.owner = next(iter(settled.civs))
    check('an owner on an empty planet is a colony',
          oracle.situations(snap, oracle.snapshot(settled)), {'colonised'})
    check('a planet changing hands is a conquest',
          oracle.situations(oracle.snapshot(settled), snap), {'conquest'})

    corpus = tempfile.mkdtemp(prefix='sim_oracle_')
    try:
        for side in ('before', 'after'):
            shutil.copy(GALAXY, os.path.join(corpus, f'same.{side}.dat'))
        check('the corpus lists its pair', [p[0] for p in oracle.pairs(corpus)],
              ['same'])
        total = oracle.score(corpus, null=True, log=lambda *_a: None)
        check('a pair of one blob scores every field', misses(total), {})
        links = oracle.pairs(corpus)
        check('a segment ends at a pair that is not one tick',
              oracle.segment(links), [])
    finally:
        shutil.rmtree(corpus, ignore_errors=True)

    corpus = tempfile.mkdtemp(prefix='sim_oracle_chain_')
    try:
        def put(name, before, after, meta=None):
            for side, data in (('before', before), ('after', after)):
                with open(os.path.join(corpus, f'{name}.{side}.dat'), 'wb') as f:
                    f.write(data)
            if meta is not None:
                with open(os.path.join(corpus, f'{name}.json'), 'w') as f:
                    json.dump(meta, f)
        put('capture_x_t0010', b'a', b'b')
        put('capture_x_t0011', b'b', b'c')
        put('capture_x_t0012', b'C', b'd')
        put('capture_x_t0014', b'd', b'e')
        put('capture_y_t0010', b'c', b'f')
        put('archive_t0010_1', b'a', b'b', {'orders_between': True})
        runs, breaks = oracle.chains(corpus)
        check('chains follow one capture byte for byte, turn by turn',
              [[p[0] for p in r] for r in runs],
              [['capture_x_t0010', 'capture_x_t0011'], ['capture_x_t0012'],
               ['capture_x_t0014'], ['capture_y_t0010']])
        check('a chain is cut where state was written or turns are missing',
              dict(breaks), {'state written between ticks': 1,
                             'turns missing between captures': 1})
    finally:
        shutil.rmtree(corpus, ignore_errors=True)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
