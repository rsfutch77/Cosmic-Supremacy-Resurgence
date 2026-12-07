"""
Governors against the scripted baseline
=======================================
    python -m sim.governor_compare [--turns 200] [--governors "<folder>"] [--seat 0|1] [--galaxy file.dat]

Plays the same galaxy (`client/SinglePlayerGalaxy.dat`) once per arm, with the
rival on the scripted baseline each time, and prints the first civ's growth:

    baseline        the baseline runs everything
    colonize        the Colonize governor runs every planet; the baseline still
                    crews and sends colony ships and picks research
    colonize + SC   the same, with the homeworld named "HQ SC" so that Colonize
                    builds colony ships there above 10 citizens
    ... + nearest   an admiral crews the colony ships and a bot (sim/colonizer.py)
    ... + expand    sends them: to the nearest planet, by the ai_player's score,
    ... + phased    or in the Human Governor's phases

Governors run before the tick and again after it. A planet with no governor
takes Colonize when its owner colonises it.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'server', 'dev_tools'))

import gov_md                                                    # noqa: E402

from sim import baseline                                         # noqa: E402
from sim import colonizer as cz                                  # noqa: E402
from sim import governors as gv                                  # noqa: E402
from sim import reward as rw                                     # noqa: E402
from sim.env import Env                                          # noqa: E402

GALAXY = os.path.join(ROOT, 'client', 'SinglePlayerGalaxy.dat')
DRIVE = r'G:\My Drive\Gaming\Cosmic Supremacy\Governors'
SKIP = {'README', 'Human Governor', 'Game Notes', 'Probe checklist', 'Probe checklist 2'}
WEALTH = 99
GOVERNED = ('jobs', 'recruit', 'facility', 'ship')          # what the governors take over
SHIPS = ('crew', 'colonise', 'scout')                        # what the colonizer takes over


def governor_set(g, civ, folder):
    names = sorted(f[:-3] for f in os.listdir(folder)
                   if f.endswith('.md') and f[:-3] not in SKIP)
    objs = {n: gov_md.read(os.path.join(folder, n + '.md')) for n in names}
    ids = {n: 100 + i for i, n in enumerate(names)}
    design = min(d for d, x in g.designs.items() if x.owner == civ)
    gov_md.bind(list(objs.values()), ids, {'Wealth': WEALTH}, {'Colony Ship': design})
    return gv.GovernorSet({ids[n]: o for n, o in objs.items()}, strict=False,
                          wealth_queues=[WEALTH]), ids['Colonize']


def play(arm, turns, folder, ranking=None, seat=0, galaxy=GALAXY):
    env = Env.from_blob(galaxy, horizon=turns, observe=False, reward=False)
    env.reset()
    me, them = env.played[seat], env.played[1 - seat]
    gs = colonize = None
    if arm != 'baseline':
        gs, colonize = governor_set(env.g, me, folder)
        if arm != 'colonize':
            home = min(p.oid for p in env.g.planets.values() if p.owner == me)
            env.g.planets[home].name = 'HQ SC'
    bot = cz.Colonizer(env.g, me, ranking) if ranking else None
    rows = []
    for _ in range(turns):
        g = env.g
        mine = g.civ_planets(me)
        if gs:
            for p in mine:
                if not p.governor:
                    p.governor = colonize
            gv.run_all(g, gs, me)
        acts = baseline.act(g, me)
        if gs:
            acts = [a for a in acts if a[0] not in GOVERNED]
        if bot:
            acts = [a for a in acts if a[0] not in SHIPS] + bot.act(g)
            if bot.done and 'SC' in env.g.planets[home].name:
                env.g.planets[home].name = 'HQ SS'      # phase 4: no more colony ships
        env.step({me: acts, them: baseline.act(g, them)})
        if gs:
            for p in env.g.civ_planets(me):
                if not p.governor:
                    p.governor = colonize
            gv.run_all(env.g, gs, me)
        if env.g.turn % 25 == 0:
            rows.append(snapshot(env.g, me))
    return rows, gs


def snapshot(g, civ):
    mine = g.civ_planets(civ)
    c = g.civs[civ]
    ships = sum(1 for s in g.ships.values() if s.owner == civ)
    return dict(turn=g.turn, planets=len(mine), citizens=sum(len(p.citizens) for p in mine),
                facilities=sum(sum(p.facilities.values()) for p in mine),
                soldiers=sum(len(p.military) for p in mine), ships=ships,
                credits=c.credits, techs=len(c.completed or ()))


def main(argv):
    turns = int(argv[argv.index('--turns') + 1]) if '--turns' in argv else 200
    folder = argv[argv.index('--governors') + 1] if '--governors' in argv else DRIVE
    seat = int(argv[argv.index('--seat') + 1]) if '--seat' in argv else 0
    galaxy = argv[argv.index('--galaxy') + 1] if '--galaxy' in argv else GALAXY
    out = {}
    arms = (('baseline', None), ('colonize', None), ('colonize + SC', None),
            ('+ nearest', 'nearest'), ('+ expand', 'expand'), ('+ phased', 'phased'))
    for arm, ranking in arms:
        rows, gs = play(arm, turns, folder, ranking, seat, galaxy)
        out[arm] = rows
        if gs and gs.skipped:
            print(f'{arm}: not modelled {gs.skipped}')
    keys = ('planets', 'citizens', 'facilities', 'soldiers', 'ships', 'credits', 'techs')
    print(f'{"turn":>5}  {"arm":<14}' + ''.join(f'{k:>11}' for k in keys))
    for i in range(len(out['baseline'])):
        for arm, rows in out.items():
            r = rows[i]
            print(f'{r["turn"]:>5}  {arm:<15}' + ''.join(f'{r[k]:>11}' for k in keys))
        print()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
