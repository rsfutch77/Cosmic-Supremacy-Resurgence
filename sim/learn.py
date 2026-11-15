"""
The learned strategist and its training (docs/RL_Training_Plan.md, M3).

    py -3.14 -m sim.learn train RUN [iterations]
    py -3.14 -m sim.learn judge MODEL [MODEL ...]

Numpy only, so it runs on Python 3.14; the server venv has no numpy.

Every STRATEGY_EVERY turns the strategist picks each goal head in turn
(posture, research line, war, mission). One small network scores every
option of every head: score(x) = w2 . tanh(W1 x + b1), x the state's features,
the head and the option's own features, and the option is drawn from the
scores' softmax while training and taken greedily in play. Everything it reads
is what the civ can see (sim/strategy.py's Player views).

The coach values a position from the full state, every civ, for training
only (gsbp's rule 4). The reward is the game's final margin (sim/sweep.py's
outcome) with dominance D as potential-based shaping: each step earns
gamma x D next less D now, and the last step margin less D now, so the
shaping moves credit between steps without changing which policy is best.
Updates are PPO with a clipped ratio and an entropy bonus, Adam on both nets.
Opponents are sim/sweep.py's fixed strategies and a league of past copies,
one drawn for each other seat.

Games are played on galaxies drawn by sim/galaxies.py, 2 to 4 civs in 10 to
48 systems, the learner in a random seat; SOURCE_SHARE of them on the Single
Player galaxy itself. Judging plays a fixed set of drawn galaxies whose seeds
training never draws, and the Single Player galaxy from both seats.
"""
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import fog
from . import galaxies
from . import reward as rw
from . import strategy as sg
from . import sweep
from .env import Env

STRATEGY_EVERY = 5
TURNS = 300
HIDDEN = 32
COACH_HIDDEN = 16
GAMMA, LAMBDA = 0.99, 0.95          # per strategist step
CLIP, ENTROPY, EPOCHS = 0.2, 0.01, 4
LR, COACH_LR = 3e-3, 3e-3
GAMES = 72                          # per iteration
LEAGUE_EVERY, LEAGUE_SIZE, LEAGUE_SHARE = 10, 8, 0.3
SOURCE_SHARE = 0.1                  # training games on the Single Player galaxy
JUDGE_GALAXIES = 60                 # drawn galaxies per judging, seeds from JUDGE_SEED
JUDGE_SEED = 1 << 30                # training draws seeds below this
YARDSTICK = 'expand/hulls > war@120'    # the best fixed strategy in M2
OUT = os.path.join(sweep.ROOT, 'sim', 'corpus', 'models')
HEADS = ('posture', 'line', 'war', 'mission')

# Opponents the strategist never trains against, for judging it fairly.
HELD_OUT = {
    'expand/weapons > war@75': [(0, 'expand', 'weapons', False), (75, 'arm', 'weapons', True)],
    'expand/hulls > war@105': [(0, 'expand', 'hulls', False), (105, 'arm', 'weapons', True)],
    'expand/economy > war@140': [(0, 'expand', 'economy', False), (140, 'arm', 'weapons', True)],
    'grow/hulls > war@100': [(0, 'grow', 'hulls', False), (100, 'arm', 'weapons', True)],
    'balanced/economy > war@80': [(0, 'balanced', 'economy', False), (80, 'arm', 'hulls', True)],
    'expand/hulls > grow@60 > war@130': [(0, 'expand', 'hulls', False), (60, 'grow', 'economy', False),
                                         (130, 'arm', 'weapons', True)],
    'expand/hulls > defend@100': [(0, 'expand', 'hulls', False), (100, 'defend', 'defence', False)],
    'defend/defence > war@150': [(0, 'defend', 'defence', False), (150, 'arm', 'weapons', True)],
    'expand/intel > war@110': [(0, 'expand', 'intel', False), (110, 'arm', 'weapons', True)],
    'grow/weapons > war@70': [(0, 'grow', 'weapons', False), (70, 'arm', 'weapons', True)],
}

