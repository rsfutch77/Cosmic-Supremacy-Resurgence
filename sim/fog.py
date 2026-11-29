"""
What each civ knows: the systems it has looked at, as they were when it last
looked, and the ships its scanners reach.

Measured on the Single Player chain (EXSY, November 2026): a civ's row for a
system is refreshed every turn it owns a planet there, and every turn any
planet of the system is within the scanner range of one of its ships; the
scout's 30-unit scanner refreshed system 135 with a planet 19.3 away and not
with the nearest 32.6 away. The row keeps the turn and each planet's owner
and population.

From the manual, not checked against a capture: a cloaking device cuts the
range at which a ship is seen to 40%, less the owner's cloaking trait; a
system scan shows a system for 8 turns, and ships within twice the civ's best
scanner range of its sun. Ships in a system where the civ owns a planet are
taken to be seen; the client's planet scanning is not measured.

`client_eyes` and `client_seen` are the client's own rule for which rival
ships it draws, read from its code; `visible_ships` is the simulator's older
approximation and differs from it.
"""
import math

from . import economy
from . import tables as tb
from . import traits

CLOAKED_SEEN_AT = 0.4           # share of scanner range a cloaked ship is seen at
CLOAKING_DEVICE = 3             # module id
SYSTEM_SCAN_TURNS = 8
SYSTEM_SCAN_REACH = 2.0         # times the best scanner range, around the sun


def scanner_range(g, ship):
    d = g.designs.get(ship.design)
    if d is None:
        return 0.0
    base = max((tb.SCANNERS[i].stat for i in d.parts.get('scanners') or ()), default=0)
    return traits.pct(g.civs.get(ship.owner), 13, base)


def best_range(g, civ):
    best = 0
    for d in g.designs.values():
        if d.owner == civ:
            best = max([best] + [tb.SCANNERS[i].stat for i in d.parts.get('scanners') or ()])
    return traits.pct(g.civs.get(civ), 13, best)


def eyes_of(g, civ_id):
    """[(position, scanner range)] of the civ's ships, one per position with
    the longest range there: ships stacked in one orbit see no further than
    the best of them."""
    best = {}
    for s in g.ships.values():
        if s.owner == civ_id:
            r = scanner_range(g, s)
            if r > best.get(s.pos, -1.0):
                best[s.pos] = r
    return list(best.items())


def cloaked(g, ship):
    d = g.designs.get(ship.design)
    return d is not None and CLOAKING_DEVICE in (d.parts.get('modules') or ())


def seen_at(g, ship, reach):
    """The range at which `reach` of scanning finds this ship."""
    if not cloaked(g, ship):
        return reach
    bonus = traits.value(g.civs.get(ship.owner), 12)
    return reach * max(0.0, CLOAKED_SEEN_AT - bonus / 100)


def look(g, civ_id, system):
    civ = g.civs[civ_id]
    civ.explored.add(system)
    civ.seen[system] = (g.turn, {oid: (g.planets[oid].owner, len(g.planets[oid].citizens))
                                 for oid in g.system_planets.get(system, [])})


def update(g):
    """Refresh every civ's rows for the systems it can see this turn, and run
    down its system scans. Runs after combat, as the turn's last word."""
    by_system = {}
    for oid, p in g.planets.items():
        by_system.setdefault(p.system, []).append(p)
    for civ_id, civ in g.civs.items():
        if civ.uid == 0 and civ_id != g.player:
            # Owner:4 = 0 is a civ the client does not simulate: its rows
            # freeze unless it is the civ the client plays as, which the
            # client still draws for. Its research freezes either way.
            continue
        systems = {p.system for p in g.planets.values() if p.owner == civ_id}
        eyes = eyes_of(g, civ_id)
        for sid, planets in by_system.items():
            if sid in systems:
                continue
            if any(math.dist(pos, p.pos) <= r for pos, r in eyes for p in planets):
                systems.add(sid)
        for sid, left in list(civ.watching.items()):
            systems.add(sid)
            if left <= 1:
                del civ.watching[sid]
            else:
                civ.watching[sid] = left - 1
        for sid in systems:
            look(g, civ_id, sid)


# The client's sight. `0x542850` lists the eyes of the civ it plays as, and
# `0x4DC6D0` marks each ship or fleet it reaches (`+0x18`).
SCANNER_GRANT = 6               # research grant kind of a scanner part
SCANNER_TRAIT = 13              # percent on a ship's scanner range
CLOAK_TRAIT = 12                # percent added to the cloak's strength
CLOAK = 60                      # percent of a range a cloak hides (0x516350)
OLD_CLOAK = 75                  # below content version 150
OLD_CLOAK_BEFORE = 150
ALL_CLOAKED, PART_CLOAKED = 1, 2


