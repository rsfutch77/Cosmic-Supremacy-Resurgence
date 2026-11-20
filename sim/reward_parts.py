"""
Where a model's training reward comes from, split into parts, over its won and
lost games.

    py -3.14 -m sim.reward_parts MODEL [--suites SUITE ...] [--png PATH]
    py -3.14 -m sim.reward_parts --again PARTS.json [--png PATH]

MODEL is a run (its best.npz), a .npz path, or `yardstick`. The games are the
assessment suites' (sim/assess.py), all of them unless --suites names some,
played as assessment plays them. Each game's reward is rebuilt as sim/learn.py
pays it, a step every STRATEGY_EVERY turns of gamma x D next less D now and a
last step of the margin less D now, and every step is split into parts:

- Citizens' share, own security, rivals' security: the change in D, which is
  the civ's share of the citizens times its security over the sum of every
  civ's, split between those three factors exactly (each factor's Shapley
  share of the product's change). Rivals' security is the sum: when rivals
  grow less secure it falls and D rises.
- Discount: gamma x D next less D next, a small cost on every step.
- Final margin: sim/sweep.py's outcome at the end.
- Shaping paid back: less D at the last step, which cancels the shaping.

A part's reward in a game is the sum of its positive pieces, its penalty the
sum of its negative ones. The chart shows their means over won games (margin
above 0) and lost games (below 0); the parts of a game sum to its reward. The
results are saved as a .json in sim/corpus/reward_parts/ beside the chart.
"""
import argparse
import json
import os

from . import pool as pools  # noqa: F401  (before numpy: it limits numpy's threads)
from . import assess
from . import film
from . import galaxies
from . import learn
from . import reward as rw
from .env import Env

OUT = os.path.join(os.path.dirname(learn.OUT), 'reward_parts')
PARTS = ('citizens', 'security', 'rivals', 'discount', 'margin', 'payback')
LABELS = {'citizens': "Citizens' share", 'security': 'Own security', 'rivals': "Rivals' security",
          'discount': 'Discount', 'margin': 'Final margin', 'payback': 'Shaping paid back'}
COLOURS = ('#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300')  # one hue a part
INK, MUTED, GRID, BASE, SURFACE = '#0b0b0b', '#898781', '#e1e0d9', '#c3c2b7', '#fcfcfb'


def factors(g, me):
    """(share, security, sum) with D = share x security / sum, as
    reward.dominance builds it for the civ `me`."""
    everyone = list(g.civs)
    alive = {c for c in everyone if any(p.owner == c for p in g.planets.values())
             or any(x.owner == c for x in g.ships.values())}
    people = {c: sum(len(p.citizens) for p in g.planets.values() if p.owner == c) + rw.EPSILON
              for c in everyone}
    total = sum(people[c] for c in alive) or 1.0
    space = {c: rw.strength(g, c) + rw.surge(g, c) for c in alive}
    troops = {c: rw.ground(g, c) if rw.can_land(g, c) else 0.0 for c in alive}
    secure = {}
    for b in alive:
        secure[b] = 1.0
        for a in alive:
            if a != b:
                secure[b] *= 1.0 - rw.threat(g, a, b, space[a], troops[a])
    norm = sum(people[c] / total * secure[c] for c in alive) or 1.0
    if me not in alive:
        return 0.0, 0.0, norm
    return people[me] / total, secure[me], norm


def shapley(before, after):
    """Each factor's share of the change in their product, for three factors."""
    (a0, b0, c0), (a1, b1, c1) = before, after
    da, db, dc = a1 - a0, b1 - b0, c1 - c0
    return (da * ((b0 * c0 + b1 * c1) / 3 + (b0 * c1 + b1 * c0) / 6),
            db * ((a0 * c0 + a1 * c1) / 3 + (a0 * c1 + a1 * c0) / 6),
            dc * ((a0 * b0 + a1 * b1) / 3 + (a0 * b1 + a1 * b0) / 6))


def game(job):
    """One game: its margin and each part's reward and penalty."""
    civs = sorted(galaxies.of(job['galaxy']).civs)
    me = civs[job['seat'] % len(civs)]
    turns = job.get('turns', learn.TURNS)
    start = Env(galaxies.of(job['galaxy']), horizon=turns, observe=False, reward=False)
    start.reset()
    seen = [factors(start.g, me)]

    def watch(g, _sides, _me):
        if g.turn % learn.STRATEGY_EVERY == 0 and g.turn < turns:
            seen.append(factors(g, me))

    r = learn.play(job, watch=watch)
    # D's three factors as share, security and 1 / sum, so D is their product.
    fs = [(s, sec, 1.0 / n) for s, sec, n in seen]
    phi = [a * b * c for a, b, c in fs]
    pieces = {k: [] for k in PARTS}
    for i in range(len(fs) - 1):
        for k, v in zip(('citizens', 'security', 'rivals'), shapley(fs[i], fs[i + 1])):
            pieces[k].append(v)
        pieces['discount'].append((learn.GAMMA - 1) * phi[i + 1])
    pieces['margin'].append(r['margin'])
    pieces['payback'].append(-phi[-1])
    paid = [learn.GAMMA * phi[i + 1] - phi[i] for i in range(len(phi) - 1)] + [r['margin'] - phi[-1]]
    total = sum(sum(v) for v in pieces.values())
    assert abs(total - sum(paid)) < 1e-9, (total, sum(paid))
    return dict(margin=r['margin'], reward=sum(paid),
                gain={k: sum(x for x in v if x > 0) for k, v in pieces.items()},
                loss={k: sum(x for x in v if x < 0) for k, v in pieces.items()})