# -- features ----------------------------------------------------------------

STATE = ('turn', 'planets', 'citizens', 'soldiers', 'warships', 'bombers', 'troopers',
         'colony', 'techs', 'credits', 'resources', 'explored', 'seen_rivals', 'rival_planets',
         'rival_citizens', 'rival_ships', 'at_war', 'held', 'low_loyalty') + \
        tuple(f'now_{p}' for p in sg.POSTURES) + tuple(f'now_{l}' for l in sg.LINES) + ('bias',)
OPTION = tuple(f'posture_{p}' for p in sg.POSTURES) + tuple(f'line_{l}' for l in sg.LINES) + (
    'declare', 'peace', 'guard', 'target', 'target_citizens', 'target_distance',
    'target_ships', 'target_age') + tuple(f'head_{h}' for h in HEADS)
WIDTH = len(STATE) + len(OPTION)


def state_row(g, pl):
    """What the civ sees of its position, scaled near 0..1."""
    civ, c = pl.civ, g.civs[pl.civ]
    mine = [p for p in g.planets.values() if p.owner == civ]
    kinds = {}
    for s in g.ships.values():
        if s.owner == civ and s.design in g.designs:
            k = sg.kind_of(g.designs[s.design])
            kinds[k] = kinds.get(k, 0) + 1
    seen = pl.seen_planets(g)
    rivals = {o for o, _p, _t in seen.values() if o}
    rows = {
        'turn': g.turn / TURNS, 'planets': len(mine) / 10,
        'citizens': sum(len(p.citizens) for p in mine) / 100,
        'soldiers': sum(len(p.military) for p in mine) / 50,
        'warships': kinds.get('warship', 0) / 30, 'bombers': kinds.get('bomber', 0) / 5,
        'troopers': kinds.get('trooper', 0) / 8, 'colony': kinds.get('colony', 0) / 3,
        'techs': len(c.completed or ()) / 20, 'credits': math.log1p(max(0, c.credits or 0)) / 10,
        'resources': math.log1p(sum(c.resources or ())) / 10,
        'explored': len(c.explored) / max(1, len(g.suns)), 'seen_rivals': len(rivals) / 3,
        'rival_planets': sum(1 for o, _p, _t in seen.values() if o) / 10,
        'rival_citizens': sum(p for o, p, _t in seen.values() if o) / 100,
        'rival_ships': sum(pl.sighted.values()) / 30,
        'at_war': float(any(pl.at_war(g, r) for r in rivals)),
        'held': float(pl.held is not None),
        'low_loyalty': float(any(p.loyal() < sg.GARRISON_UNTIL for p in mine)),
        'bias': 1.0,
    }
    for p in sg.POSTURES:
        rows[f'now_{p}'] = float(pl.goals.posture == p)
    for line in sg.LINES:
        rows[f'now_{line}'] = float(pl.goals.line == line)
    return np.array([rows[k] for k in STATE])


def option_rows(head, opts):
    out = np.zeros((len(opts), len(OPTION)))
    idx = {k: i for i, k in enumerate(OPTION)}
    for r, o in enumerate(opts):
        out[r, idx[f'head_{head}']] = 1.0
        for k, v in o['x'].items():
            out[r, idx[k]] = v
    return out


