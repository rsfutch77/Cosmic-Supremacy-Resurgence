"""
test_galaxies.py: drawn galaxies are whole and playable
=======================================================
    server\\.venv\\Scripts\\python.exe sim\\tests\\test_galaxies.py

Draws galaxies from the Single Player galaxy (sim/galaxies.py) and checks that
every object is where its references say, that every civ starts as the
source's does, that the same seed draws the same galaxy, and that scripted
war strategies play one through without a refused order. Also checks that the
margin (sim/sweep.py `outcome`) keeps its two-civ meaning.
"""
import collections
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from sim import galaxies                                        # noqa: E402
from sim import sweep                                           # noqa: E402
from sim.env import Env                                         # noqa: E402

PASS, FAIL = [], []
SEEDS = range(12)


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def whole(g):
    """What is wrong with a galaxy's references, as a list of strings."""
    out = []
    ids = list(g.suns) + list(g.planets) + list(g.civs) + list(g.designs) + list(g.ships)
    if len(ids) != len(set(ids)):
        out.append('an id is used twice')
    if max(ids) > g.high_water:
        out.append('high_water is below an id in use')
    for sid, planets in g.system_planets.items():
        out += [f'planet {p} not in system {sid}' for p in planets if g.planets[p].system != sid]
    for s in g.ships.values():
        if g.designs[s.design].owner != s.owner:
            out.append(f'ship {s.oid} flies another civ\'s design')
        if g.planets[s.orbit].owner != s.owner:
            out.append(f'ship {s.oid} is not at its home')
        if any(o != s.owner for _j, o in s.crew):
            out.append(f'ship {s.oid} has another civ\'s crew')
    for c, home in g.homes.items():
        p = g.planets[home]
        if p.owner != c or any(x[1] != c for x in p.citizens):
            out.append(f'civ {c} does not own its home and people')
        if g.civs[c].explored != {p.system}:
            out.append(f'civ {c} starts knowing more than its home system')
    return out


def main():
    src = galaxies.source()
    print('drawn galaxies')
    drawn = [galaxies.draw(s) for s in SEEDS]
    check('every drawn galaxy is whole', [w for g in drawn for w in whole(g)], [])
    check('2, 3 and 4 civs are all drawn', sorted({len(g.civs) for g in drawn}), [2, 3, 4])
    check('galaxies run smaller than the source',
          any(len(g.suns) < len(src.suns) for g in drawn))
    check('no two suns closer than the spacing', min(
        math.dist(a, b) for g in drawn for i, a in enumerate(g.suns.values())
        for b in list(g.suns.values())[i + 1:]) >= galaxies.SPACING)
    t = src.planets[src.homes[min(src.civs)]]
    check('every homeworld is the source\'s', all(
        (p.rates, p.base_space, p.facilities, len(p.citizens)) ==
        (t.rates, t.base_space, t.facilities, len(t.citizens))
        for g in drawn for p in (g.planets[h] for h in g.homes.values())))
    ships = collections.Counter(s.owner for s in src.ships.values())[min(src.civs)]
    check('every civ has the source\'s starting ships', all(
        collections.Counter(s.owner for s in g.ships.values()) == {c: ships for c in g.civs}
        for g in drawn))
    a, b = galaxies.draw(5), galaxies.draw(5)
    check('a seed draws the same galaxy', (a.suns, sorted(a.planets), a.homes) ==
          (b.suns, sorted(b.planets), b.homes))
    check('the source galaxy has its two homes', src.homes, sweep.HOMES)

    print('a four-civ game')
    g0 = next(g for g in drawn if len(g.civs) == 4)
    plans = sweep.strategies()
    names = ['expand/hulls > war@120', 'grow/economy > war@60', 'arm/weapons war', 'expand/defence']
    env = Env(g0, horizon=200)
    env.reset()
    sides = {c: sweep.make(n, c, plans) for c, n in zip(sorted(g0.civs), names)}
    refused = []
    for _t in range(200):
        _o, _r, _d, info = env.step({c: s.act(env.g) for c, s in sides.items()})
        refused += [x for v in info.values() for x in v]
    check('no order is refused', refused[:3], [])
    at_war = {c for c in g0.civs if any(v == 1 for v in env.g.civs[c].stances.values())}
    check('the war strategies declare war', len(at_war) >= 2)
    margins = [sweep.outcome(env.g, c) for c in g0.civs]
    check('every margin lies in -1..+1', all(-1 <= m <= 1 for m in margins))

    print('the margin')
    g = galaxies.source()
    check('two civs at the start split evenly', [sweep.outcome(g, c) for c in sorted(g.civs)], [0.0, 0.0])
    a, b = sorted(g.civs)
    home_a, home_b = g.planets[g.homes[a]], g.planets[g.homes[b]]
    home_a.owner = b
    check('a civ left with no citizens scores -1 and its rival +1',
          [sweep.outcome(g, a), sweep.outcome(g, b)], [-1.0, 1.0])
    colony = next(p for p in g.planets.values() if p.owner in (None, 0))
    colony.owner, colony.citizens = a, list(home_a.citizens) + list(home_b.citizens) + [home_a.citizens[0]]
    check('a civ that lost its homeworld but holds more citizens elsewhere scores above 0',
          sweep.outcome(g, a) > 0)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
