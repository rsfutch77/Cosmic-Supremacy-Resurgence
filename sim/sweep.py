"""
The fixed-goal sweep (docs/RL_Training_Plan.md, M2): every fixed strategy
against the scripted bots and against every other strategy, on the Single
Player galaxy, from both sides.

    server\\.venv\\Scripts\\python.exe -m sim.sweep [turns] [out.md]

A strategy is a list of (turn, Goals) the strategist switches to. A game's
margin, for the side that is scored, is +1 for holding the rival's homeworld
at the end while keeping its own, -1 for the reverse, and otherwise its share
of the two civs' citizens less a half (`outcome` says how this extends to more
civs). Dominance D is recorded at the midgame and at the end, to check whether
it ranks the civs the way the games end.

A war strategy fights the rival whose planet it has seen nearest home, and
aims at that rival's homeworld once seen, at its nearest seen planet before.
It waits for a sighting before declaring.
"""
import csv
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from . import baseline
from . import galaxies
from . import reward as rw
from . import strategy as sg
from .env import Env
from .warlike import Warlike

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GALAXY = os.path.join(ROOT, 'client', 'SinglePlayerGalaxy.dat')
HOMES = {191: 138, 195: 186}        # the Single Player galaxy's two capitals
TURNS = 300
WAR_TURNS = (60, 90, 120)


def strategies():
    """{name: [(turn, posture, line, at war)]}."""
    out = {}
    for posture in sg.POSTURES:
        for line in sg.LINES:
            out[f'{posture}/{line}'] = [(0, posture, line, False)]
    for posture, line in (('expand', 'hulls'), ('grow', 'economy'), ('balanced', 'weapons')):
        for t in WAR_TURNS:
            out[f'{posture}/{line} > war@{t}'] = [(0, posture, line, False),
                                                  (t, 'arm', 'weapons', True)]
    out['arm/weapons war'] = [(0, 'arm', 'weapons', True)]
    return out


BOTS = ('baseline', 'warlike')


class Scripted:
    """A Player that follows a strategy's schedule."""

    def __init__(self, civ, plan):
        self.player, self.plan = sg.Player(civ), plan

    def act(self, g):
        for turn, posture, line, war in self.plan:
            if g.turn >= turn:
                rival, target = foe(g, self.player) if war else (None, None)
                self.player.goals = sg.Goals(posture=posture, line=line, war=rival, mission=target)
        return self.player.act(g)


def foe(g, pl):
    """(rival, target planet) for a war strategy, from what the civ has seen:
    the rival it is at war with, or else the one whose planet lies nearest
    home; its homeworld once seen, its nearest seen planet before."""
    mine = [p for p in g.planets.values() if p.owner == pl.civ]
    if not mine:
        return None, None
    base = g.planets.get(g.homes.get(pl.civ))
    if base is None or base.owner != pl.civ:
        base = sg.rally(mine)
    seen = pl.seen_planets(g)
    theirs = sorted((math.dist(g.planets[oid].pos, base.pos), oid, owner)
                    for oid, (owner, _pop, _turn) in seen.items() if owner)
    if not theirs:
        return None, None
    rival = ([o for _d, _p, o in theirs if pl.at_war(g, o)] or [theirs[0][2]])[0]
    home = g.homes.get(rival)
    if home in seen and seen[home][0] == rival:
        return rival, home
    return rival, next(oid for _d, oid, o in theirs if o == rival)


def make(name, civ, plans):
    if name == 'baseline':
        return type('B', (), {'act': staticmethod(lambda g: baseline.act(g, civ))})()
    if name == 'warlike':
        return Warlike(civ, attack_turn=120, fighters=6, bombers=3, troopers=3)
    return Scripted(civ, plans[name])


def outcome(g, me):
    """The scored civ's margin: -1 if it lost its homeworld; otherwise its
    share of the civs' citizens above an even split, scaled to run from -0.5
    to +0.5, moved toward +1 by an equal step for each rival homeworld it
    holds. With two civs this is +1, -1 or the citizens' share less a half."""
    homes = g.homes
    if g.planets[homes[me]].owner != me:
        return -1.0
    k = len(homes)
    pop = {c: sum(len(p.citizens) for p in g.planets.values() if p.owner == c) for c in homes}
    total = sum(pop.values())
    share = pop[me] / total if total else 1 / k
    base = 0.5 * (share - 1 / k) / (1 - 1 / k)
    taken = sum(1 for c in homes if c != me and g.planets[homes[c]].owner == me)
    return base + (1 - base) * taken / (k - 1)


def play(job):
    """One game: (scored strategy, opponent, scored civ) -> a result row."""
    name, opponent, me, turns, plans = job
    them = 195 if me == 191 else 191
    env = Env(galaxies.source(GALAXY), horizon=turns, observe=False, reward=False)
    env.reset()
    sides = {me: make(name, me, plans), them: make(opponent, them, plans)}
    mid = None
    for _t in range(turns):
        env.step({c: s.act(env.g) for c, s in sides.items()})
        if env.g.turn == turns // 2:
            mid = rw.dominance(env.g, [me, them])
    g = env.g
    end = rw.dominance(g, [me, them])
    planets = {c: sum(1 for p in g.planets.values() if p.owner == c) for c in (me, them)}
    return {'strategy': name, 'opponent': opponent, 'civ': me,
            'margin': round(outcome(g, me), 4),
            'took_home': int(g.planets[HOMES[them]].owner == me),
            'lost_home': int(g.planets[HOMES[me]].owner != me),
            'planets': planets[me], 'their_planets': planets[them],
            'd_mid': round((mid or {}).get(me, 0.0), 4), 'their_d_mid': round((mid or {}).get(them, 0.0), 4),
            'd_end': round(end[me], 4), 'their_d_end': round(end[them], 4),
            'S': round(rw.strength(g, me)), 'T': round(rw.ground(g, me))}


