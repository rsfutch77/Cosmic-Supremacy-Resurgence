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
"""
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


PRESETS = {'reactive': Rules()}


class Reactive:
    """A Player steered by Rules."""

    def __init__(self, civ, rules=Rules()):
        self.player, self.rules = sg.Player(civ), rules
        self.alarmed = None     # the last turn a rival at war was in its systems
        self.read = 0           # news items already read

    def threatened(self, g):
        """A rival at war has a ship in a system the civ holds, or a battle
        report came from one of its planets since the last look."""
        pl, civ = self.player, self.player.civ
        held = {p.system for p in g.planets.values() if p.owner == civ}
        for s in fog.visible_ships(g, civ):
            orbit = g.planets.get(s.orbit)
            system = orbit.system if orbit is not None else s.orbit
            if system in held and pl.at_war(g, s.owner):
                return True
        news = g.civs[civ].news
        fought = any(what[0] == 'battle' and g.planets.get(what[1]['planet']) is not None
                     and g.planets[what[1]['planet']].owner == civ
                     for _turn, what in news[self.read:])
        self.read = len(news)
        return fought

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
        pl.goals = sg.Goals(posture=posture, line=line, war=rival, mission=target)
        return pl.act(g)
