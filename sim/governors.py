"""
Governors in the simulator
==========================
A governor is a list of rules the client runs top to bottom on each planet it
governs, so a later rule wins over an earlier one. The rule objects are the
ones `server/dev_tools/gov_encode.py` writes into saves, built from the
Markdown files by `gov_md.py`, so the simulator and the client run one
description.

    gs = GovernorSet({203: growth, 204: colonize})      # object id -> Governor
    run_planet(g, planet, gs)                           # one planet, one turn
    run_all(g, gs, civ)                                 # every planet the civ governs

Rule semantics, from the client:
    - every rule and group holds its own conditions, joined by one connector
    - Convert moves one citizen at a time and checks its conditions before each
      move, so "While Scientists are under 25%" stops at 25% and a rule with an
      unrelated condition moves them all
    - Run Governor runs the other governor's rules in place

What is not modelled raises `NotModelled` unless `strict` is off, when the
condition reads false and the name is collected in `GovernorSet.skipped`.
"""
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_d = os.path.join(ROOT, 'server', 'dev_tools')
if _d not in sys.path:
    sys.path.insert(0, _d)

import gov_encode as ge                                          # noqa: E402

from . import economy as ec                                      # noqa: E402
from . import orders as od                                       # noqa: E402
from . import scans as sc                                        # noqa: E402

MAX_DEPTH = 8


class NotModelled(Exception):
    """A rule or condition the simulator has no state for."""


class GovernorSet:
    def __init__(self, governors, strict=True, wealth_queues=()):
        self.by_id = dict(governors)
        self.wealth_queues = set(wealth_queues)
        self.strict = strict
        self.skipped = {}               # what was skipped -> times

    def skip(self, what):
        if self.strict:
            raise NotModelled(what)
        self.skipped[what] = self.skipped.get(what, 0) + 1


# conditions

def _cmp(op, have, want):
    return have > want if op == 'higher' else have < want


def _citizens(p):
    return len(p.citizens)


def _count_of(p, what):
    if what == ge.CITIZEN:
        return _citizens(p)
    if what == ge.MILITARY:
        return len(p.military)
    return p.jobs().get(what, 0)


def _progress_percent(g, p):
    cost = od.cost_of(g, p)
    if not cost:
        return 0
    return 100 * p.production.progress / cost


def holds(g, p, c, gs):
    civ = g.civs[p.owner]
    if isinstance(c, ge.Count):
        have = _count_of(p, c.what)
        if c.unit == ge.ABSOLUTE:
            return _cmp(c.op, have, c.value)
        base = _citizens(p) if c.unit == ge.PCT_COUNT else ec.max_pop(p, ec.space_bonus(civ))
        return _cmp(c.op, have * 100, c.value * base)
    if isinstance(c, ge.FacilityCount):
        return _cmp(c.op, p.facilities.get(c.facility, 0), c.value)
    if isinstance(c, ge.ScanCount):
        return _cmp(c.op, (civ.scans or {}).get(c.scan, 0), c.value)
    if isinstance(c, ge.Turn):
        return _cmp(c.op, g.turn, c.value)
    if isinstance(c, ge.NameContains):
        return c.text in p.name
    if isinstance(c, ge.PlanetSpace):
        return _cmp(c.op, ec.usable_space(p, civ), c.value)
    if isinstance(c, ge.Resource):
        if c.kind == ge.STOCK:
            return _cmp(c.op, (civ.resources or [0] * 5)[c.mineral], c.value)
        if c.kind == ge.BASE_PER_MINER:
            have = p.ore_rate if p.ore == c.mineral else 0
            return _cmp(c.op, have or 0, c.value)
        made = sum(q.jobs().get(ec.MINER, 0) * ec.miner_yield(q, civ)
                   for q in g.civ_planets(p.owner) if q.ore == c.mineral)
        return _cmp(c.op, made, c.value)
    if isinstance(c, ge.GrowthProgress):
        store, cap = p.food if p.food else (0, 1)
        return _cmp(c.op, store * 100, c.percent * cap)
    if isinstance(c, ge.RecruitRate):
        return _cmp(c.op, p.recruit or 0, c.percent)
    if isinstance(c, ge.NoProduction):
        return p.production is None or p.production.kind == 'WLTH'
    if isinstance(c, ge.CurrentFacility):
        return p.production is not None and p.production.kind == 'FCLT'
    if isinstance(c, ge.CurrentDesign):
        return p.production is not None and p.production.kind == 'SHIP'
    if isinstance(c, ge.CurrentScan):
        return p.production is not None and p.production.kind == 'SCAN'
    if isinstance(c, ge.ProductionProgress):
        if p.production is None or p.production.kind == 'WLTH':
            return False
        return _cmp(c.op, _progress_percent(g, p), c.percent)
    if isinstance(c, ge.Unmanned):
        for s in g.ships.values():
            d = g.designs.get(s.design)
            if s.owner == p.owner and s.orbit == p.oid and d is not None \
                    and len(s.crew) < od.seats_of(d):
                return True
        return False
    if isinstance(c, ge.LowMoney):
        return _low_on_money(g, civ)
    gs.skip(type(c).__name__)
    return False


