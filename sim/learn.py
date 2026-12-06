"""
The learned strategist and its training (docs/RL_Training_Plan.md, M3).

    py -3.14 -m sim.learn train RUN [iterations] [--seed N] [--lr X] [--workers N] [--runs N]
                                    [--reward margin|aggressor|survival] [--turns N] [--suns LO HI]
                                    [--rival MODEL.npz ...] [--rival-share X]
                                    [--heuristic NAME ...] [--heuristic-share X]
                                    [--init MODEL.npz] [--warmup N] [--food-max X] [--stocks] [--farm]
    py -3.14 -m sim.assess ...      judging, the hard score and replay checks
    py -3.14 -m sim.watch RUN ...   a live chart of runs' curves

Numpy only, so it runs on Python 3.14; the server venv has no numpy.

Every STRATEGY_EVERY turns the strategist picks each goal head in turn
(posture, research line, war, mission) and then each tool head (colony ships
in hand, settle reach, recruitment, food margin, science share, build mix),
whose first choice is sim/strategy.py's table, so a
net that predates a tool scores its choices alike and plays as it did. A run
may start from a saved net (`--init`), the coach trained alone for its first
`--warmup` iterations. `--food-max` caps the food head's choices, and the
saved models keep the cap. `--stocks` lets the strategist read each resource
in store; without it those weights stay zero. `--farm` adds strategy.FARM_FIRST
to the builds head's choices, with staffing in bursts. One small network scores every
option of every head: score(x) = w2 . tanh(W1 x + b1), x the state's features,
the head and the option's own features, and the option is drawn from the
scores' softmax while training and taken greedily in play. Everything it reads
is what the civ can see (sim/strategy.py's Player views).

The coach values a position from the full state, every civ, for training
only (gsbp's rule 4). A run's reward is one of REWARDS, a score at the game's
end with a potential as shaping: each step earns gamma x potential next less
potential now, and the last step the score less potential now, so the
shaping moves credit between steps without changing which policy is best.
  margin     the final margin (sim/sweep.py's outcome), dominance D the potential.
  aggressor  the share of rivals left with no planet, the potential the mean
             share of each rival's peak citizens it no longer has.
  survival   the share of the game's turns the civ held a planet, no potential.
Updates are PPO with a clipped ratio and an entropy bonus, Adam on both nets,
the strategist's learning rate falling to LR_END of its start by the last
iteration. Opponents are a league of past copies, random schedules
(`random_plan`) and sim/sweep.py's fixed strategies, one drawn for each
other seat, a run's rivals, saved models it meets in a share of seats, and a
run's heuristics (HEURISTICS or sim/heuristic.py's presets) in another share.

Games are played on galaxies drawn by sim/galaxies.py, 2 to 4 civs in 10 to
48 systems unless a run sets its own suns per civ, the learner in a random
seat. The Single Player galaxy itself is left to assessment. Every
EVAL_EVERY iterations the run plays the VALIDATION opponents greedily on the
client-built judging galaxies, both seats, and on JUDGE_GALAXIES drawn ones
of 2 to 4 civs, with rivals the same drawn galaxies against the rivals
alone and with heuristics against the heuristics alone, scores it the mean of
those, and keeps
the model (itNNN.npz), the best (best.npz) and the latest (last.npz), each
with a .json of its iteration, its score and the code stamp.
Picking on those games biases the pick, so sim/assess.py judges both models
afterwards on galaxies and opponents of their own. Training draws seeds below
JUDGE_SEED, and assessment uses ASSESS_SEED onward.
"""
import argparse
import hashlib
import json
import math
import os
import time

from . import pool as pools         # before numpy: it limits numpy's threads

import numpy as np

from . import combat
from . import fog
from . import galaxies
from . import galmap
from . import reward as rw
from . import strategy as sg
from . import tables
from . import sweep
from .env import Env

STRATEGY_EVERY = 5
TURNS = 600                         # a game, unless a run sets its own; the turn feature reads 1 here
REWARDS = ('margin', 'aggressor', 'survival')
HIDDEN = 32
COACH_HIDDEN = 16
GAMMA, LAMBDA = 0.99, 0.95          # per strategist step
CLIP, ENTROPY, EPOCHS = 0.2, 0.01, 4
LR, COACH_LR = 3e-3, 3e-3
LR_END = 0.1                        # the strategist's learning rate at the last iteration, a share of the first
GAMES = 72                          # per iteration
LEAGUE_EVERY, LEAGUE_SIZE, LEAGUE_SHARE = 10, 8, 0.3
RANDOM_SHARE = 0.5                  # seats outside the league given a random schedule, not a field strategy
EVAL_EVERY = 20                     # iterations between evaluations
JUDGE_GALAXIES = 60                 # drawn galaxies per evaluation, seeds from JUDGE_SEED
JUDGE_SEED = 1 << 30                # training draws seeds below this
ASSESS_SEED = JUDGE_SEED + (1 << 20)    # assessment galaxies, which evaluation never plays
# Modules a game's play does not depend on, left out of a model's code stamp.
UNSTAMPED = {'assess.py', 'bench.py', 'checks.py', 'd_calibration.py', 'film.py', 'oracle.py', 'pool.py', 'probes.py',
             'reward_parts.py', 'trait_check.py', 'viewer.py', 'watch.py', 'duel.py'}