def means(games):
    """{part: (mean reward, mean penalty)} over the games."""
    n = max(1, len(games))
    return {k: (sum(gm['gain'][k] for gm in games) / n, sum(gm['loss'][k] for gm in games) / n)
            for k in PARTS}


def draw(result, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    won = [gm for gm in result['games'] if gm['margin'] > 0]
    lost = [gm for gm in result['games'] if gm['margin'] < 0]
    sides = {'won': (won, means(won)), 'lost': (lost, means(lost))}
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.5), facecolor=SURFACE)
    top = max(m[k][0] for _g, m in sides.values() for k in PARTS) or 1.0
    bottom = min(m[k][1] for _g, m in sides.values() for k in PARTS) or -1.0
    labels = [LABELS[k] for k in PARTS]
    for col, side in enumerate(('won', 'lost')):
        games, m = sides[side]
        for row, (what, idx, lim) in enumerate((('Reward', 0, (0, top * 1.25)),
                                                ('Penalty', 1, (bottom * 1.25, 0)))):
            ax = axes[row][col]
            ax.set_facecolor(SURFACE)
            values = [m[k][idx] for k in PARTS]
            ys = range(len(PARTS))
            ax.barh(ys, values, color=COLOURS, height=0.62, edgecolor=SURFACE, linewidth=2)
            for y, v in zip(ys, values):
                if v:
                    ax.text(v, y, f' {v:+.3f} ' if row else f' {v:.3f} ', va='center',
                            ha='left' if v >= 0 else 'right', fontsize=8, color=INK)
            ax.set_xlim(*lim)
            ax.set_yticks(list(ys))
            ax.set_yticklabels(labels if col == 0 else [''] * len(PARTS), fontsize=9, color=INK)
            ax.invert_yaxis()
            ax.axvline(0, color=BASE, linewidth=1)
            ax.grid(axis='x', color=GRID, linewidth=0.6)
            ax.set_axisbelow(True)
            for s in ('top', 'right', 'left'):
                ax.spines[s].set_visible(False)
            ax.spines['bottom'].set_color(BASE)
            ax.tick_params(colors=MUTED, labelsize=8, length=0)
            for t in ax.get_yticklabels():
                t.set_color(INK)
            mean = sum(gm['reward'] for gm in games) / max(1, len(games))
            ax.set_title(f'{what} a game, {side} games ({len(games)}; net {mean:+.3f} a game)',
                         fontsize=10, loc='left', color=INK)
    where = ('every assessment suite' if result['suites'] == list(assess.suites())
             else '; '.join(result['suites']))
    fig.suptitle(f"{result['model']}: training reward by part, {len(result['games'])} games, {where}",
                 fontsize=11, color=INK, x=0.01, ha='left')
    fig.tight_layout()
    fig.savefig(path, dpi=110, facecolor=SURFACE)
    plt.close(fig)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description='A model\'s training reward split into parts.')
    ap.add_argument('model', nargs='?', help='a run, a .npz, or yardstick')
    ap.add_argument('--suites', nargs='+', default=list(assess.suites()), metavar='SUITE')
    ap.add_argument('--png', help='the chart\'s path; beside the .json by default')
    ap.add_argument('--again', metavar='PARTS.json', help='draw saved results again')
    args = ap.parse_args(argv)
    if args.again:
        with open(args.again) as f:
            result = json.load(f)
        base = args.again[:-len('.json')]
    else:
        if not args.model:
            ap.error('a model, or --again')
        learner, label, _saved = film.model_of(args.model)
        jobs = [j for s in args.suites for j in assess.jobs_for(learner, s)]
        with pools.pool() as pool:
            games = list(pool.map(game, jobs, chunksize=2))
        result = dict(model=label, suites=args.suites, games=games)
        os.makedirs(OUT, exist_ok=True)
        base = os.path.join(OUT, label.replace(' ', '_'))
        with open(base + '.json', 'w') as f:
            json.dump(result, f)
    print(draw(result, args.png or base + '.png'))
    for side, keep in (('won', lambda m: m > 0), ('lost', lambda m: m < 0)):
        games = [gm for gm in result['games'] if keep(gm['margin'])]
        print(f'{side}: {len(games)} games, ' + ', '.join(
            f'{LABELS[k]} {g:+.3f} / {lo:+.3f}' for k, (g, lo) in means(games).items()))


if __name__ == '__main__':
    main()
