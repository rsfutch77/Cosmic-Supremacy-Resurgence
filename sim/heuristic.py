"""
A rule-based strategist that reacts to what its civ sees, where sweep.Scripted
follows a clock (docs/RL_Training_Plan.md, section 8).

It expands, researching economy and then intel, then defends while researching
defence. From `war_from` it is at war with the nearest seen rival, expanding
and researching weapons, and arms while its ready wave's odds against the
target reach `arm_odds` of the launch odds. While a rival at war has ships in a
system it holds, or fought it there, within the last `alarm` turns, it takes
`alarm_posture` and `alarm_line` instead. A side's spec is a PRESETS name
(sweep.make).

Below the goals it can set postures planet by planet (Player.postures): a
threatened planet takes `threatened_posture` for the `alarm` turns, and from
`outposts_from` every planet outside the home system takes `outpost_posture`.
With `fleet_guards`, while a planet of its own is threatened, the fleet
drops the mission and waits at the newest threatened planet instead of the
rally (Player.guard).

It can also change what a posture builds (`expand_builds`, `defend_builds`),
how many colony ships it keeps in hand while expanding, how far settlers
reach, which of the rival's planets the mission takes (`target`), and in
every posture its recruitment, food margin and science share.
"""
import math
from dataclasses import dataclass

from . import combat
from . import fog
from . import strategy as sg


@dataclass(frozen=True)
class Rules:
    intel_from: int = 50        # turn research turns from economy to intel
    settle_from: int = 110      # turn research turns to defence
    settle_posture: str = 'defend'  # posture from settle_from until war
    war_from: int = 200         # turn it goes to war with the nearest seen rival
    war_line: str = 'weapons'   # research at war
    alarm: int = 30             # turns a sighting or battle keeps it alarmed
    alarm_posture: str = 'expand'   # posture while alarmed; defend costs about 0.3 of margin
    alarm_line: str = 'defence'     # research while alarmed
    arm_odds: float = 0.8       # share of sg.OUTNUMBER the wave's odds must reach to arm
    threatened_posture: str = None  # a threatened planet's own posture; None keeps the civ's
    outpost_posture: str = None     # posture of planets outside the home system; None keeps the civ's
    outposts_from: int = 200        # turn outposts take outpost_posture
    fleet_guards: bool = False      # the fleet drops the mission to guard the newest threatened planet
    target: str = 'home'            # 'home' once seen, else nearest; 'nearest'; or 'populous', most citizens seen
    settle_reach: float = sg.SETTLE_REACH   # distance at which a colony target is worth half
    colony_ships: int = None        # colony ships in hand while expanding; None keeps sg.COLONY_SHIPS
    expand_builds: tuple = None     # (facility, how many) while expanding; None keeps sg.BUILDS
    defend_builds: tuple = None     # (facility, how many) while defending; None keeps sg.BUILDS
    recruit: int = None             # percent, every posture; None keeps sg.RECRUIT
    food_margin: float = None       # every posture; None keeps sg.FOOD_MARGIN
    science_share: float = None     # every posture; None keeps sg.SCIENCE_SHARE


PRESETS = {
    'reactive': Rules(),
    'guarded': Rules(settle_from=160, threatened_posture='defend'),    # defends 160 to 200 and where threatened
    'settler': Rules(settle_from=160, threatened_posture='defend', colony_ships=30,
                     target='nearest', alarm_line='hulls'),     # guarded, with 30 colony ships in hand
    'farmer': Rules(settle_from=160, threatened_posture='defend', colony_ships=30,
                    target='nearest', alarm_line='hulls', food_margin=1.2),   # settler, farming for 1.2 surplus
}


