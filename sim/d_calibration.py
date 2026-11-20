"""
How well dominance's threat predicts the planets civs lose.

    py -3.14 -m sim.d_calibration MODEL [--suites SUITE ...]
    py -3.14 -m sim.d_calibration --again CALIBRATION.npz
    py -3.14 -m sim.d_calibration --fit CALIBRATION.npz [...] [--test CALIBRATION.npz ...]

MODEL is a run (its best.npz), a .npz path, or `yardstick`. The games are the
assessment suites' (sim/assess.py), all of them unless --suites names some,
played as assessment plays them. Every STRATEGY_EVERY turns each ordered pair
of living civs (a, b) is a sample: reward.threat(a, b), the share of b's
citizens a would take at war, against the share a does take within the next K
turns, counted by the citizens on b's planets at the sample's turn. Each civ's
security is checked the same way against the share every rival together takes.
Samples whose window runs past the game's end are left out.

Planets fall only at war, so the samples are also reported at war by the
window's end. The last table is how each civ ends: holding a planet, holding
its homeworld, and its citizens over its most at any turn. The results are
saved as a .npz in sim/corpus/d_calibration/.

--fit refits reward.THREAT_BIAS and THREAT_SLOPE from saved samples: a
logistic on the logit of reward.capability, over the pairs at war at the
sample's turn, to the share taken within reward.THREAT_TURNS. --test reports
the fit's reliability on other samples, the fitted ones by default.
"""
import argparse
import os

from . import pool as pools  # noqa: F401  (before numpy: it limits numpy's threads)
from . import assess
from . import combat
from . import film
from . import galaxies
from . import learn
from . import reward as rw
from .env import Env

import numpy as np

OUT = os.path.join(os.path.dirname(learn.OUT), 'd_calibration')
HORIZONS = (10, 35, 100)            # turns a sample's window runs; 35 is reward.K_TURNS
BINS = (0.0, 1e-9, 0.02, 0.05, 0.1, 0.2, 0.4, 1.0 + 1e-9)   # threat bins; the first holds exactly 0
WINDOW = tuple(f'{x}_{k}' for x in ('war', 'taken', 'home') for k in HORIZONS)
PAIR = ('turn', 'civs', 'a_learner', 'b_learner', 'threat', 'capability', 'war') + WINDOW
CIV = ('turn', 'civs', 'learner', 'danger', 'war') + WINDOW
END = ('civs', 'learner', 'alive', 'home', 'kept')


def alive_civs(g):
    return [c for c in g.civs if any(p.owner == c for p in g.planets.values())
            or any(s.owner == c for s in g.ships.values())]


def snapshot(g):
    """The turn, planet owners and citizens, and every ordered pair's
    capability, threat and war."""
    alive = alive_civs(g)
    space = {c: rw.strength(g, c) + rw.surge(g, c) for c in alive}
    troops = {c: rw.ground(g, c) if rw.can_land(g, c) else 0.0 for c in alive}
    owners = {oid: p.owner for oid, p in g.planets.items() if p.owner}
    people = {oid: len(p.citizens) for oid, p in g.planets.items() if p.owner}
    able = {(a, b): rw.capability(g, a, b, space[a], troops[a]) for a in alive for b in alive if a != b}
    threat = {k: rw.calibrated(v) for k, v in able.items()}
    war = {(a, b): g.civs[a].stances.get(b) == combat.WAR for a, b in threat}
    return dict(turn=g.turn, owners=owners, people=people, capability=able, threat=threat, war=war)


