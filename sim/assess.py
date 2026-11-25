"""
Judging trained strategists on galaxies their runs never played
(docs/RL_Training_Plan.md, section 6).

    py -3.14 -m sim.assess RUN [RUN ...] [--base RUN RUN]
    py -3.14 -m sim.assess --models PATH.npz [PATH.npz ...]
    py -3.14 -m sim.assess --replay PATH.npz|yardstick [...]

Each run's best and last models and the yardstick strategy play the same
greedy games: ASSESS_GALAXIES drawn galaxies from learn.ASSESS_SEED, the
Single Player galaxy from both seats and the client-built galaxies
(sim/client_galaxies.py) from both seats, against the training field and against
the held-out strategies, and the hard matches. The pick goes by the hard score.

The hard matches are the ones a learner finds hardest, as gsbp judged by Red
against the general and Blue against the passive side: BadGuy's seat of the
Single Player galaxy against the yardstick, both seats there against the
turtle (a civ that defends and never builds a fleet), and HARD_GALAXIES drawn
galaxies with every rival the yardstick, as many with every rival the turtle,
and as many with every rival the reactive heuristic (sim/heuristic.py), which
also plays BadGuy's seat of the Single Player galaxy.

With --base, the two named runs are the same settings on different seeds, and
the gap between their best models' hard scores is the bar: a run beats the
base only by more than that.

Every model's results are saved beside it (`.assess.json`, the yardstick's in
the models folder) with the code stamp, and --replay plays those games again:
under the same stamp every game must end as it did, and under a new one the
changed games show what the code change moved.
"""
import argparse
import json
import os

from . import learn
from . import pool as pools
from . import sweep

import numpy as np

ASSESS_GALAXIES = 100
HARD_GALAXIES = 20
HARD_SEED = learn.ASSESS_SEED + (1 << 16)
TURTLE = 'defend/defence'
HEURISTIC = 'reactive'              # the strategist's equal in section 8's rounds
BADGUY_SEAT = 1                     # 195, the second civ in id order
YARDSTICK_FILE = os.path.join(learn.OUT, 'yardstick.assess.json')


def suites():
    """{name: (kind, opponent names, extra)} in report order."""
    field, held = list(sweep.strategies()), list(learn.HELD_OUT)
    return {'field, drawn': ('drawn', field), 'field, source': ('source', field),
            'field, client': ('client', field),
            'held out, drawn': ('drawn', held), 'held out, source': ('source', held),
            'held out, client': ('client', held), 'hard': ('hard', None)}


def hard_jobs(learner):
    def job(opps, galaxy, seat):
        return dict(learner=learner, opponents=opps, galaxy=galaxy, seat=seat, seed=0,
                    sample=False, record=False)
    jobs = [job([learn.YARDSTICK], None, BADGUY_SEAT)] + [job([TURTLE], None, s) for s in (0, 1)]
    for k, rival in enumerate((learn.YARDSTICK, TURTLE, HEURISTIC)):
        for i in range(HARD_GALAXIES):
            seed = HARD_SEED + k * HARD_GALAXIES + i
            jobs.append(job([rival], seed, int(np.random.default_rng(seed).integers(4))))
    return jobs + [job([HEURISTIC], None, BADGUY_SEAT)]


def jobs_for(learner, suite):
    kind, names = suites()[suite]
    if kind == 'hard':
        return hard_jobs(learner)
    return learn.judge_jobs(learner, names, kind, learn.ASSESS_SEED, ASSESS_GALAXIES)


def summary(label, rows):
    by = {}
    for r in rows:
        by.setdefault(r['civs'], []).append(r['margin'])
    civs = ', '.join(f'{k} civs {np.mean(v):+.2f} ({len(v)})' for k, v in sorted(by.items()))
    return (f'{label}: {np.mean([r["margin"] for r in rows]):+.3f}, won '
            f'{sum(r["margin"] > 0 for r in rows)} of {len(rows)}, citizens taken '
            f'{sum(r.get("pop_taken", 0) for r in rows)}, lost {sum(r.get("pop_lost", 0) for r in rows)}, '
            f'homeworlds taken '
            f'{sum(r["took"] for r in rows)}, lost {sum(r["lost"] for r in rows)}, planets captured '
            f'{sum(r.get("captured", 0) for r in rows)}; {civs}')


