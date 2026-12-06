"""
Varied starting galaxies for training (docs/RL_Training_Plan.md, M3).

    py -3.14 -m sim.galaxies [seed ...]

A galaxy is drawn from a real generated one. Its systems are resampled with
their planets as the client generated them, laid out at the source's density
in a space sized to the number of systems, and every civ gets a copy of the
source's first civ: its homeworld, its starting ships and its design. Homes are
in random systems at least HOME_SPACING apart, so some rivals start close and
some far. The client never sees these galaxies; they exist
so the strategist meets more than one map.

`draw(seed)` picks the size and the number of civs; `make` builds one to order.
`of(spec)` loads a game's galaxy: None for the source, a seed to draw, or the
name of a galaxy the client built (sim/client_galaxies.py), kept for assessment.
"""
import copy
import math
import os
import random
import sys

from . import fog
from . import load as sl
from . import state as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'client', 'SinglePlayerGalaxy.dat')
CLIENT = os.path.join(ROOT, 'sim', 'client_galaxies')     # client_NN.dat
CIVS = (2, 3, 4)                    # civs per drawn galaxy
SUNS_PER_CIV = (6, 12)              # the Single Player galaxy has 16
MIN_SUNS = 10
SPACING = 115.0                     # nearest suns in the source are 124 apart
HOME_SPACING = 250.0                # the source's two homes are 291 apart
NAME = 'Civ {}'

_sources = {}


def source(path=SOURCE):
    """The source galaxy, loaded once per process, with its homes filled in."""
    if path not in _sources:
        _sources[path] = capitals(sl.load_path(path))
    return _sources[path]


def of(spec, suns=SUNS_PER_CIV):
    """`suns` is the range of suns per civ a drawn galaxy picks from."""
    if spec is None:
        return source()
    if isinstance(spec, str):
        return source(os.path.join(CLIENT, spec + '.dat'))
    return draw(spec, suns=suns)


def client_names(kind='client'):
    """One set of client-built galaxies, `client` or `judge`, by name in number order."""
    if not os.path.isdir(CLIENT):
        return []
    return sorted(n[:-4] for n in os.listdir(CLIENT) if n.startswith(kind + '_') and n.endswith('.dat'))


def capitals(g):
    """Fill g.homes with each civ's one planet, for a galaxy at its start."""
    if not g.homes:
        for c in g.civs:
            owned = sorted(p.oid for p in g.planets.values() if p.owner == c)
            if owned:
                g.homes[c] = owned[0]
    return g


def draw(seed, path=SOURCE, suns=SUNS_PER_CIV):
    rng = random.Random(seed)
    civs = rng.choice(CIVS)
    suns = max(MIN_SUNS, civs * rng.randint(*suns))
    return make(seed, civs, suns, path)


def _layout(rng, n, src):
    """n sun positions at the source's density, no two closer than SPACING."""
    lo = [min(p[i] for p in src.suns.values()) for i in range(3)]
    hi = [max(p[i] for p in src.suns.values()) for i in range(3)]
    scale = (n / len(src.suns)) ** (1 / 3)
    while True:
        size = [(h - l) * scale for l, h in zip(lo, hi)]
        out = []
        for _try in range(n * 400):
            p = tuple(l + rng.random() * s for l, s in zip(lo, size))
            if all(math.dist(p, q) >= SPACING for q in out):
                out.append(p)
                if len(out) == n:
                    return out
        scale *= 1.05


def _homes(rng, points, k):
    """k indices into points, at random but no two closer than HOME_SPACING;
    spread as far apart as they go when the galaxy is too small for that."""
    for _try in range(500):
        picked = rng.sample(range(len(points)), k)
        if all(math.dist(points[a], points[b]) >= HOME_SPACING
               for i, a in enumerate(picked) for b in picked[i + 1:]):
            return picked
    picked = [rng.randrange(len(points))]
    while len(picked) < k:
        picked.append(max((i for i in range(len(points)) if i not in picked),
                          key=lambda i: min(math.dist(points[i], points[j]) for j in picked)))
    return picked