def options(g, pl, head, war_choice=None):
    """[{'value': ..., 'x': {feature: value}}] for one head."""
    if head == 'posture':
        return [{'value': p, 'x': {f'posture_{p}': 1.0}} for p in sg.POSTURES]
    if head == 'line':
        return [{'value': line, 'x': {f'line_{line}': 1.0}} for line in sg.LINES]
    seen = pl.seen_planets(g)
    if head == 'war':
        rivals = sorted({o for o, _p, _t in seen.values() if o and not pl.at_war(g, o)})
        out = [{'value': None, 'x': {'peace': 1.0}}]
        for r in rivals:
            theirs = [(p, t) for o, p, t in seen.values() if o == r]
            out.append({'value': r, 'x': {'declare': 1.0,
                                          'target_citizens': sum(p for p, _t in theirs) / 50,
                                          'target_ships': sum(pl.sighted.get(oid, 0) for oid, (o, _p, _t)
                                                              in seen.items() if o == r) / 20}})
        return out
    foes = {o for o, _p, _t in seen.values() if o and (pl.at_war(g, o) or o == war_choice)}
    mine = [p for p in g.planets.values() if p.owner == pl.civ]
    home = g.planets.get(pl.home) or (sg.rally(mine) if mine else None)
    out = [{'value': None, 'x': {'guard': 1.0}}]
    for oid, (o, pop, turn) in seen.items():
        if o in foes:
            dist = math.dist(g.planets[oid].pos, home.pos) if home else 0.0
            out.append({'value': oid, 'x': {'target': 1.0, 'target_citizens': pop / 30,
                                            'target_distance': dist / 600,
                                            'target_ships': pl.sighted.get(oid, 0) / 20,
                                            'target_age': (g.turn - turn) / 100}})
    return out


# -- the network ---------------------------------------------------------------

def new_net(rng, d, hidden, out_scale=0.1):
    return {'W1': rng.normal(0, 1 / math.sqrt(d), (hidden, d)), 'b1': np.zeros(hidden),
            'w2': rng.normal(0, out_scale / math.sqrt(hidden), hidden), 'b2': np.zeros(1)}


def forward(net, x):
    h = np.tanh(x @ net['W1'].T + net['b1'])
    return h @ net['w2'] + net['b2'][0], h


def softmax(z):
    z = z - z.max()
    e = np.exp(z)
    return e / e.sum()


class Strategist:
    """A learned strategist steering one civ's scripted roles."""

    def __init__(self, net, civ, rng=None, sample=False, record=False):
        self.net, self.player = net, sg.Player(civ)
        self.rng, self.sample, self.record = rng or np.random.default_rng(0), sample, record
        self.steps = []             # per decision: [(head, X, chosen, logp)], turn
        self.decided = None         # the turn of the last decision

    def act(self, g):
        if g.turn % STRATEGY_EVERY == 0 or self.decided is None:
            self.decided = g.turn
            self.decide(g)
        return self.player.act(g)

    def decide(self, g):
        pl = self.player
        if not any(p.owner == pl.civ for p in g.planets.values()):
            return
        s = state_row(g, pl)
        chosen, rows = {}, []
        for head in HEADS:
            opts = options(g, pl, head, chosen.get('war'))
            x = np.hstack([np.tile(s, (len(opts), 1)), option_rows(head, opts)])
            p = softmax(forward(self.net, x)[0])
            k = int(self.rng.choice(len(p), p=p)) if self.sample else int(np.argmax(p))
            chosen[head] = opts[k]['value']
            rows.append((head, x, k, float(np.log(p[k] + 1e-12))))
        if chosen['war'] is None and any(pl.at_war(g, o) for o, _p, _t in pl.seen_planets(g).values() if o):
            chosen['war'] = pl.goals.war
        pl.goals = sg.Goals(posture=chosen['posture'], line=chosen['line'],
                            war=chosen['war'], mission=chosen['mission'])
        if self.record:
            self.steps.append((rows, g.turn))


# -- the coach ------------------------------------------------------------------

COACH = ('turn', 's_share', 't_share', 'g_share', 'd_me', 'd_them', 'pop_share', 'planet_share',
         'home', 'their_homes', 'at_war', 'civs', 'bias')


