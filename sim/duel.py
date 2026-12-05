"""
Two models head to head, and games traced turn by turn.

    py -3.14 -m sim.duel duel A.npz B.npz[:narrow] --out FILE
    py -3.14 -m sim.duel trace A.npz[:narrow] --suite "held out, client" --games 3 17 --out FILE

A model followed by `:narrow` plays with the colony and food lists from before
m15 (learn.NARROW); a bare one with the current lists.

`duel` plays A against B on the client galaxies and the Single Player galaxy,
A from both seats, and saves A's margin in each game.

`trace` replays games of an assessment suite by their place in its
`.assess.json` and saves, every STRATEGY_EVERY turns, each civ's planets and
citizens and the learner's colony, food and posture choices, with the margin
the assessment recorded beside the one replayed, which must match.
"""
import argparse
import json
import os
import sys

from . import pool as pools
from . import assess, galaxies, learn

import numpy as np


def spec(arg):
    path, _, lists = arg.partition(':')
    net = learn.load(path)
    if lists == 'narrow':
        return {'net': net, 'lists': learn.NARROW}
    if lists:
        raise SystemExit(f'unknown lists {lists!r}; use :narrow or nothing')
    return net


def progress(done, total):
    print(f'CRUCIBLE_PROGRESS {done / total:.3f}', flush=True)


def duel(a, b, out, workers=None):
    jobs = [dict(learner=spec(a), opponents=[spec(b)], galaxy=g, seat=s, seed=0, sample=False, record=False)
            for g in galaxies.client_names('client') + [None] for s in (0, 1)]
    rows = []
    with pools.pool(workers) as pool:
        for r in pool.map(learn.play, jobs, chunksize=1):
            rows.append({k: r[k] for k in ('galaxy', 'seat', 'margin', 'took', 'lost', 'pop_taken', 'pop_lost')})
            progress(len(rows), len(jobs))
    m = np.array([r['margin'] for r in rows]).reshape(-1, 2).mean(1)
    print(f'{a} against {b}: {m.mean():+.4f} (se {m.std(ddof=1) / np.sqrt(len(m)):.4f}) over {len(m)} galaxies, '
          f'won {sum(r["margin"] > 0 for r in rows)} of {len(rows)}', flush=True)
    with open(out, 'w') as f:
        json.dump({'a': a, 'b': b, 'stamp': learn.stamp(), 'games': rows}, f)


def traced(job):
    rows = []

    def watch(g, sides, me):
        if g.turn % learn.STRATEGY_EVERY:
            return
        pl = sides[me].player
        held, pop = learn.holdings(g, sorted(g.civs))
        rows.append({'turn': g.turn, 'planets': held, 'citizens': pop,
                     'posture': pl.goals.posture if pl.goals else None,
                     'colony': next(iter(pl.colony_ships.values()), None),
                     'food': next(iter(pl.food_margin.values()), None)})

    info = learn.play(job, watch)
    return {k: info[k] for k in ('galaxy', 'seat', 'margin', 'took', 'lost', 'pop_taken', 'pop_lost')} | {
        'me': sorted(galaxies.of(job['galaxy'], job.get('suns', galaxies.SUNS_PER_CIV)).civs)[job['seat']],
        'opponent': job['opponents'][0] if isinstance(job['opponents'][0], str) else 'model',
        'turns': rows}


def trace(model, suite, games, out, workers=None):
    path = model.partition(':')[0]
    saved = json.load(open(path[:-len('.npz')] + '.assess.json'))['suites'][suite]
    jobs = assess.jobs_for(spec(model), suite)
    picked = [jobs[i] for i in games]
    results = []
    with pools.pool(workers) as pool:
        for i, r in zip(games, pool.map(traced, picked, chunksize=1)):
            r['index'], r['assessed'] = i, saved[i]['margin']
            results.append(r)
            progress(len(results), len(picked))
    off = [r['index'] for r in results if abs(r['margin'] - r['assessed']) > 1e-9]
    print(f'{model}: {len(results)} games traced, {len(off)} differ from the assessment {off}', flush=True)
    with open(out, 'w') as f:
        json.dump({'model': model, 'suite': suite, 'stamp': learn.stamp(), 'games': results}, f)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Head to head games, and traced games.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('duel')
    d.add_argument('a')
    d.add_argument('b')
    t = sub.add_parser('trace')
    t.add_argument('model')
    t.add_argument('--suite', default='held out, client')
    t.add_argument('--games', type=int, nargs='+', required=True)
    for p in (d, t):
        p.add_argument('--out', required=True)
        p.add_argument('--workers', type=int)
    args = ap.parse_args(argv)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    if args.cmd == 'duel':
        duel(args.a, args.b, args.out, args.workers)
    else:
        trace(args.model, args.suite, args.games, args.out, args.workers)


if __name__ == '__main__':
    sys.exit(main())