def make(seed, civs=2, suns=32, path=SOURCE):
    src = source(path)
    rng = random.Random(seed)
    template = min(src.civs)
    t_civ, t_home = src.civs[template], src.planets[src.homes[template]]
    t_ships = [s for s in src.ships.values() if s.owner == template]
    t_designs = {d.oid: d for d in src.designs.values() if d.owner == template}
    owned = set(src.homes.values())
    pool = [[p for p in src.system_planets[s] if p not in owned] for s in src.suns]
    pool = [ps for ps in pool if ps]

    g = st.Galaxy(turn=0, content_version=src.content_version, market=list(src.market),
                  high_water=0, suns={}, radius={}, civs={}, planets={}, ships={},
                  fleets={}, designs={}, treaties={}, homeworld_changes=src.homeworld_changes)
    ids = iter(range(1, 10 ** 6))
    positions = _layout(rng, suns, src)
    for pos in positions:
        planets = rng.choice(pool)
        old_sun = src.planets[planets[0]].system
        sid = next(ids)
        g.suns[sid] = pos
        g.radius[sid] = src.radius.get(old_sun, 0.0)
        g.system_planets[sid] = []
        for old in planets:
            p = copy.deepcopy(src.planets[old])
            p.oid, p.system = next(ids), sid
            p.pos = tuple(a + (b - c) for a, b, c in zip(pos, p.pos, src.suns[old_sun]))
            g.planets[p.oid] = p
            g.radius[p.oid] = src.radius.get(old, 0.0)
            g.system_planets[sid].append(p.oid)

    homes = _homes(rng, positions, civs)
    sids = list(g.suns)
    for n, i in enumerate(homes, 1):
        sid = sids[i]
        civ = copy.deepcopy(t_civ)
        civ.oid, civ.name, civ.uid = next(ids), NAME.format(n), 19 + n
        civ.explored, civ.seen = set(), {}
        g.civs[civ.oid] = civ
        slot = rng.choice(g.system_planets[sid])
        home = copy.deepcopy(t_home)
        home.oid, home.system, home.pos = slot, sid, g.planets[slot].pos
        home.owner, home.name = civ.oid, f"{civ.name}'s HQ"
        home.citizens = [(c[0], civ.oid, 0) for c in home.citizens]
        home.rulers = [(civ.oid, 100.0, 0, -1)]
        home.military = [(job, civ.oid) for job, _o in home.military]
        g.planets[slot] = home
        g.radius[slot] = src.radius.get(t_home.oid, g.radius[slot])
        g.homes[civ.oid] = slot
        renamed = {}
        for d in t_designs.values():
            nd = copy.deepcopy(d)
            nd.oid, nd.owner = next(ids), civ.oid
            g.designs[nd.oid] = nd
            renamed[d.oid] = nd.oid
        for s in t_ships:
            ns = copy.deepcopy(s)
            ns.oid, ns.owner, ns.pos, ns.orbit = next(ids), civ.oid, home.pos, slot
            ns.design = renamed[s.design]
            ns.crew = [(job, civ.oid) for job, _o in ns.crew]
            g.ships[ns.oid] = ns
    for c in g.civs:
        fog.look(g, c, g.planets[g.homes[c]].system)
    g.player = min(g.civs)
    g.high_water = next(ids) - 1
    return g


def describe(g):
    homes = [g.planets[h].system for h in g.homes.values()]
    gaps = [math.dist(g.suns[a], g.suns[b]) for i, a in enumerate(homes) for b in homes[i + 1:]]
    return (f'{len(g.civs)} civs, {len(g.suns)} systems, {len(g.planets)} planets, '
            f'homes {min(gaps):.0f} to {max(gaps):.0f} apart')


if __name__ == '__main__':
    for arg in sys.argv[1:] or ['0', '1', '2', '3', '4']:
        print(arg, describe(draw(int(arg))))
