"""
A colonizing policy: crew colony ships, then send them where they settle best
============================================================================
    pol = Colonizer(g, civ, 'phased')
    actions = pol.act(g)                   # crew, colonise, move, scout orders

The crew step is the admiral rule "sufficiently man ships of Colony Ship in
orbit with Stationed Military": a colony ship that sits in orbit of one of the
civ's planets takes the crew it needs from that planet's soldiers. The send
step picks each idle, crewed colony ship's target by one of three rankings:

    nearest   the closest open planet in a system the civ has entered
    expand    the ai_player's score: space, minus 10 per turn of flight, plus 30
              for a system the civ already holds
    phased    the Human Governor's order: every open planet in the home system,
              then one in each of the four nearest systems, then the rest of
              those four, then stop. Within a phase a planet ranks by ore, then
              food, then science and production

`done` is true once the phased order has nothing left to settle.
"""
import math

from . import combat
from . import economy as ec
from . import movement as mv

TURN_WEIGHT = 10.0
SAME_SYSTEM_BONUS = 30.0
NEAR_SYSTEMS = 4


def _colony(g, s):
    d = g.designs.get(s.design)
    return d is not None and ec.COLONY_MODULE in (d.parts.get('modules') or ())


class Colonizer:
    def __init__(self, g, civ, ranking):
        self.civ, self.ranking = civ, ranking
        mine = g.civ_planets(civ)
        self.home = min(mine, key=lambda p: p.oid).system if mine else None
        self.claims = {}                 # ship id -> planet id it was sent to
        self.done = False
        self.chosen = None               # the system ids phased settles

    # target lists

    def _open(self, g):
        civ = g.civs[self.civ]
        taken = set(self.claims.values())
        return [p for p in g.planets.values()
                if not p.owner and p.rates and p.system in civ.explored
                and p.oid not in taken]

    def _held(self, g):
        return {p.system for p in g.civ_planets(self.civ)}

    @staticmethod
    def _value(p):
        food, work, science = p.rates
        return (p.ore_rate or 0, food, science + work)

    def _near_systems(self, g):
        if self.chosen is None:
            origin = g.suns[self.home]
            ranked = sorted((math.dist(origin, pos), sid) for sid, pos in g.suns.items()
                            if sid != self.home)
            self.chosen = [sid for _d, sid in ranked[:NEAR_SYSTEMS]]
        return self.chosen

    def _phased_pick(self, g, open_planets):
        """(planet, None) to settle, ('scout', system) to look first, or None."""
        held = self._held(g)
        civ = g.civs[self.civ]
        home = [p for p in open_planets if p.system == self.home]
        if home:
            return max(home, key=self._value), None
        near = self._near_systems(g)
        unseen = [s for s in near if s not in civ.explored]
        fresh = [p for p in open_planets if p.system in near and p.system not in held]
        if fresh:
            return max(fresh, key=self._value), None
        rest = [p for p in open_planets if p.system in near]
        if rest and not unseen:
            return max(rest, key=self._value), None
        if unseen:
            return None, unseen
        return None, None

    # per-ship choice

    def _score(self, g, ship, p):
        d = math.dist(ship.pos, p.pos)
        if self.ranking == 'nearest':
            return -d
        v = mv.speed(g, ship) or 1.0
        eta = math.ceil(d / v)
        same = p.system in self._held(g)
        return ec.usable_space(p, g.civs[self.civ]) - TURN_WEIGHT * eta \
            + (SAME_SYSTEM_BONUS if same else 0.0)

    def act(self, g):
        out = []
        civ = self.civ
        alive = {s.oid for s in g.ships.values()}
        for sid in [k for k in self.claims if k not in alive
                    or g.planets[self.claims[k]].owner]:
            del self.claims[sid]
        ships = [s for s in g.ships.values() if s.owner == civ and _colony(g, s)]
        # the admiral: man colony ships in orbit of an own planet
        for s in ships:
            here = g.planets.get(s.orbit)
            need = combat.crew_needed(g.designs[s.design], g.civs[civ])
            if here is not None and here.owner == civ and len(s.crew) < need \
                    and len(here.military) >= need - len(s.crew):
                out.append(('crew', s.oid, need - len(s.crew)))
        # the bot: send each idle crewed ship
        pool = self._open(g)
        for s in ships:
            if s.order is not None or not s.crew:
                continue
            need = combat.crew_needed(g.designs[s.design], g.civs[civ])
            if len(s.crew) < need:
                continue
            if self.ranking == 'phased':
                target, look = self._phased_pick(g, pool)
                if target is None and look is None:
                    self.done = True
                    continue
                if target is None:
                    sun = min(look, key=lambda sid: math.dist(s.pos, g.suns[sid]))
                    out.append(('move', s.oid, sun))
                    continue
            else:
                if not pool:
                    out.append(('scout', s.oid))
                    continue
                target = max(pool, key=lambda p: self._score(g, s, p))
            self.claims[s.oid] = target.oid
            pool = [p for p in pool if p.oid != target.oid]
            out.append(('colonise', s.oid, target.oid))
        return out