def spearman(xs, ys):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    a, b = ranks(xs), ranks(ys)
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    var = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return cov / var if var else 0.0


def report(rows, plans, turns, seconds):
    names = list(plans)
    lines = [f'# M2: the fixed-goal sweep', '',
             f'Generated by `sim/sweep.py`: {len(rows)} games of {turns} turns on the Single Player '
             f'galaxy, every strategy from both sides{f", in {seconds:.0f} s" if seconds else ""}. Margin is +1 for holding '
             f'the rival\'s homeworld and one\'s own at the end, -1 for the reverse, otherwise the '
             f'share of the two civs\' citizens less a half.', '']

    def mean(xs):
        return sum(xs) / len(xs) if xs else 0.0

    table = {}
    for n in names:
        mine = [r for r in rows if r['strategy'] == n]
        table[n] = {
            'baseline': mean([r['margin'] for r in mine if r['opponent'] == 'baseline']),
            'warlike': mean([r['margin'] for r in mine if r['opponent'] == 'warlike']),
            'field': mean([r['margin'] for r in mine if r['opponent'] in plans]),
            'took': sum(r['took_home'] for r in mine if r['opponent'] in plans),
            'lost': sum(r['lost_home'] for r in mine if r['opponent'] in plans),
            'games': sum(1 for r in mine if r['opponent'] in plans),
        }
    lines += ['## Strategies, best first against the field', '',
              '| Strategy | vs baseline | vs warlike | vs the field | took home | lost home |',
              '|---|---|---|---|---|---|']
    for n in sorted(names, key=lambda n: -table[n]['field']):
        t = table[n]
        lines.append(f"| {n} | {t['baseline']:+.2f} | {t['warlike']:+.2f} | {t['field']:+.2f} | "
                     f"{t['took']} of {t['games']} | {t['lost']} of {t['games']} |")
    field = [r for r in rows if r['opponent'] in plans and r['strategy'] != r['opponent']]
    sides = {c: mean([r['margin'] for r in field if r['civ'] == c]) for c in sorted({r['civ'] for r in field})}
    lines += ['', '## The two seats', '',
              'Mean margin against the field by the civ played: ' +
              ', '.join(f'{c} {m:+.2f}' for c, m in sides.items()) + '.', '']
    lines += ['## Does D rank the civs the way the games end?', '']

    def at_war(n):
        return n in plans and any(war for *_x, war in plans[n])

    def agreement(rs, when):
        pairs = [(r[when] - r['their_' + when], r['margin']) for r in rs]
        pairs = [(d, m) for d, m in pairs if d and m]
        return sum(1 for d, m in pairs if (d > 0) == (m > 0)), len(pairs)

    groups = (('every game', field),
              ('a side went to war', [r for r in field if at_war(r['strategy']) or at_war(r['opponent'])]),
              ('a homeworld fell', [r for r in field if r['took_home'] or r['lost_home']]),
              ('both at peace', [r for r in field if not at_war(r['strategy']) and not at_war(r['opponent'])]))
    lines += ['| Games | count | higher D at the midgame ends ahead | higher D at the end ends ahead |',
              '|---|---|---|---|']
    for label, rs in groups:
        cells = []
        for when in ('d_mid', 'd_end'):
            a, n = agreement(rs, when)
            cells.append(f'{a} of {n} ({100 * a / max(1, n):.0f}%)')
        lines.append(f'| {label} | {len(rs)} | {cells[0]} | {cells[1]} |')
    lines.append('')
    for when in ('d_mid', 'd_end'):
        rho = spearman([r[when] - r['their_' + when] for r in field], [r['margin'] for r in field])
        label = 'midgame' if when == 'd_mid' else 'end'
        lines.append(f'- Rank correlation of the D difference at the {label} with the margin: {rho:+.2f}')
    conquests = [r for r in field if r['took_home']]
    if conquests:
        higher = sum(1 for r in conquests if r['d_mid'] > r['their_d_mid'])
        lines.append(f'- **Conquests:** {len(conquests)} games ended with a homeworld taken; the '
                     f'conqueror had the higher D at the midgame in {higher}')
    lines.append('')
    return '\n'.join(lines)


def from_csv(path):
    rows = list(csv.DictReader(open(path)))
    for r in rows:
        for k in ('margin', 'd_mid', 'their_d_mid', 'd_end', 'their_d_end'):
            r[k] = float(r[k])
        for k in ('took_home', 'lost_home', 'planets', 'their_planets', 'civ', 'S', 'T'):
            r[k] = int(r[k])
    return rows


def main():
    plans = strategies()
    csv_path = os.path.join(ROOT, 'sim', 'corpus', 'm2_sweep.csv')
    if sys.argv[1:2] == ['report']:
        # Rewrite the report from the last run's results without replaying.
        out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'docs', 'M2_Sweep.md')
        text = report(from_csv(csv_path), plans, TURNS, 0)
        open(out, 'w', encoding='utf-8').write(text)
        print(text)
        return
    turns = int(sys.argv[1]) if len(sys.argv) > 1 else TURNS
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'docs', 'M2_Sweep.md')
    jobs = [(n, opp, civ, turns, plans) for n in plans for opp in list(BOTS) + list(plans)
            for civ in (191, 195)]
    t0 = time.time()
    workers = max(1, (os.cpu_count() or 2) - 2)
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(play, jobs, chunksize=4))
    seconds = time.time() - t0
    with open(csv_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    text = report(rows, plans, turns, seconds)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(text)
    print(text)


if __name__ == '__main__':
    main()
