"""
Checks on the training setup (docs/RL_Training_Plan.md, section 6).

    py -3.14 -m sim.checks features [games]     feature ranges by galaxy size
    py -3.14 -m sim.checks determinism          a game ends the same in any worker

features: an untrained strategist samples its way through drawn galaxies of
every size and the Single Player galaxy, and each feature's 95th percentile is
compared across groups by civs and by systems. A feature is flagged when it
reads above SCALE_LIMIT anywhere, or when one group's percentile is more than
SPREAD times another's, both above FLOOR: a count that grows with the galaxy,
where a share would read the same on every map.

determinism: one job played in a fresh worker, then in a worker that has
already played other galaxies, and again after; every result must match. gsbp
found two simulator bugs this way, caches that carried from one game to the
next inside a worker.
"""
import argparse
import sys

from . import galaxies
from . import learn
from . import pool as pools
from . import sweep

import numpy as np

SCALE_LIMIT = 1.5
SPREAD = 3.0
FLOOR = 0.05
SMALL_SUNS = 20                     # systems: at most this is a small galaxy, else large
CHECK_TURNS = learn.TURNS


def feature_rows(games=48, seed=0):
    rng = np.random.default_rng(seed)
    net = learn.new_net(rng, learn.WIDTH, learn.HIDDEN)
    names = list(sweep.strategies())
    seeds = [None] * 4 + [int(rng.integers(learn.JUDGE_SEED)) for _ in range(games - 4)]
    jobs = [dict(learner=net, opponents=[names[k] for k in rng.integers(len(names), size=3)],
                 galaxy=s, seat=int(rng.integers(4)), seed=int(rng.integers(1 << 30)),
                 sample=True, record=True) for s in seeds]
    groups = {}
    with pools.pool() as pool:
        for job, game in zip(jobs, pool.map(learn.play, jobs, chunksize=1)):
            if job['galaxy'] is None:
                keys = ['source']
            else:
                suns = len(galaxies.draw(job['galaxy']).suns)
                keys = [f'{game["civs"]} civs', 'small' if suns <= SMALL_SUNS else 'large']
            xs = [x for rows, _turn, _map in game['steps'] for _h, x, _k, _lp in rows]
            for k in keys:
                groups.setdefault(k, []).extend(xs)
    return {k: np.vstack(v) for k, v in groups.items()}


def features(games=48):
    groups = feature_rows(games)
    cols = learn.STATE + learn.OPTION
    p95 = {k: np.percentile(v, 95, axis=0) for k, v in groups.items()}
    order = sorted(p95)
    print('feature'.ljust(20) + ''.join(k.rjust(10) for k in order))
    flagged = []
    for i, name in enumerate(cols):
        vals = [p95[k][i] for k in order]
        live = [v for v in vals if v > FLOOR]
        why = []
        if max(vals) > SCALE_LIMIT:
            why.append(f'reads up to {max(vals):.2f}')
        if len(live) > 1 and max(live) > SPREAD * min(live):
            why.append(f'{max(live) / min(live):.1f} times between groups')
        mark = '  <- ' + ', '.join(why) if why else ''
        print(name.ljust(20) + ''.join(f'{v:10.3f}' for v in vals) + mark)
        if why:
            flagged.append(name)
    print(f'\n{len(flagged)} of {len(cols)} features flagged: {", ".join(flagged) or "none"}')
    return flagged


def determinism():
    names = list(sweep.strategies())
    a = dict(learner=learn.YARDSTICK, opponents=[names[3], names[17]], galaxy=learn.JUDGE_SEED - 7,
             seat=1, seed=0, sample=False, record=False, turns=CHECK_TURNS)
    b = dict(a, opponents=[names[30]], galaxy=None, seat=0)
    c = dict(a, opponents=[names[9]], galaxy=learn.JUDGE_SEED - 99, seat=2)
    with pools.pool(1) as pool:
        fresh = pool.submit(learn.play, a).result()
    with pools.pool(1) as pool:
        reused = [pool.submit(learn.play, j).result() for j in (b, c, a, b, a)]
    results = [fresh, reused[2], reused[4]]
    same = all(r == fresh for r in results)
    print(f'fresh worker: {fresh}')
    print(f'after other games: {reused[2]}')
    print(f'and again: {reused[4]}')
    print('deterministic' if same else 'NOT deterministic: a worker carries state from game to game')
    return same


def main(argv=None):
    ap = argparse.ArgumentParser(description='Checks on the training setup.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    f = sub.add_parser('features')
    f.add_argument('games', type=int, nargs='?', default=48)
    sub.add_parser('determinism')
    args = ap.parse_args(argv)
    if args.cmd == 'features':
        features(args.games)
    else:
        sys.exit(0 if determinism() else 1)


if __name__ == '__main__':
    main()