def game(job):
    """One game's pair, civ and end samples, each a list of rows."""
    g0 = galaxies.of(job['galaxy'])
    civs = sorted(g0.civs)
    me = civs[job['seat'] % len(civs)]
    turns = job.get('turns', learn.TURNS)
    start = Env(g0, horizon=turns, observe=False, reward=False)
    start.reset()
    snaps = [snapshot(start.g)]
    homes = dict(start.g.homes)
    owners = {oid: p.owner for oid, p in start.g.planets.items()}
    peak = {c: sum(len(p.citizens) for p in start.g.planets.values() if p.owner == c) for c in civs}
    now = dict(peak)
    falls = []                      # (turn, planet, old owner, new owner), civ to civ only

    def watch(g, _sides, _me):
        for oid, p in g.planets.items():
            if p.owner != owners[oid]:
                if owners[oid] and p.owner:
                    falls.append((g.turn, oid, owners[oid], p.owner))
                owners[oid] = p.owner
        for c in civs:
            now[c] = sum(len(p.citizens) for p in g.planets.values() if p.owner == c)
            peak[c] = max(peak[c], now[c])
        if g.turn % learn.STRATEGY_EVERY == 0 and g.turn < turns:
            snaps.append(snapshot(g))

    learn.play(job, watch=watch)
    alive_end = set(owners.values())
    n = len(civs)
    pairs, civ_rows = [], []
    for s in snaps:
        t = s['turn']
        held = {}
        for oid, o in s['owners'].items():
            held.setdefault(o, []).append(oid)
        windows = [t + k for k in HORIZONS]
        if windows[0] > turns:
            continue
        first = {}                  # planet -> (turn, captor) of its first fall after t
        for turn, oid, _old, new in falls:
            if turn > t and oid not in first:
                first[oid] = (turn, new)
        war_by = {}
        for k in HORIZONS:
            later = [x for x in snaps if x['turn'] <= t + k]
            war_by[k] = later[-1]['war']
        for b, mine in held.items():
            total = sum(s['people'][oid] for oid in mine)
            if not total or b not in civs:
                continue
            danger = 1.0
            any_war = {k: False for k in HORIZONS}
            war_now = False
            any_taken = {k: 0.0 for k in HORIZONS}
            any_home = {k: 0 for k in HORIZONS}
            for a in civs:
                if a == b or (a, b) not in s['threat']:
                    continue
                th = s['threat'][a, b]
                danger *= 1.0 - th
                wars, taken, home = [], [], []
                for k, w in zip(HORIZONS, windows):
                    lost = [oid for oid in mine if oid in first and first[oid][0] <= w and first[oid][1] == a]
                    share = sum(s['people'][oid] for oid in lost) / total
                    hit = int(homes.get(b) in lost)
                    taken.append(share if w <= turns else np.nan)
                    home.append(hit if w <= turns else np.nan)
                    any_taken[k] += share
                    any_home[k] = max(any_home[k], hit)
                    war = war_by[k].get((a, b), False)
                    wars.append(war)
                    any_war[k] = any_war[k] or war
                war_now = war_now or s['war'][a, b]
                pairs.append((t, n, a == me, b == me, th, s['capability'][a, b], s['war'][a, b],
                              *wars, *taken, *home))
            civ_rows.append((t, n, b == me, 1.0 - danger, war_now, *[any_war[k] for k in HORIZONS],
                             *[any_taken[k] if w <= turns else np.nan for k, w in zip(HORIZONS, windows)],
                             *[any_home[k] if w <= turns else np.nan for k, w in zip(HORIZONS, windows)]))
    ends = []
    for c in civs:
        ends.append((n, c == me, c in alive_end, int(owners.get(homes.get(c)) == c),
                     now[c] / peak[c] if peak[c] else 0.0))
    return dict(pairs=pairs, civs=civ_rows, ends=ends)


def auc(score, hit):
    """The chance a sample that lost a planet scored above one that did not,
    ties counting a half."""
    pos, neg = score[hit], score[~hit]
    if not len(pos) or not len(neg):
        return float('nan')
    order = np.argsort(np.concatenate([pos, neg]), kind='mergesort')
    allv = np.concatenate([pos, neg])[order]
    ranks = np.empty(len(allv))
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1] == allv[i]:
            j += 1
        ranks[i:j + 1] = (i + j) / 2 + 1
        i = j + 1
    r = np.empty(len(allv))
    r[order] = ranks
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def table(pred, war, taken, home, label):
    """Rows of the calibration table for one horizon."""
    lines = [f'| {label} | samples | at war | mean predicted | share taken | taken at war | '
             f'any taken at war | homeworld fell | share of all losses |',
             '|---|---|---|---|---|---|---|---|---|']
    keep = ~np.isnan(taken)
    pred, war, taken, home = pred[keep], war[keep], taken[keep], home[keep]
    everything = taken.sum() or 1.0
    for lo, hi in zip(BINS, BINS[1:]):
        m = (pred >= lo) & (pred < hi)
        if not m.any():
            continue
        w = m & war
        name = '0' if hi <= 1e-9 else f'{max(lo, 0):.2f} to {min(hi, 1):.2f}'
        at_war = f'{taken[w].mean():.3f} | {(taken[w] > 0).mean():.1%}' if w.any() else '- | -'
        lines.append(f'| {name} | {m.sum()} | {war[m].mean():.0%} | {pred[m].mean():.3f} | '
                     f'{taken[m].mean():.3f} | {at_war} | '
                     f'{int(np.nansum(home[m]))} | {taken[m].sum() / everything:.0%} |')
    w = war.astype(bool)
    lines.append('')
    lines.append(f'Rank agreement (AUC) of {label.lower()} with a planet taken: '
                 f'{auc(pred, taken > 0):.3f} over every sample, '
                 f'{auc(pred[w], taken[w] > 0):.3f} at war.')
    return lines