YARDSTICK = 'expand/hulls > war@120'    # the best fixed strategy in M2
OUT = os.path.join(sweep.ROOT, 'sim', 'corpus', 'models')
GOAL_HEADS = ('posture', 'line', 'war', 'mission')
# docs/RL_Training_Plan.md, tools for the learner. A choice holds in every posture; None keeps the table.
TIER1 = ('colony', 'reach')
TIER2 = ('recruit', 'food', 'science', 'builds')
TOOL_HEADS = TIER1 + TIER2
HEADS = GOAL_HEADS + TOOL_HEADS
ALL_TARGETS = 999                           # a ship for every colony target
COLONY_SHIPS = (None, 0, 3, 10, 30, 60, ALL_TARGETS)     # in hand
COLONY_FEATURE_CAP = 90                     # ALL_TARGETS reads as 90 ships
SETTLE_REACH = (sg.SETTLE_REACH, 25, 100, 200)
RECRUIT = (None, 0, 10, 20, 99)             # percent, under the planet's cap
FOOD_MARGIN = (None, 0.4, 0.8, 1.0, 1.2, 1.4, 1.6)
NARROW = {'colony': (None, 0, 3, 10, 30), 'food': (None, 0.4, 0.8, 1.2)}    # the lists before m15
SCIENCE_SHARE = (None, 0.1, 0.25, 0.5)
BUILDS = (None,) + sg.POSTURES              # another posture's build list
FARM_BUILDS = BUILDS + ('farm',)            # with strategy.FARM_FIRST, for a run with --farm
# head: (choices, the Player attribute it sets, the sim/strategy.py table, feature scale)
TABLE_TOOLS = {'recruit': (RECRUIT, 'recruit', sg.RECRUIT, 100),
               'food': (FOOD_MARGIN, 'food_margin', sg.FOOD_MARGIN, 1),
               'science': (SCIENCE_SHARE, 'science_share', sg.SCIENCE_SHARE, 1)}
TIE = 1e-9                          # tool scores this close are one score, and play takes the table's
WARMUP = 5                          # iterations a run started from a saved net trains the coach alone
MAP_BATCH = 32                      # decisions whose maps the update reads together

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

# Opponents a run picks its best model against, neither trained with nor assessed on.
VALIDATION = {
    'expand/defence > war@95': [(0, 'expand', 'defence', False), (95, 'arm', 'weapons', True)],
    'grow/intel > war@115': [(0, 'grow', 'intel', False), (115, 'arm', 'weapons', True)],
    'balanced/hulls > war@90': [(0, 'balanced', 'hulls', False), (90, 'arm', 'hulls', True)],
    'expand/weapons > defend@120': [(0, 'expand', 'weapons', False), (120, 'defend', 'defence', False)],
    'grow/economy > expand@50 > war@125': [(0, 'grow', 'economy', False), (50, 'expand', 'hulls', False),
                                           (125, 'arm', 'weapons', True)],
    'defend/weapons > war@100': [(0, 'defend', 'weapons', False), (100, 'arm', 'weapons', True)],
    'expand/economy > arm@80 > war@160': [(0, 'expand', 'economy', False), (80, 'arm', 'weapons', False),
                                          (160, 'arm', 'weapons', True)],
    'balanced/intel > war@65': [(0, 'balanced', 'intel', False), (65, 'arm', 'weapons', True)],
    'expand/hulls > war@145': [(0, 'expand', 'hulls', False), (145, 'arm', 'hulls', True)],
    'grow/hulls > defend@90 > war@170': [(0, 'grow', 'hulls', False), (90, 'defend', 'defence', False),
                                         (170, 'arm', 'weapons', True)],
}

# Heuristics a run may train and pick against (section 8); sim/heuristic.py's presets join them by name.
HEURISTICS = {
    'expand/economy > intel@50 > defend@110 > war@200': [   # H15, the best schedule against the strategist
        (0, 'expand', 'economy', False), (50, 'expand', 'intel', False),
        (110, 'defend', 'defence', False), (200, 'expand', 'weapons', True)],
}

# -- features ----------------------------------------------------------------

STATE = ('turn', 'planets', 'citizens', 'soldiers', 'warships', 'bombers', 'troopers',
         'colony', 'techs', 'credits', 'resources', 'explored', 'seen_rivals', 'rival_planets',
         'rival_citizens', 'rival_ships', 'at_war', 'held', 'low_loyalty') + \
        tuple(f'now_{p}' for p in sg.POSTURES) + tuple(f'now_{l}' for l in sg.LINES) + ('bias',)
OPTION = tuple(f'posture_{p}' for p in sg.POSTURES) + tuple(f'line_{l}' for l in sg.LINES) + (
    'declare', 'peace', 'guard', 'target', 'target_citizens', 'target_distance',
    'target_ships', 'target_age') + tuple(f'head_{h}' for h in GOAL_HEADS) + (
    'target_known', 'target_odds') + tuple(f'head_{h}' for h in TIER1) + (
    'colony_table', 'colony_ships', 'settle_reach') + tuple(f'head_{h}' for h in TIER2) + (
    'recruit_table', 'recruit', 'food_table', 'food', 'science_table', 'science', 'builds_table') + tuple(
    f'builds_{p}' for p in sg.POSTURES)