def assess_one(label, learner, pool, path):
    """Play every suite, print it, save the results to `path`; the hard score."""
    print(label, flush=True)
    results = {'stamp': learn.stamp(), 'suites': {}}
    for suite in suites():
        rows = list(pool.map(learn.play, jobs_for(learner, suite), chunksize=2))
        results['suites'][suite] = [{k: r[k] for k in ('margin', 'took', 'lost', 'captured', 'civs',
                                                       'pop_taken', 'pop_lost')}
                                    for r in rows]
        print('  ' + summary(suite, rows), flush=True)
    results['hard'] = float(np.mean([r['margin'] for r in results['suites']['hard']]))
    with open(path, 'w') as f:
        json.dump(results, f)
    return results['hard']


def models_of(run):
    out = os.path.join(learn.OUT, run)
    return [(f'{run} {name}', os.path.join(out, name + '.npz')) for name in ('best', 'last')
            if os.path.exists(os.path.join(out, name + '.npz'))]


def saved(path):
    return YARDSTICK_FILE if path == 'yardstick' else path[:-len('.npz')] + '.assess.json'


def assess(models, base=None):
    hard = {}
    with pools.pool() as pool:
        for label, path in models + [(learn.YARDSTICK, 'yardstick')]:
            learner = learn.YARDSTICK if path == 'yardstick' else learn.load(path)
            hard[label] = assess_one(label, learner, pool, saved(path))
    print('\nhard score')
    for label, h in sorted(hard.items(), key=lambda kv: -kv[1]):
        print(f'  {h:+.3f}  {label}')
    if base:
        a, b = (hard.get(f'{r} best') for r in base)
        if a is None or b is None:
            print('a base run has no best model')
            return hard
        bar = abs(a - b)
        mean = (a + b) / 2
        print(f'\nbase {base[0]} and {base[1]}: {a:+.3f} and {b:+.3f}, bar {bar:.3f} over their mean {mean:+.3f}')
        for label, h in hard.items():
            if label.endswith(' best') and label.split(' ')[0] not in base:
                verdict = 'beats the base' if h > mean + bar else 'within the noise'
                print(f'  {label}: {h - mean:+.3f}, {verdict}')
    return hard


def replay(path):
    """Play a saved assessment's games again and compare them game by game."""
    with open(saved(path)) as f:
        before = json.load(f)
    learner = learn.YARDSTICK if path == 'yardstick' else learn.load(path)
    now = learn.stamp()
    changed = total = 0
    with pools.pool() as pool:
        for suite, rows in before['suites'].items():
            again = list(pool.map(learn.play, jobs_for(learner, suite), chunksize=2))
            for i, (a, b) in enumerate(zip(rows, again)):
                total += 1
                if (a['margin'], a['took'], a['lost']) != (b['margin'], b['took'], b['lost']):
                    changed += 1
                    print(f'  {suite} game {i}: margin {a["margin"]:+.4f} -> {b["margin"]:+.4f}, '
                          f'took {a["took"]} -> {b["took"]}, lost {a["lost"]} -> {b["lost"]}')
    same = before['stamp'] == now
    print(f'{path}: {changed} of {total} games changed; stamp {before["stamp"]} '
          f'{"unchanged" if same else "now " + now}')
    if same and changed:
        print('  the code is the same, so a changed game means play is not deterministic')
    return changed


def main(argv=None):
    ap = argparse.ArgumentParser(description='Judge trained strategists on fresh galaxies.')
    ap.add_argument('runs', nargs='*')
    ap.add_argument('--base', nargs=2, metavar='RUN', help='two seeds of the base settings')
    ap.add_argument('--models', nargs='+', default=[], metavar='PATH')
    ap.add_argument('--replay', nargs='+', default=[], metavar='PATH')
    args = ap.parse_args(argv)
    if args.replay:
        bad = sum(replay(p) for p in args.replay)
        raise SystemExit(1 if bad else 0)
    runs = list(args.runs) + [r for r in (args.base or []) if r not in args.runs]
    models = [m for r in runs for m in models_of(r)] + [(p, p) for p in args.models]
    assess(models, args.base)


if __name__ == '__main__':
    main()