def report(data, model):
    pairs, civ, ends = data['pairs'], data['civs'], data['ends']
    col = {k: i for i, k in enumerate(PAIR)}
    ccol = {k: i for i, k in enumerate(CIV)}
    out = [f'# D calibration: {model}', '',
           f'{len(pairs)} pair samples and {len(civ)} civ samples, a sample every '
           f'{learn.STRATEGY_EVERY} turns.', '']
    for k in HORIZONS:
        out += [f'## Within {k} turns', '', '### Threat of a on b, against the share of b\'s citizens a takes', '']
        out += table(pairs[:, col['threat']], pairs[:, col[f'war_{k}']].astype(bool),
                     pairs[:, col[f'taken_{k}']], pairs[:, col[f'home_{k}']], 'Threat')
        out += ['', '### 1 less security, against the share every rival together takes', '']
        out += table(civ[:, ccol['danger']], civ[:, ccol[f'war_{k}']].astype(bool),
                     civ[:, ccol[f'taken_{k}']], civ[:, ccol[f'home_{k}']], 'Danger')
        out.append('')
    ecol = {k: i for i, k in enumerate(END)}
    out += ['## How civs end', '', '| Civ | civs | games | alive | homeworld held | citizens at the end over peak |',
            '|---|---|---|---|---|---|']
    for who, flag in (('learner', 1), ('others', 0)):
        for n in (2, 3, 4):
            m = (ends[:, ecol['learner']] == flag) & (ends[:, ecol['civs']] == n)
            if m.any():
                e = ends[m]
                out.append(f'| {who} | {n} | {m.sum()} | {e[:, ecol["alive"]].mean():.1%} | '
                           f'{e[:, ecol["home"]].mean():.1%} | {e[:, ecol["kept"]].mean():.2f} |')
    return '\n'.join(out) + '\n'


def at_war(paths):
    """(capability, share taken within THREAT_TURNS) of the pairs at war at
    the sample's turn with some capability, over saved samples."""
    pairs = np.concatenate([np.load(p, allow_pickle=False)['pairs'] for p in paths])
    col = {k: i for i, k in enumerate(PAIR)}
    taken = pairs[:, col[f'taken_{rw.THREAT_TURNS}']]
    able = pairs[:, col['capability']]
    keep = ~np.isnan(taken) & (pairs[:, col['war']] == 1) & (able > 0)
    return able[keep], taken[keep]


def logit(c):
    c = np.clip(c, rw.CAPABILITY_CLIP, 1 - rw.CAPABILITY_CLIP)
    return np.log(c / (1 - c))


def fit(able, taken):
    """(bias, slope) of the logistic on logit(capability) that best predicts
    the share taken, by Newton's method on the fractional log-likelihood."""
    x = np.stack([np.ones(len(able)), logit(able)], 1)
    b = np.array([-4.0, 0.5])
    for _ in range(50):
        p = 1 / (1 + np.exp(-(x @ b)))
        step = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x, x.T @ (taken - p))
        b += step
        if np.abs(step).max() < 1e-9:
            break
    return float(b[0]), float(b[1])


def reliability(pred, taken):
    """Rows comparing the mean prediction with the mean share taken, by
    quantile of the prediction."""
    edges = np.quantile(pred, (0, 0.5, 0.8, 0.9, 0.95, 0.99, 1))
    lines = [f'Mean predicted {pred.mean():.4f}, taken {taken.mean():.4f}, '
             f'AUC {auc(pred, taken > 0):.3f}, {len(pred)} samples.', '',
             '| Predicted | samples | mean predicted | mean taken |', '|---|---|---|---|']
    for lo, hi in zip(edges, edges[1:]):
        m = (pred >= lo) & (pred <= hi)
        lines.append(f'| {lo:.3f} to {hi:.3f} | {m.sum()} | {pred[m].mean():.4f} | {taken[m].mean():.4f} |')
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description='How well dominance predicts the planets civs lose.')
    ap.add_argument('model', nargs='?', help='a run, a .npz, or yardstick')
    ap.add_argument('--suites', nargs='+', default=list(assess.suites()), metavar='SUITE')
    ap.add_argument('--again', metavar='CALIBRATION.npz', help='report saved results again')
    ap.add_argument('--fit', nargs='+', metavar='CALIBRATION.npz', help='refit threat from saved samples')
    ap.add_argument('--test', nargs='+', metavar='CALIBRATION.npz', help='samples to check the fit on')
    args = ap.parse_args(argv)
    if args.fit:
        bias, slope = fit(*at_war(args.fit))
        able, taken = at_war(args.test or args.fit)
        pred = 1 / (1 + np.exp(-(bias + slope * logit(able))))
        now = np.array([rw.calibrated(c) for c in able])
        print('\n'.join([f'THREAT_BIAS = {bias:.3f}', f'THREAT_SLOPE = {slope:.3f}', '',
                         'The fit:'] + reliability(pred, taken) +
                        ['', 'reward.threat as it stands:'] + reliability(now, taken)))
        return
    if args.again:
        data = dict(np.load(args.again, allow_pickle=False))
        model = str(data.pop('model'))
        base = args.again[:-len('.npz')]
    else:
        if not args.model:
            ap.error('a model, or --again')
        learner, model, _saved = film.model_of(args.model)
        jobs = [j for s in args.suites for j in assess.jobs_for(learner, s)]
        with pools.pool() as pool:
            games = list(pool.map(game, jobs, chunksize=2))
        data = {k: np.array([row for gm in games for row in gm[k]], dtype=float)
                for k in ('pairs', 'civs', 'ends')}
        os.makedirs(OUT, exist_ok=True)
        base = os.path.join(OUT, model.replace(' ', '_'))
        np.savez_compressed(base + '.npz', model=model, **data)
    text = report(data, model)
    with open(base + '.md', 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print(text)


if __name__ == '__main__':
    main()