STOCKS = tuple(f'stock_{r}' for r in tables.RESOURCES)  # after OPTION, zero weights in older models
TAIL = ('builds_farm',)                     # option features newer than STOCKS, last
COLUMNS = STATE + OPTION + STOCKS + TAIL
WIDTH = len(COLUMNS)
STOCK_COLS = slice(len(STATE) + len(OPTION), len(STATE) + len(OPTION) + len(STOCKS))
CITIZENS_LOG = math.log1p(400)      # an empire of 400 citizens reads 1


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
    per = max(1, len(rivals))       # rivals' counts are per rival seen, the same in any galaxy
    rows = {
        'turn': g.turn / TURNS, 'planets': len(mine) / 10,
        'citizens': math.log1p(sum(len(p.citizens) for p in mine)) / CITIZENS_LOG,
        'soldiers': sum(len(p.military) for p in mine) / 50,
        'warships': kinds.get('warship', 0) / 30, 'bombers': kinds.get('bomber', 0) / 5,
        'troopers': kinds.get('trooper', 0) / 8, 'colony': kinds.get('colony', 0) / 3,
        'techs': len(c.completed or ()) / 20, 'credits': math.log1p(max(0, c.credits or 0)) / 10,
        'resources': math.log1p(sum(c.resources or ())) / 10,
        'explored': len(c.explored) / max(1, len(g.suns)), 'seen_rivals': len(rivals) / 3,
        'rival_planets': sum(1 for o, _p, _t in seen.values() if o) / per / 10,
        'rival_citizens': sum(p for o, p, _t in seen.values() if o) / per / 100,
        'rival_ships': sum(pl.sighted.values()) / per / 30,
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


def stock_row(g, pl):
    """Each resource the civ holds, scaled like the state's sum of them."""
    store = g.civs[pl.civ].resources or [0] * len(STOCKS)
    return np.array([math.log1p(max(0, r)) / 10 for r in store])


def option_rows(head, opts):
    """OPTION's columns, then TAIL's."""
    out = np.zeros((len(opts), len(OPTION) + len(TAIL)))
    idx = {k: i for i, k in enumerate(OPTION + TAIL)}
    for r, o in enumerate(opts):
        out[r, idx[f'head_{head}']] = 1.0
        for k, v in o['x'].items():
            out[r, idx[k]] = v
    return out


def fleet(g, pl):
    """The civ's crewed warships and bombers, wherever they are."""
    civ = g.civs[pl.civ]
    return [s for s in g.ships.values() if s.owner == pl.civ and s.design in g.designs
            and sg.kind_of(g.designs[s.design]) in ('warship', 'bomber')
            and len(s.crew) >= combat.crew_needed(g.designs[s.design], civ)]


def odds_row(g, pl, ships, planets):
    """target_known: the share of `planets` whose defence is known;
    target_odds: the fleet's best odds against one of those, over SURE."""
    known = [oid for oid in planets if pl.known(g, oid)]
    best = max((pl.odds_against(g, ships, oid) for oid in known), default=0.0)
    return {'target_known': len(known) / max(1, len(planets)), 'target_odds': best / sg.SURE}


def options(g, pl, head, war_choice=None, posture=None, lists=None):
    """[{'value': ..., 'x': {feature: value}}] for one head; `posture` is the
    one chosen this decision, for the colony ships the table keeps. `lists`
    replaces a tool head's choices, {head: choices}, for a model trained on others."""
    lists = lists or {}
    if head == 'colony':
        table = sg.COLONY_SHIPS[posture or pl.goals.posture]
        return [{'value': n, 'x': {'colony_table': float(n is None),
                                   'colony_ships': min(table if n is None else n, COLONY_FEATURE_CAP) / 30}}
                for n in lists.get('colony', COLONY_SHIPS)]
    if head == 'reach':
        return [{'value': r, 'x': {'settle_reach': r / 200}} for r in SETTLE_REACH]
    if head in TABLE_TOOLS:
        choices, _attr, table, scale = TABLE_TOOLS[head]
        now = table[posture or pl.goals.posture]
        return [{'value': v, 'x': {f'{head}_table': float(v is None), head: (now if v is None else v) / scale}}
                for v in lists.get(head, choices)]
    if head == 'builds':
        return [{'value': b, 'x': {'builds_table': 1.0} if b is None else {f'builds_{b}': 1.0}}
                for b in lists.get('builds', BUILDS)]
    if head == 'posture':
        return [{'value': p, 'x': {f'posture_{p}': 1.0}} for p in sg.POSTURES]
    if head == 'line':
        return [{'value': line, 'x': {f'line_{line}': 1.0}} for line in sg.LINES]
    seen = pl.seen_planets(g)
    if head == 'war':
        rivals = sorted({o for o, _p, _t in seen.values() if o and not pl.at_war(g, o)})
        out = [{'value': None, 'x': {'peace': 1.0}}]
        ships = fleet(g, pl)
        for r in rivals:
            theirs = [(p, t) for o, p, t in seen.values() if o == r]
            out.append({'value': r, 'x': dict(
                odds_row(g, pl, ships, [oid for oid, (o, _p, _t) in seen.items() if o == r]),
                declare=1.0, target_citizens=sum(p for p, _t in theirs) / 50,
                target_ships=sum(pl.sighted.get(oid, 0) for oid, (o, _p, _t) in seen.items() if o == r) / 20)})
        return out
    foes = {o for o, _p, _t in seen.values() if o and (pl.at_war(g, o) or o == war_choice)}
    mine = [p for p in g.planets.values() if p.owner == pl.civ]
    home = g.planets.get(pl.home) or (sg.rally(mine) if mine else None)
    out = [{'value': None, 'x': {'guard': 1.0}}]
    ships = fleet(g, pl)
    for oid, (o, pop, turn) in seen.items():
        if o in foes:
            dist = math.dist(g.planets[oid].pos, home.pos) if home else 0.0
            out.append({'value': oid, 'x': dict(odds_row(g, pl, ships, [oid]), target=1.0,
                                                target_citizens=pop / 30, target_distance=dist / 600,
                                                target_ships=pl.sighted.get(oid, 0) / 20,
                                                target_age=(g.turn - turn) / 100)})
    return out


# -- the network ---------------------------------------------------------------

def new_net(rng, d, hidden, out_scale=0.1):
    return {'W1': rng.normal(0, 1 / math.sqrt(d), (hidden, d)), 'b1': np.zeros(hidden),
            'w2': rng.normal(0, out_scale / math.sqrt(hidden), hidden), 'b2': np.zeros(1)}


def forward(net, x, extra=None):
    """`extra` is what a map adds to the hidden layer's input, after the rest."""
    pre = x @ net['W1'].T + net['b1']
    if extra is not None:
        pre = pre + extra
    h = np.tanh(pre)
    return h @ net['w2'] + net['b2'][0], h


def softmax(z):
    z = z - z.max()
    e = np.exp(z)
    return e / e.sum()


class Strategist:
    """A learned strategist steering one civ's scripted roles."""

    def __init__(self, net, civ, rng=None, sample=False, record=False, lists=None):
        self.net, self.player, self.lists = net, sg.Player(civ), lists
        self.rng, self.sample, self.record = rng or np.random.default_rng(0), sample, record
        self.steps = []             # per decision: [(head, X, chosen, logp)], turn, the map or None
        self.decided = None         # the turn of the last decision
        self.corner = None          # the map grid's corner, for a net with a map

    def act(self, g):
        if g.turn % STRATEGY_EVERY == 0 or self.decided is None:
            self.decided = g.turn
            self.decide(g)
        return self.player.act(g)

    def decide(self, g):
        pl = self.player
        if not any(p.owner == pl.civ for p in g.planets.values()):
            return
        s, st = state_row(g, pl), stock_row(g, pl)
        chosen, rows = {}, []
        mp = cache = None
        if galmap.has_map(self.net):
            if self.corner is None:
                self.corner = galmap.frame(g)
            mp = galmap.encode(g, pl, self.corner)
            cache = galmap.forward(self.net, [mp])
        for head in HEADS:
            if head == 'mission' and pl.wave_out(g):
                # A wave out keeps its target until the planet falls or the
                # fleet is gone; the head is not asked meanwhile.
                chosen[head] = pl.goals.mission
                continue
            opts = options(g, pl, head, chosen.get('war'), chosen.get('posture'), self.lists)
            o = option_rows(head, opts)
            x = np.hstack([np.tile(s, (len(opts), 1)), o[:, :len(OPTION)], np.tile(st, (len(opts), 1)),
                           o[:, len(OPTION):]])
            extra = None
            if cache is not None:
                cells = galmap.option_cells(g, pl, head, opts, self.corner)
                if cells is not None:
                    mp['targets'][head] = cells
                extra = galmap.extra(self.net, cache, 0, cells)
            z = forward(self.net, x, extra)[0]
            p = softmax(z)
            # a tool's choices alike but for zero-weighted features score alike only to rounding
            top = z >= z.max() - TIE if head in TOOL_HEADS else z
            k = int(self.rng.choice(len(p), p=p)) if self.sample else int(np.argmax(top))
            chosen[head] = opts[k]['value']
            rows.append((head, x, k, float(np.log(p[k] + 1e-12))))
        if chosen['war'] is None and any(pl.at_war(g, o) for o, _p, _t in pl.seen_planets(g).values() if o):
            chosen['war'] = pl.goals.war
        pl.goals = sg.Goals(posture=chosen['posture'], line=chosen['line'],
                            war=chosen['war'], mission=chosen['mission'])
        n = chosen['colony']
        pl.colony_ships = {} if n is None else dict.fromkeys(sg.POSTURES, n)
        pl.settle_reach = chosen['reach']
        for head, (_choices, attr, _table, _scale) in TABLE_TOOLS.items():
            setattr(pl, attr, {} if chosen[head] is None else dict.fromkeys(sg.POSTURES, chosen[head]))
        b = chosen['builds']
        pl.builds = {} if b is None else dict.fromkeys(sg.POSTURES, sg.FARM_FIRST if b == 'farm' else sg.BUILDS[b])
        pl.burst = b == 'farm'
        if self.record:
            self.steps.append((rows, g.turn, mp))


# -- the coach ------------------------------------------------------------------

COACH = ('turn', 's_share', 't_share', 'g_share', 'd_me', 'd_them', 'pop_share', 'planet_share',
         'home', 'their_homes', 'at_war', 'civs', 'bias')


def coach_row(g, me, d=None, fleets=None):
    """`d` and `fleets` are rw.dominance's answer and fleets this turn, when
    the caller has them."""
    civs = sorted(g.homes)
    fleets = {} if fleets is None else fleets
    if d is None:
        d = rw.dominance(g, civs, fleets)

    def share(fn):
        vals = {c: fn(g, c) + 1 for c in civs}
        return vals[me] / sum(vals.values())

    def strength(g, c):
        return fleets[c] if c in fleets else rw.strength(g, c)
    pop = {c: sum(len(p.citizens) for p in g.planets.values() if p.owner == c) for c in civs}
    pl = {c: sum(1 for p in g.planets.values() if p.owner == c) for c in civs}
    rivals = [c for c in civs if c != me]
    return np.array([g.turn / TURNS, share(strength), share(rw.ground), share(rw.surge),
                     d[me], max(d[c] for c in rivals),
                     (pop[me] + 1) / (sum(pop.values()) + len(civs)),
                     (pl[me] + 1) / (sum(pl.values()) + len(civs)),
                     float(g.planets[g.homes[me]].owner == me),
                     sum(g.planets[g.homes[c]].owner == me for c in rivals) / len(rivals),
                     float(any(g.civs[me].stances.get(c) == 1 for c in rivals)),
                     len(civs) / 4, 1.0])


# -- games ------------------------------------------------------------------------

def random_plan(rng):
    """A schedule in the field's form, drawn at random: an opening, maybe a
    second peaceful phase, and a war turn or none. Never a held-out or
    validation strategy's."""
    taken = list(HELD_OUT.values()) + list(VALIDATION.values())
    while True:
        plan = [(0, str(rng.choice(sg.POSTURES)), str(rng.choice(sg.LINES)), False)]
        turn = 0
        if rng.random() < 0.4:
            turn = int(rng.integers(30, 120))
            plan.append((turn, str(rng.choice(sg.POSTURES)), str(rng.choice(sg.LINES)), False))
        if rng.random() < 0.8:
            plan.append((int(rng.integers(max(turn + 10, 40), 220)), 'arm',
                         str(rng.choice(('weapons', 'hulls'))), True))
        if plan not in taken:
            return plan


def side(spec, civ, plans, rng=None, sample=False, record=False):
    """A fixed strategy's name, a schedule (random_plan), or a net as a Strategist,
    bare or as {'net': net, 'lists': {head: choices}}."""
    if isinstance(spec, dict) and 'net' in spec:
        return Strategist(spec['net'], civ, rng, sample=sample, record=record, lists=spec['lists'])
    if isinstance(spec, dict):
        return Strategist(spec, civ, rng, sample=sample, record=record)
    if isinstance(spec, list):
        return sweep.Scripted(civ, [tuple(phase) for phase in spec])
    return sweep.make(spec, civ, plans)


def play(job, watch=None):
    """One training or judging game.

    job: learner (a net or a fixed strategy's name), opponents (one spec per
    other seat, reused in turn if short), galaxy (a draw seed, or None for the
    Single Player galaxy), seat (an index into the civs in id order), seed,
    sample, record, and optionally turns, suns (per civ, for a drawn galaxy)
    and reward (one of REWARDS). Returns the margin, the reward's score, the
    share of rivals left with no planet, the share of turns the learner held
    one, homeworlds taken and lost, planets captured from other civs, the
    citizens on planets it took from other civs and on its own planets other
    civs took, counted the turn before each fell, and with record on
    the learner's steps, coach rows and rewards. `watch(g, sides, me)` is
    called after each turn, for sim/film.py."""
    plans = dict(sweep.strategies(), **HELD_OUT, **VALIDATION, **HEURISTICS)
    g0 = galaxies.of(job['galaxy'], job.get('suns', galaxies.SUNS_PER_CIV))
    civs = sorted(g0.civs)
    me = civs[job['seat'] % len(civs)]
    turns = job.get('turns', TURNS)
    kind = job.get('reward', 'margin')
    env = Env(g0, horizon=turns, observe=False, reward=False)
    env.reset()
    record = job['record']
    learner = side(job['learner'], me, plans, np.random.default_rng(job['seed']),
                   job['sample'], record)
    opps = job['opponents']
    sides = {me: learner}
    for i, c in enumerate(c for c in civs if c != me):
        sides[c] = side(opps[i % len(opps)], c, plans)
    coach, phi = [], []
    captured = pop_taken = pop_lost = 0
    owners = {oid: p.owner for oid, p in env.g.planets.items()}
    people = {oid: len(p.citizens) for oid, p in env.g.planets.items()}
    rivals = [c for c in civs if c != me]
    held, pop = holdings(env.g, civs)
    peak = dict(pop)
    start, fell = env.g.turn, None      # fell: the turn the learner held no planet
    for _t in range(turns):
        if record and env.g.turn % STRATEGY_EVERY == 0:
            fleets = {}
            d = rw.dominance(env.g, None, fleets)
            coach.append(coach_row(env.g, me, d, fleets))
            phi.append(d[me] if kind == 'margin' else
                       harm(pop, peak, rivals) if kind == 'aggressor' else 0.0)
        env.step({c: s.act(env.g) for c, s in sides.items()})
        if watch:
            watch(env.g, sides, me)
        held, pop = holdings(env.g, civs)
        peak = {c: max(peak[c], pop[c]) for c in civs}
        if fell is None and not held[me]:
            fell = env.g.turn
        for oid, p in env.g.planets.items():
            if p.owner != owners[oid]:
                if p.owner == me and owners[oid] not in (None, 0):
                    captured += 1
                    pop_taken += people[oid]
                elif owners[oid] == me and p.owner not in (None, 0):
                    pop_lost += people[oid]
                owners[oid] = p.owner
            people[oid] = len(p.citizens)
    g = env.g
    margin = sweep.outcome(g, me)
    killed = sum(not held[c] for c in rivals) / len(rivals)
    alive = ((g.turn if fell is None else fell) - start) / turns
    score = {'margin': margin, 'aggressor': killed, 'survival': alive}[kind]
    info = {'margin': margin, 'score': score, 'killed': killed, 'alive': alive,
            'civs': len(civs), 'seat': job['seat'] % len(civs),
            'galaxy': job['galaxy'],
            'took': sum(g.planets[g.homes[c]].owner == me for c in civs if c != me),
            'captured': captured,
            'lost': int(g.planets[g.homes[me]].owner != me),
            'pop_taken': pop_taken, 'pop_lost': pop_lost}
    if not record:
        return info
    n = min(len(learner.steps), len(coach))
    steps, coach, phi = learner.steps[:n], coach[:n], phi[:n]
    rewards = [GAMMA * phi[i + 1] - phi[i] for i in range(n - 1)] + [score - phi[n - 1]]
    return dict(info, steps=steps, coach=np.array(coach), rewards=np.array(rewards))


def holdings(g, civs):
    """Each civ's planets and citizens."""
    held, pop = dict.fromkeys(civs, 0), dict.fromkeys(civs, 0)
    for p in g.planets.values():
        if p.owner in held:
            held[p.owner] += 1
            pop[p.owner] += len(p.citizens)
    return held, pop


def harm(pop, peak, rivals):
    """The mean share of each rival's peak citizens it no longer has."""
    return sum(1 - pop[c] / peak[c] if peak[c] else 1.0 for c in rivals) / len(rivals)


# -- training ---------------------------------------------------------------------

def grads_policy(net, x, k, adv, old_logp, clip, ent):
    """Gradient of PPO's clipped objective plus the entropy bonus, for one
    head's choice, to be ascended. Returns (grads, entropy, kl, clipped): kl
    estimates how far the choice's probability has moved since it was drawn,
    (ratio - 1) - log ratio, and clipped says the clip bound it."""
    return _policy(net, x, k, adv, old_logp, clip, ent)[:4]


def grads_mapped(net, decisions, clip, ent):
    """grads_policy summed over the heads of decisions made with a map, and
    the map's weights, the maps read together. `decisions` is [(rows, map,
    advantage)]. Returns (grads, [(entropy, kl, clipped)] per head)."""
    total = {k: np.zeros_like(v) for k, v in net.items()}
    stats, d_pre = [], []
    mps = [mp for _rows, mp, _a in decisions]
    cache = galmap.forward(net, mps)
    for b, (rows, mp, adv) in enumerate(decisions):
        heads = []
        for head, x, k, old in rows:
            cells = mp['targets'].get(head)
            g, e, kl, clipped, dp = _policy(net, x, k, adv, old, clip, ent, galmap.extra(net, cache, b, cells))
            for key, v in g.items():
                total[key] += v
            stats.append((e, kl, clipped))
            heads.append((dp, cells))
        d_pre.append(heads)
    for key, v in galmap.backward(net, mps, cache, d_pre).items():
        total[key] += v
    return total, stats


def _policy(net, x, k, adv, old_logp, clip, ent, extra=None):
    z, h = forward(net, x, extra)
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
    return g, entropy, (ratio - 1) - (logp - old_logp), clipped, dpre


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


def judge_jobs(learner, names, suite, base=JUDGE_SEED, galaxies_=JUDGE_GALAXIES, game=None):
    """Greedy games for one suite: 'drawn' plays `galaxies_` drawn galaxies
    from seed `base`, each seat's opponents picked from `names` by the
    galaxy's seed; 'source' plays every name from both seats of the Single
    Player galaxy; 'client' and 'judge' play both seats of each galaxy of
    that client-built set, the opponent picked by `base` and the galaxy's
    number. `game` (turns, suns, reward) is added to every job."""
    game = game or {}
    if suite == 'source':
        return [dict(learner=learner, opponents=[n], galaxy=None, seat=seat, seed=0,
                     sample=False, record=False, **game) for n in names for seat in (0, 1)]
    if suite in ('client', 'judge'):
        return [dict(learner=learner, opponents=[names[np.random.default_rng(base + i).integers(len(names))]],
                     galaxy=name, seat=seat, seed=0, sample=False, record=False, **game)
                for i, name in enumerate(galaxies.client_names(suite)) for seat in (0, 1)]
    jobs = []
    for i in range(galaxies_):
        r = np.random.default_rng(base + i)
        jobs.append(dict(learner=learner, opponents=[names[k] for k in r.integers(len(names), size=3)],
                         galaxy=base + i, seat=int(r.integers(4)), seed=0,
                         sample=False, record=False, **game))
    return jobs


def judge(learner, pool, names, suite='drawn', base=JUDGE_SEED, galaxies_=JUDGE_GALAXIES, game=None):
    """The mean score of the game's reward over a suite's greedy games, and the games."""
    rows = list(pool.map(play, judge_jobs(learner, names, suite, base, galaxies_, game), chunksize=2))
    return float(np.mean([r['score'] for r in rows])), rows


def stamp():
    """A hash of the simulator code a game's play depends on."""
    h = hashlib.sha256()
    here = os.path.dirname(os.path.abspath(__file__))
    for name in sorted(os.listdir(here)):
        if name.endswith('.py') and name not in UNSTAMPED:
            h.update(name.encode())
            h.update(open(os.path.join(here, name), 'rb').read().replace(b'\r\n', b'\n'))
    return h.hexdigest()[:16]


def save(out, name, net, meta, lists=None):
    """`lists` are saved beside the net as list_HEAD, None as NaN, or as '' in a list of names."""
    kept = {f'list_{h}': np.array(['' if v is None else v for v in c]) if any(isinstance(v, str) for v in c)
            else np.array([np.nan if v is None else v for v in c], float) for h, c in (lists or {}).items()}
    np.savez(os.path.join(out, name + '.npz'), **net, **kept)
    with open(os.path.join(out, name + '.json'), 'w') as f:
        json.dump(meta, f, indent=1)


def train(run, iterations, seed=0, lr=LR, workers=None, runs=1, progress=None,
          reward='margin', turns=TURNS, suns=galaxies.SUNS_PER_CIV, rivals=(), rival_share=0.3,
          heuristics=(), heuristic_share=0.25, init=None, warmup=WARMUP, use_map=False,
          lists=None, stocks=False):
    """Train RUN for `iterations`, appending a row a iteration to its
    curve.jsonl. `progress(done, total)` hears of each game finished. Games
    run `turns` on drawn galaxies of `suns` per civ, scored by `reward`,
    `rival_share` of seats go to the saved models `rivals`, and
    `heuristic_share` of the rest to the named `heuristics`. With `init` the
    strategist starts from that saved net and only the coach learns for the
    first `warmup` iterations. `use_map` gives the strategist a map of the
    galaxy (sim/galmap.py) if it has none, drawn from its own generator so a
    run with a map plays the same games as one without. `lists` replace tool
    heads' choices, {head: choices}, in training and in the saved models;
    `stocks` off holds the strategist's weights on STOCKS at zero."""
    met = [load(path) for path in rivals]
    from . import heuristic
    unknown = [h for h in heuristics if h not in HEURISTICS and h not in heuristic.PRESETS]
    if unknown:
        raise SystemExit(f'unknown heuristics: {unknown}; known: {sorted(HEURISTICS) + sorted(heuristic.PRESETS)}')
    setup = {'reward': reward, 'turns': turns, 'suns': tuple(suns)}
    out = os.path.join(OUT, run)
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(seed)
    plans = sweep.strategies()
    names = list(plans)
    net = new_net(rng, WIDTH, HIDDEN)
    if init:
        net = load(init)
        net = net.get('net', net)
    if not stocks:
        net['W1'][:, STOCK_COLS] = 0

    def mine(n):
        return {'net': n, 'lists': lists} if lists else n
    if use_map and not galmap.has_map(net):
        net.update(galmap.new_map(np.random.default_rng([seed, 14]), HIDDEN))
    warmup = warmup if init else 0
    coach = new_net(rng, len(COACH), COACH_HIDDEN, out_scale=1.0)
    opt, copt = Adam(net, lr), Adam(coach, COACH_LR)
    league, best = [], -9.0
    code = stamp()
    settings = {'seed': seed, 'lr': lr, 'games': GAMES, 'hidden': HIDDEN, 'entropy': ENTROPY,
                'clip': CLIP, 'epochs': EPOCHS, 'lr_end': LR_END, 'random_share': RANDOM_SHARE,
                'reward': reward, 'turns': turns, 'suns': list(suns),
                'rivals': [os.path.abspath(path) for path in rivals], 'rival_share': rival_share if rivals else 0.0,
                'heuristics': list(heuristics), 'heuristic_share': heuristic_share if heuristics else 0.0,
                'init': os.path.abspath(init) if init else None, 'warmup': warmup,
                'map': galmap.has_map(net), 'lists': lists or {}, 'stocks': stocks, 'stamp': code}
    with open(os.path.join(out, 'settings.json'), 'w') as f:
        json.dump(settings, f, indent=1)
    curve = open(os.path.join(out, 'curve.jsonl'), 'a')
    with pools.pool(workers, runs) as pool:
        for it in range(iterations):
            t0 = time.time()
            opt.lr = lr * (1 - (1 - LR_END) * it / max(1, iterations - 1))
            jobs = []
            for _i in range(GAMES):
                opps = []
                for _seat in range(3):
                    if met and rng.random() < rival_share:
                        opps.append(met[rng.integers(len(met))])
                    elif heuristics and rng.random() < heuristic_share:
                        opps.append(heuristics[rng.integers(len(heuristics))])
                    elif league and rng.random() < LEAGUE_SHARE:
                        opps.append(league[rng.integers(len(league))])
                    elif rng.random() < RANDOM_SHARE:
                        opps.append(random_plan(rng))
                    else:
                        opps.append(names[rng.integers(len(names))])
                jobs.append(dict(learner=mine(net), opponents=opps,
                                 galaxy=int(rng.integers(JUDGE_SEED)), seat=int(rng.integers(4)),
                                 seed=int(rng.integers(1 << 30)), sample=True, record=True, **setup))
            games = []
            for game in pool.map(play, jobs, chunksize=2):
                games.append(game)
                if progress:
                    progress(len(games), len(jobs))
            batch = []
            for game in games:
                adv, ret = advantages(game, coach)
                for (rows, _turn, mp), a, rt, cx in zip(game['steps'], adv, ret, game['coach']):
                    batch.append((rows, a, rt, cx, mp))
            advs = np.array([b[1] for b in batch])
            mu, sd = advs.mean(), advs.std() + 1e-8
            ent_sum = n_ent = kl_sum = n_clipped = err_sum = n_err = 0
            for _epoch in range(EPOCHS):
                order = rng.permutation(len(batch))
                for chunk in np.array_split(order, max(1, len(batch) // 256)):
                    g_sum = {k: np.zeros_like(v) for k, v in net.items()}
                    c_sum = {k: np.zeros_like(v) for k, v in coach.items()}
                    mapped = []
                    for j in chunk:
                        rows, a, rt, cx, mp = batch[j]
                        a = (a - mu) / sd
                        if mp is not None and (it >= warmup or net['M'].any() or net['T'].any()):
                            mapped.append((rows, mp, a))
                        else:
                            # a map whose weights into the hidden layer are zero adds nothing to read
                            for _head, x, k, old in rows:
                                g, e, kl, clipped = grads_policy(net, x, k, a, old, CLIP, ENTROPY)
                                ent_sum += e
                                kl_sum += kl
                                n_clipped += clipped
                                n_ent += 1
                                for key in g:
                                    g_sum[key] += g[key]
                        cg, err = coach_grads(coach, cx, rt)
                        err_sum += err
                        n_err += 1
                        for key in c_sum:
                            c_sum[key] += cg[key]
                    for i in range(0, len(mapped), MAP_BATCH):
                        g, stats = grads_mapped(net, mapped[i:i + MAP_BATCH], CLIP, ENTROPY)
                        for key in g_sum:
                            g_sum[key] += g[key]
                        for e, kl, clipped in stats:
                            ent_sum += e
                            kl_sum += kl
                            n_clipped += clipped
                            n_ent += 1
                    if not stocks:
                        g_sum['W1'][:, STOCK_COLS] = 0
                    if it >= warmup:
                        opt.step(net, {k: v / len(chunk) for k, v in g_sum.items()}, ascend=True)
                    copt.step(coach, {k: v / len(chunk) for k, v in c_sum.items()}, ascend=False)
            fixed = [g for g, j in zip(games, jobs) if not any(isinstance(o, dict) for o in j['opponents'])]
            row = {'iteration': it, 'lr': opt.lr, 'margin': float(np.mean([g['margin'] for g in games])),
                   'score': float(np.mean([g['score'] for g in games])),
                   'killed': float(np.mean([g['killed'] for g in games])),
                   'alive': float(np.mean([g['alive'] for g in games])),
                   'fixed_margin': float(np.mean([g['margin'] for g in fixed])) if fixed else None,
                   'won': float(np.mean([g['margin'] > 0 for g in fixed])) if fixed else None,
                   'entropy': ent_sum / max(1, n_ent), 'kl': kl_sum / max(1, n_ent),
                   'clipped': n_clipped / max(1, n_ent), 'coach_error': err_sum / max(1, n_err),
                   'decisions': len(batch), 'seconds': round(time.time() - t0, 1)}
            if it % LEAGUE_EVERY == LEAGUE_EVERY - 1:
                league = (league + [mine({k: v.copy() for k, v in net.items()})])[-LEAGUE_SIZE:]
            if it % EVAL_EVERY == EVAL_EVERY - 1 or it == iterations - 1:
                row['judged_client'], _rows = judge(mine(net), pool, list(VALIDATION), 'judge', game=setup)
                row['judged_drawn'], _rows = judge(mine(net), pool, list(VALIDATION), 'drawn', game=setup)
                parts = [row['judged_client'], row['judged_drawn']]
                if met:
                    row['judged_rivals'], _rows = judge(mine(net), pool, met, 'drawn', game=setup)
                    parts.append(row['judged_rivals'])
                if heuristics:
                    row['judged_heuristics'], _rows = judge(mine(net), pool, list(heuristics), 'drawn', game=setup)
                    parts.append(row['judged_heuristics'])
                score = row['judged'] = float(np.mean(parts))
                meta = dict(settings, iteration=it, judged=score)
                save(out, f'it{it:03d}', net, meta, lists)
                save(out, 'last', net, meta, lists)
                if score > best:
                    best = score
                    save(out, 'best', net, meta, lists)
                row['best'] = best
            curve.write(json.dumps(row) + '\n')
            curve.flush()
            if not progress:
                print(json.dumps(row), flush=True)
            elif 'judged' in row:
                print(f'\n{run} iteration {it}: evaluation {row["judged"]:+.3f}, best {best:+.3f}, '
                      f'entropy {row["entropy"]:.2f}, KL {row["kl"]:.5f}, clipped {row["clipped"]:.1%}',
                      flush=True)


def listed(key, a):
    """A saved list's choices: names, ship counts or numbers, None restored."""
    if a.dtype.kind == 'U':
        return tuple(None if v == '' else str(v) for v in a)
    return tuple(None if np.isnan(v) else int(v) if key == 'list_colony' else float(v) for v in a)


def load(path):
    """A saved net, a model from before the newest features padded with zero
    weights for them, so it plays as it did; with the lists it was trained
    on, {'net': net, 'lists': {head: choices}}."""
    with np.load(path) as z:
        net = {k: z[k] for k in z.files}
    short = WIDTH - net['W1'].shape[1]
    if short > 0:
        net['W1'] = np.hstack([net['W1'], np.zeros((net['W1'].shape[0], short))])
    lists = {k[len('list_'):]: listed(k, net.pop(k)) for k in [k for k in net if k.startswith('list_')]}
    return {'net': net, 'lists': lists} if lists else net


def main(argv=None):
    from . import watch
    ap = argparse.ArgumentParser(description='Train the learned strategist.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    t = sub.add_parser('train')
    t.add_argument('run')
    t.add_argument('iterations', type=int, nargs='?', default=100)
    t.add_argument('--seed', type=int, default=0, help='the run\'s own seed: nets, games, league')
    t.add_argument('--lr', type=float, default=LR)
    t.add_argument('--workers', type=int, help='game workers; by default the cores less one, shared by --runs')
    t.add_argument('--runs', type=int, default=1, help='runs started side by side, to split the cores')
    t.add_argument('--reward', choices=REWARDS, default='margin')
    t.add_argument('--turns', type=int, default=TURNS, help='turns a game')
    t.add_argument('--suns', type=int, nargs=2, default=galaxies.SUNS_PER_CIV, metavar=('LO', 'HI'),
                   help='suns per civ a drawn galaxy picks from')
    t.add_argument('--rival', action='append', default=[], metavar='MODEL.npz',
                   help='a saved model to meet in a share of seats; may repeat')
    t.add_argument('--rival-share', type=float, default=0.3, help='the share of seats given to rivals')
    t.add_argument('--heuristic', action='append', default=[], metavar='NAME',
                   help='a HEURISTICS schedule or sim/heuristic.py preset to meet in a share of seats; may repeat')
    t.add_argument('--heuristic-share', type=float, default=0.25,
                   help='the share of seats not given to rivals that go to heuristics')
    t.add_argument('--init', metavar='MODEL.npz', help='a saved net to start the strategist from')
    t.add_argument('--warmup', type=int, default=WARMUP,
                   help='iterations from --init in which only the coach learns')
    t.add_argument('--map', action='store_true', help='give the strategist a map of the galaxy, sim/galmap.py')
    t.add_argument('--food-max', type=float, help='the highest food margin the food head may pick')
    t.add_argument('--stocks', action='store_true', help='let the strategist read each resource in store')
    t.add_argument('--farm', action='store_true', help='add the farms-first build list to the builds head')
    args = ap.parse_args(argv)
    lists = {}
    if args.food_max:
        lists['food'] = tuple(v for v in FOOD_MARGIN if v is None or v <= args.food_max)
    if args.farm:
        lists['builds'] = FARM_BUILDS
    lists = lists or None
    bar = watch.Bar(args.run, args.iterations)
    train(args.run, args.iterations, args.seed, args.lr, args.workers, args.runs,
          progress=bar.games if bar.on else None, reward=args.reward, turns=args.turns, suns=args.suns,
          rivals=args.rival, rival_share=args.rival_share,
          heuristics=args.heuristic, heuristic_share=args.heuristic_share,
          init=args.init, warmup=args.warmup, use_map=args.map, lists=lists, stocks=args.stocks)
    bar.close()


if __name__ == '__main__':
    main()