def best_scanner(civ):
    """The range of the best scanner the civ has researched, with no trait:
    each of its planets sees this far. Tech 0, which every civ starts with,
    grants the Neutron Scanner."""
    got = [tb.SCANNERS[oid].stat for t in (civ.completed or ())
           for kind, oid, _v in traits.GRANTS.get(t, ()) if kind == SCANNER_GRANT]
    return max(got, default=tb.SCANNERS[0].stat)


def ship_scanner(g, ship):
    """A ship's scanner range: its design's scanner, raised by the owner's
    trait 13 and rounded half away from zero (0x5479C0)."""
    d = g.designs.get(ship.design)
    ids = d.parts.get('scanners') if d is not None else None
    if not ids:
        return 0
    stat = tb.SCANNERS[ids[0]].stat
    t = traits.value(g.civs.get(ship.owner), SCANNER_TRAIT)
    return stat + economy.R(economy.f32(t * stat / 100)) if t else stat


def groups(g):
    """(oid, owner, position, [ships]) for each fleet and each ship in no
    fleet: the objects the client draws in space."""
    for f in g.fleets.values():
        yield f.oid, f.owner, f.pos, [g.ships[i] for i in f.ships if i in g.ships]
    for s in g.ships.values():
        if not s.fleet or s.fleet not in g.fleets:
            yield s.oid, s.owner, s.pos, [s]


def cloaking(g, ships):
    """0 when no ship carries a cloaking device, ALL_CLOAKED when all do and
    PART_CLOAKED when some do (0x4D9A70)."""
    n = sum(1 for s in ships if cloaked(g, s))
    return 0 if not n else ALL_CLOAKED if n == len(ships) else PART_CLOAKED


def cloak_share(g, owner):
    """The share of an eye's range at which the owner's cloaked ships are
    reached."""
    if g.content_version < OLD_CLOAK_BEFORE:
        hidden = OLD_CLOAK
    else:
        hidden = CLOAK + traits.value(g.civs.get(owner), CLOAK_TRAIT)
    return economy.f32((100 - hidden) / 100)


def client_eyes(g, civ_id, scanned=()):
    """[(position, range, sees cloaks)]: each of the civ's planets at its best
    scanner's range, each of its ships and fleets at the best scanner aboard,
    and each sun in `scanned` (its live system scans) at twice the best range,
    seeing cloaks. A team galaxy's teammates add their eyes too; that is not
    modelled."""
    civ = g.civs[civ_id]
    best = best_scanner(civ)
    eyes = [(p.pos, best, False) for p in g.planets.values() if p.owner == civ_id]
    for _oid, owner, pos, ships in groups(g):
        if owner == civ_id and ships:
            eyes.append((pos, max(ship_scanner(g, s) for s in ships), False))
    eyes += [(g.suns[sun], 2 * best, True) for sun in scanned if sun in g.suns]
    return eyes


def client_seen(g, civ_id, scanned=()):
    """The ids of the fleets and fleetless ships of other civs the client
    draws for this civ. An eye reaches what lies strictly inside its range; a
    group whose every ship is cloaked only within the range times its owner's
    cloak share, unless the eye sees cloaks."""
    eyes = client_eyes(g, civ_id, scanned)
    out = set()
    for oid, owner, pos, ships in groups(g):
        if owner == civ_id or not ships:
            continue
        share = cloak_share(g, owner) if cloaking(g, ships) == ALL_CLOAKED else 1.0
        for at, reach, cloaks in eyes:
            gap = economy.f32(math.dist(at, pos))
            if gap < reach and (cloaks or share == 1.0 or gap < reach * share):
                out.add(oid)
                break
    return out


def visible_ships(g, civ_id):
    """Other civs' ships this civ sees now."""
    eyes = eyes_of(g, civ_id)
    civ = g.civs[civ_id]
    reach = SYSTEM_SCAN_REACH * best_range(g, civ_id)
    watched = [g.suns[sid] for sid in civ.watching if sid in g.suns]
    held = {p.system for p in g.planets.values() if p.owner == civ_id}
    out = []
    for s in g.ships.values():
        if s.owner == civ_id:
            continue
        orbit = g.planets.get(s.orbit)
        if orbit is not None and orbit.system in held or s.orbit in held:
            out.append(s)
            continue
        # A ship's reach to be seen at scales every scanner's range alike.
        share = seen_at(g, s, 1.0)
        if any(math.dist(s.pos, pos) <= r * share for pos, r in eyes):
            out.append(s)
        elif any(math.dist(s.pos, sun) <= reach * share for sun in watched):
            out.append(s)
    return out