def coach_row(g, me):
    civs = sorted(g.homes)
    d = rw.dominance(g, civs)

    def share(fn):
        vals = {c: fn(g, c) + 1 for c in civs}
        return vals[me] / sum(vals.values())
    pop = {c: sum(len(p.citizens) for p in g.planets.values() if p.owner == c) for c in civs}
    pl = {c: sum(1 for p in g.planets.values() if p.owner == c) for c in civs}
    rivals = [c for c in civs if c != me]
    return np.array([g.turn / TURNS, share(rw.strength), share(rw.ground), share(rw.surge),
                     d[me], max(d[c] for c in rivals),
                     (pop[me] + 1) / (sum(pop.values()) + len(civs)),
                     (pl[me] + 1) / (sum(pl.values()) + len(civs)),
                     float(g.planets[g.homes[me]].owner == me),
                     sum(g.planets[g.homes[c]].owner == me for c in rivals) / len(rivals),
                     float(any(g.civs[me].stances.get(c) == 1 for c in rivals)),
                     len(civs) / 4, 1.0])


# -- games ------------------------------------------------------------------------

def side(spec, civ, plans, rng=None, sample=False, record=False):
    """A fixed strategy's name, or a net as a Strategist."""
    if isinstance(spec, dict):
        return Strategist(spec, civ, rng, sample=sample, record=record)
    return sweep.make(spec, civ, plans)


def play(job):
    """One training or judging game.

    job: learner (a net or a fixed strategy's name), opponents (one spec per
    other seat, reused in turn if short), galaxy (a draw seed, or None for the
    Single Player galaxy), seat (an index into the civs in id order), seed,
    sample, record. Returns the margin and homeworlds taken and lost, and with
    record on the learner's steps, coach rows and rewards."""
    plans = dict(sweep.strategies(), **HELD_OUT)
    g0 = galaxies.source() if job['galaxy'] is None else galaxies.draw(job['galaxy'])
    civs = sorted(g0.civs)
    me = civs[job['seat'] % len(civs)]
    env = Env(g0, horizon=TURNS, observe=False, reward=False)
    env.reset()
    record = job['record']
    learner = side(job['learner'], me, plans, np.random.default_rng(job['seed']),
                   job['sample'], record)
    opps = job['opponents']
    sides = {me: learner}
    for i, c in enumerate(c for c in civs if c != me):
        sides[c] = side(opps[i % len(opps)], c, plans)
    coach, phi = [], []
    for _t in range(TURNS):
        if record and env.g.turn % STRATEGY_EVERY == 0:
            coach.append(coach_row(env.g, me))
            phi.append(rw.dominance(env.g, civs)[me])
        env.step({c: s.act(env.g) for c, s in sides.items()})
    g = env.g
    margin = sweep.outcome(g, me)
    info = {'margin': margin, 'civs': len(civs), 'seat': job['seat'] % len(civs),
            'galaxy': job['galaxy'],
            'took': sum(g.planets[g.homes[c]].owner == me for c in civs if c != me),
            'lost': int(g.planets[g.homes[me]].owner != me)}
    if not record:
        return info
    n = min(len(learner.steps), len(coach))
    steps, coach, phi = learner.steps[:n], coach[:n], phi[:n]
    rewards = [GAMMA * phi[i + 1] - phi[i] for i in range(n - 1)] + [margin - phi[n - 1]]
    return dict(info, steps=steps, coach=np.array(coach), rewards=np.array(rewards))


# -- training ---------------------------------------------------------------------

def grads_policy(net, x, k, adv, old_logp, clip, ent):
    """Gradient of PPO's clipped objective plus the entropy bonus, for one
    head's choice, to be ascended. Returns (grads, logp, entropy)."""
    z, h = forward(net, x)
    p = softmax(z)
    logp = math.log(p[k] + 1e-12)
    ratio = math.exp(logp - old_logp)
    clipped = (adv > 0 and ratio > 1 + clip) or (adv < 0 and ratio < 1 - clip)
    dz = np.zeros_like(z)
    if not clipped:
        dz += adv * ratio * (np.eye(len(z))[k] - p)
    entropy = -float(np.sum(p * np.log(p + 1e-12)))
    # d(entropy)/dz_j = -p_j (log p_j + entropy)
    dz += ent * (-p * (np.log(p + 1e-12) + entropy))
    dpre = (dz[:, None] * net['w2'][None, :]) * (1 - h ** 2)
    g = {'W1': dpre.T @ x, 'b1': dpre.sum(0), 'w2': dz @ h, 'b2': np.array([dz.sum()])}
    return g, logp, entropy