def _low_on_money(g, civ):
    """The treasury runs out within 10 turns at the income the planets would
    make now: the last tick's, moved by the bankers added since."""
    if civ.credits is None:
        return False
    bankers = sum(1 for q in g.civ_planets(civ.oid if hasattr(civ, "oid") else civ) for c in q.citizens if c[0] == ec.BANKER)
    income = (getattr(civ, 'income', 0) or 0)         + ec.INCOME_PER_BANKER * (bankers - getattr(civ, 'income_bankers', bankers))
    return income < 0 and civ.credits + 10 * income <= 0


def conds_hold(g, p, conds, connector, gs):
    if not conds:
        return True
    results = (holds(g, p, c, gs) for c in conds)
    return any(results) if connector == 'or' else all(results)


# actions

CONVERT_ORDER = (ec.WORKER, ec.MINER, ec.BANKER, ec.SCIENTIST, ec.FARMER)


def _move_one(p, src, dst):
    """Move one citizen from job `src` (or any job for CITIZEN) to `dst`."""
    pick = None
    for i, c in reversed(list(enumerate(p.citizens))):
        if c[0] == dst:
            continue
        if src == ge.CITIZEN or c[0] == src:
            pick = i
            break
    if pick is None:
        return False
    c = p.citizens[pick]
    p.citizens[pick] = (dst, c[1], c[2])
    return True


def _convert(g, p, rule, gs):
    while conds_hold(g, p, rule.conds, rule.connector, gs):
        if not _move_one(p, rule.from_id, rule.to_id):
            break
    p.citizens.sort()


def _consumption(p, civ):
    pop = _citizens(p)
    return pop * ec.FOOD_PER_CITIZEN + (len(p.military) * (p.military_cost or 0) * 0)


def _enough_farmers(g, p):
    """Farmers until the food surplus is no longer negative, or all are farmers."""
    civ = g.civs[p.owner]
    y = ec.farmer_yield(p, civ)
    need = _consumption(p, civ)
    while p.jobs().get(ec.FARMER, 0) * y < need:
        moved = False
        for job in CONVERT_ORDER:
            if job != ec.FARMER and any(c[0] == job for c in p.citizens):
                _move_one(p, job, ec.FARMER)
                moved = True
                break
        if not moved:
            break
    p.citizens.sort()


def _run_rule(g, p, rule, gs, depth):
    if isinstance(rule, ge.Group):
        if conds_hold(g, p, rule.conds, rule.connector, gs):
            for r in rule.rules:
                _run_rule(g, p, r, gs, depth)
        return
    if isinstance(rule, ge.NamePlanet):
        return
    if isinstance(rule, ge.EnoughFarmers):
        _enough_farmers(g, p)
        return
    if isinstance(rule, ge.Convert):
        _convert(g, p, rule, gs)
        return
    if not conds_hold(g, p, rule.conds, rule.connector, gs):
        return
    civ = p.owner
    if isinstance(rule, ge.Recruit):
        cap = od.RECRUIT_BASE + od.RECRUIT_CAMP * p.facilities.get(ec.MILITARY_CAMP, 0)
        p.recruit = min(rule.percent, cap)
    elif isinstance(rule, ge.Hurry):
        od.hurry(g, civ, p.oid)
    elif isinstance(rule, ge.RunGovernor):
        if depth >= MAX_DEPTH:
            raise NotModelled('governors call each other too deep')
        sub = gs.by_id.get(rule.governor_id)
        if sub is None:
            raise NotModelled(f'governor {rule.governor_id} is not loaded')
        for r in sub.rules:
            _run_rule(g, p, r, gs, depth + 1)
    elif isinstance(rule, ge.SwitchQueue):
        if rule.queue_id in gs.wealth_queues:
            od.wealth(g, civ, p.oid)
        else:
            gs.skip('production queues other than Wealth')
    elif isinstance(rule, ge.BuildFacility):
        if p.production is not None and p.production.kind == 'SHIP':
            return
        od.build_facility(g, civ, p.oid, rule.facility)
    elif isinstance(rule, ge.BuildShip):
        od.build_ship(g, civ, p.oid, rule.design_id)
    elif isinstance(rule, ge.BuildScan):
        od.build_scan(g, civ, p.oid, rule.scan_id)
    else:
        gs.skip(type(rule).__name__)


def run_planet(g, p, gs):
    gov = gs.by_id.get(p.governor)
    if gov is None:
        return False
    civ = g.civs[p.owner]
    start = (p.production.kind, p.production.item) if p.production else ('WLTH', None)
    for r in gov.rules:
        _run_rule(g, p, r, gs, 0)
    return True


def run_all(g, gs, civ):
    n = 0
    for p in sorted(g.civ_planets(civ), key=lambda q: q.oid):
        n += bool(run_planet(g, p, gs))
    return n