class Reactive:
    """A Player steered by Rules."""

    def __init__(self, civ, rules=Rules()):
        self.player, self.rules = sg.Player(civ), rules
        pl = self.player
        pl.settle_reach = rules.settle_reach
        if rules.colony_ships is not None:
            pl.colony_ships = {'expand': rules.colony_ships}
        for posture, builds in (('expand', rules.expand_builds), ('defend', rules.defend_builds)):
            if builds is not None:
                pl.builds[posture] = tuple(tuple(b) for b in builds)
        for attr in ('recruit', 'food_margin', 'science_share'):
            if getattr(rules, attr) is not None:
                setattr(pl, attr, dict.fromkeys(sg.POSTURES, getattr(rules, attr)))
        self.alarmed = None     # the last turn a rival at war was in its systems
        self.read = 0           # news items already read
        self.threats = {}       # planet -> the last turn it was threatened

    def threatened(self, g):
        """A rival at war has a ship in a system the civ holds, which
        threatens every planet it holds there, or a battle report came from
        one of its planets since the last look, which threatens that planet."""
        pl, civ = self.player, self.player.civ
        held = {}
        for p in g.planets.values():
            if p.owner == civ:
                held.setdefault(p.system, []).append(p.oid)
        hit = set()
        for s in fog.visible_ships(g, civ):
            orbit = g.planets.get(s.orbit)
            system = orbit.system if orbit is not None else s.orbit
            if system in held and pl.at_war(g, s.owner):
                hit.update(held[system])
        news = g.civs[civ].news
        for _turn, what in news[self.read:]:
            planet = g.planets.get(what[1]['planet']) if what[0] == 'battle' else None
            if planet is not None and planet.owner == civ:
                hit.add(planet.oid)
        self.read = len(news)
        for oid in hit:
            self.threats[oid] = g.turn
        return bool(hit)

    def local(self, g):
        """Postures planet by planet and the fleet's guard post."""
        r, pl, turn = self.rules, self.player, g.turn
        mine = [p for p in g.planets.values() if p.owner == pl.civ]
        home = g.planets.get(pl.home)
        postures = {}
        if r.outpost_posture is not None and turn >= r.outposts_from and home is not None:
            postures.update((p.oid, r.outpost_posture) for p in mine if p.system != home.system)
        live = {oid: t for oid, t in self.threats.items() if turn - t < r.alarm}
        if r.threatened_posture is not None:
            postures.update((oid, r.threatened_posture) for oid in live
                            if g.planets[oid].owner == pl.civ)
        pl.postures = postures
        newest = [oid for oid in live if g.planets[oid].owner == pl.civ]
        pl.guard = max(newest, key=lambda oid: (live[oid], oid)) if r.fleet_guards and newest else None

    def aim(self, g, rival, target):
        """The rival's planet the mission takes, by `target`."""
        r, pl = self.rules, self.player
        if rival is None or r.target == 'home':
            return target
        seen = [(oid, pop) for oid, (owner, pop, _turn) in pl.seen_planets(g).items() if owner == rival]
        base = g.planets.get(pl.home) or sg.rally([p for p in g.planets.values() if p.owner == pl.civ])
        far = lambda oid: math.dist(g.planets[oid].pos, base.pos)
        if not seen:
            return target
        if r.target == 'nearest':
            return min(seen, key=lambda x: (far(x[0]), x[0]))[0]
        return max(seen, key=lambda x: (x[1], -far(x[0]), -x[0]))[0]

    def odds(self, g, target):
        """The ready warships and bombers at home against the target."""
        pl, civ = self.player, g.civs[self.player.civ]
        ready = [s for s in g.ships.values() if s.owner == pl.civ and s.orbit == pl.home
                 and s.order is None and s.design in g.designs
                 and sg.kind_of(g.designs[s.design]) in ('warship', 'bomber')
                 and len(s.crew) >= combat.crew_needed(g.designs[s.design], civ)]
        return pl.odds_against(g, ready, target) if ready else 0.0

    def act(self, g):
        from .sweep import foe
        r, pl, turn = self.rules, self.player, g.turn
        if self.threatened(g):
            self.alarmed = turn
        rival, target = foe(g, pl) if turn >= r.war_from else (None, None)
        target = self.aim(g, rival, target)
        if self.alarmed is not None and turn - self.alarmed < r.alarm:
            posture, line = r.alarm_posture, r.alarm_line
        elif rival is not None:
            close = target is not None and self.odds(g, target) >= r.arm_odds * sg.OUTNUMBER
            posture, line = ('arm' if close else 'expand'), r.war_line
        elif turn >= r.settle_from:
            posture, line = r.settle_posture, 'defence'
        elif turn >= r.intel_from:
            posture, line = 'expand', 'intel'
        else:
            posture, line = 'expand', 'economy'
        self.local(g)
        pl.goals = sg.Goals(posture=posture, line=line, war=rival,
                            mission=None if pl.guard is not None else target)
        return pl.act(g)