def coach_grads(net, x, target):
    v, h = forward(net, x[None, :])
    err = v[0] - target
    dpre = err * net['w2'] * (1 - h[0] ** 2)
    return {'W1': np.outer(dpre, x), 'b1': dpre, 'w2': err * h[0], 'b2': np.array([err])}, err ** 2


class Adam:
    def __init__(self, net, lr):
        self.lr, self.t = lr, 0
        self.m = {k: np.zeros_like(v) for k, v in net.items()}
        self.v = {k: np.zeros_like(v) for k, v in net.items()}

    def step(self, net, g, ascend):
        self.t += 1
        for k in net:
            self.m[k] = 0.9 * self.m[k] + 0.1 * g[k]
            self.v[k] = 0.999 * self.v[k] + 0.001 * g[k] ** 2
            mh = self.m[k] / (1 - 0.9 ** self.t)
            vh = self.v[k] / (1 - 0.999 ** self.t)
            net[k] += (1 if ascend else -1) * self.lr * mh / (np.sqrt(vh) + 1e-8)


def advantages(game, coach):
    values = np.array([forward(coach, x[None, :])[0][0] for x in game['coach']])
    r = game['rewards']
    adv, last = np.zeros(len(r)), 0.0
    for i in reversed(range(len(r))):
        nxt = values[i + 1] if i + 1 < len(r) else 0.0
        delta = r[i] + GAMMA * nxt - values[i]
        last = delta + GAMMA * LAMBDA * last
        adv[i] = last
    return adv, adv + values


def judge_jobs(learner, names, suite):
    """Greedy games for one suite: 'drawn' plays JUDGE_GALAXIES drawn galaxies,
    each seat's opponents picked from `names` by the galaxy's seed; 'source'
    plays every name from both seats of the Single Player galaxy."""
    if suite == 'source':
        return [dict(learner=learner, opponents=[n], galaxy=None, seat=seat, seed=0,
                     sample=False, record=False) for n in names for seat in (0, 1)]
    jobs = []
    for i in range(JUDGE_GALAXIES):
        r = np.random.default_rng(JUDGE_SEED + i)
        jobs.append(dict(learner=learner, opponents=[names[k] for k in r.integers(len(names), size=3)],
                         galaxy=JUDGE_SEED + i, seat=int(r.integers(4)), seed=0,
                         sample=False, record=False))
    return jobs


def judge(learner, pool, names, suite='drawn'):
    rows = list(pool.map(play, judge_jobs(learner, names, suite), chunksize=2))
    return float(np.mean([r['margin'] for r in rows])), rows


def train(run, iterations):
    out = os.path.join(OUT, run)
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(0)
    plans = sweep.strategies()
    names = list(plans)
    net = new_net(rng, WIDTH, HIDDEN)
    coach = new_net(rng, len(COACH), COACH_HIDDEN, out_scale=1.0)
    opt, copt = Adam(net, LR), Adam(coach, COACH_LR)
    league, best = [], -9.0
    curve = open(os.path.join(out, 'curve.jsonl'), 'a')
    workers = max(1, (os.cpu_count() or 2) - 2)
    with ProcessPoolExecutor(workers) as pool:
        for it in range(iterations):
            t0 = time.time()
            jobs = []
            for _i in range(GAMES):
                opps = []
                for _seat in range(3):
                    use_league = league and rng.random() < LEAGUE_SHARE
                    opps.append(league[rng.integers(len(league))] if use_league
                                else names[rng.integers(len(names))])
                galaxy = None if rng.random() < SOURCE_SHARE else int(rng.integers(JUDGE_SEED))
                jobs.append(dict(learner=net, opponents=opps, galaxy=galaxy, seat=int(rng.integers(4)),
                                 seed=int(rng.integers(1 << 30)), sample=True, record=True))
            games = list(pool.map(play, jobs, chunksize=2))
            batch = []
            for game in games:
                adv, ret = advantages(game, coach)
                for (rows, _turn), a, rt, cx in zip(game['steps'], adv, ret, game['coach']):
                    batch.append((rows, a, rt, cx))
            advs = np.array([b[1] for b in batch])
            mu, sd = advs.mean(), advs.std() + 1e-8
            ent_sum = n_ent = 0
            for _epoch in range(EPOCHS):
                order = rng.permutation(len(batch))
                for chunk in np.array_split(order, max(1, len(batch) // 256)):
                    g_sum = {k: np.zeros_like(v) for k, v in net.items()}
                    c_sum = {k: np.zeros_like(v) for k, v in coach.items()}
                    for j in chunk:
                        rows, a, rt, cx = batch[j]
                        a = (a - mu) / sd
                        for _head, x, k, old in rows:
                            g, _lp, e = grads_policy(net, x, k, a, old, CLIP, ENTROPY)
                            ent_sum += e
                            n_ent += 1
                            for key in g_sum:
                                g_sum[key] += g[key]
                        cg, _err = coach_grads(coach, cx, rt)
                        for key in c_sum:
                            c_sum[key] += cg[key]
                    opt.step(net, {k: v / len(chunk) for k, v in g_sum.items()}, ascend=True)
                    copt.step(coach, {k: v / len(chunk) for k, v in c_sum.items()}, ascend=False)
            margins = [g['margin'] for g in games]
            row = {'iteration': it, 'margin': float(np.mean(margins)), 'entropy': ent_sum / max(1, n_ent),
                   'decisions': len(batch), 'seconds': round(time.time() - t0, 1)}
            if it % LEAGUE_EVERY == LEAGUE_EVERY - 1:
                league = (league + [{k: v.copy() for k, v in net.items()}])[-LEAGUE_SIZE:]
                score, _rows = judge(net, pool, names)
                row['judged'] = score
                np.savez(os.path.join(out, 'last.npz'), **net)
                if score > best:
                    best = score
                    np.savez(os.path.join(out, 'best.npz'), **net)
                row['best'] = best
            curve.write(json.dumps(row) + '\n')
            curve.flush()
            print(json.dumps(row), flush=True)


def load(path):
    with np.load(path) as z:
        return {k: z[k] for k in z.files}


def summary(label, rows):
    by = {}
    for r in rows:
        by.setdefault(r['civs'], []).append(r['margin'])
    civs = ', '.join(f'{k} civs {np.mean(v):+.2f} ({len(v)})' for k, v in sorted(by.items()))
    return (f'{label}: {np.mean([r["margin"] for r in rows]):+.3f}, won '
            f'{sum(r["margin"] > 0 for r in rows)} of {len(rows)}, homeworlds taken '
            f'{sum(r["took"] for r in rows)}, lost {sum(r["lost"] for r in rows)}; {civs}')


def judge_main(paths):
    """Each model, and the yardstick strategy, on drawn galaxies and on the
    Single Player galaxy, against the training field and the held-out
    strategies."""
    learners = [(p, load(p)) for p in paths] + [(YARDSTICK, YARDSTICK)]
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        for label, learner in learners:
            print(label)
            for field, names in (('the field', list(sweep.strategies())), ('held out', list(HELD_OUT))):
                for suite in ('drawn', 'source'):
                    _score, rows = judge(learner, pool, names, suite)
                    print('  ' + summary(f'{field}, {suite}', rows), flush=True)


if __name__ == '__main__':
    if sys.argv[1] == 'train':
        train(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 100)
    elif sys.argv[1] == 'judge':
        judge_main(sys.argv[2:])
