"""
The combat step of a tick: battles at hostile planets, then repairs.

The rules are the manual's combat pages (ship vs ship, planetary defense),
checked against the one battle in the oracle corpus: at turn 110 a fighter
and a bomber arrived at a planet with a light turret and two fighters. The
engine killed the fighter in its 8th of 100 sub-rounds, the fighter's 0.4 a
round took 3.2 off one defender, and the bomber, unarmed against ships, died
last; this module reproduces those numbers.

Battle probes on the live client (turn 123 of the q7 galaxy, orders built by
the engine's own ShipCommand) showed who takes part. A planet's defence and
its owner's ships always fire at hostile ships in orbit, and ships with bombs
always bomb it. An attacking ship's guns join when it holds an Attack or Conquer
order, arrived this tick, or faces an armed defending ship; idle ships sat
under turret fire and spared an unarmed colony ship once nothing armed was
left, and a trooper's Conquer order did not make its escorts fire. Arriving
alone shoots armed ships only. In open space
there is no battle without an Attack order, as the manual says. A ship with
less crew than `crew_needed`, the engine's design rule, neither moves nor
fights, and a trooper lands everyone beyond that. Unarmed ships taking no
part are shot last: the turret passed over troopers holding a Conquer order
for an idle armed frigate. Experience counts only the ships taking part,
bombs included.

Troops land only from a ship that arrives under a Conquer order with the
defence at nothing and no hostile ship left in orbit; troopers already in
orbit never landed. A finished Attack or Conquer order at a planet is
cleared after the battle. Fire goes to one target at a time, weakest first,
where the engine spreads it at random.

Every side of a battle is sent a report, as the client's News tab is
(client/dev_tools/ai_player/intel.py): each side's firepower and ship
hitpoints as the battle began and the ships it lost, and at a planet the
defence's hitpoints, the share of them knocked off and what is left. A side
that landed troops is told how many and whether the planet fell; what the
client says of a ground battle has not been read, so the defenders' count is
left out.
"""
import math

from . import economy
from . import traits
from . import movement
from . import renown
from . import state as st
from . import tables as tb

SUB_ROUNDS = 100
GROUND_ROUNDS = 5
BUNKER, FORTRESS = 15, 17
OFF_CLASS = 0.5                 # light fire on heavy ships, and the reverse
RANK_BONUS = 0.10               # firepower per rank of the ship's crew
WAR = 1                         # state.STANCES
SHIPYARD = 2
LIGHT_TURRET, HEAVY_TURRET, SHIELD_GENERATOR = 9, 10, 11
TURRETS = {LIGHT_TURRET: (1000, 400, 100), HEAVY_TURRET: (2000, 200, 1000)}
SHIELD_UNITS = 3000
PD_TECHS = (27, 28, 29, 30, 31, 32, 33, 34)          # Planetary Defense Lvl 1 to 8
PD_BONUS = (0, 30, 60, 120, 240, 450, 750, 1200)     # percent, per level
PD_SHIELD = (40, 52, 64, 88, 136, 220, 340, 520)     # shield generator percent
REPAIR = {False: 0.15, True: 0.08}                   # per turn, light and heavy
COLLATERAL = 250                # defence damage a citizen killed; 1000 killed 4 in the probes
crew_needed = movement.crew_needed


class Unit:
    """A ship in a battle: its live hitpoints and what it fires each round."""

    def __init__(self, g, ship):
        d = g.designs[ship.design]
        civ = g.civs.get(ship.owner)
        self.ship, self.heavy = ship, d.heavy
        self.max = hitpoints(civ, d)
        self.hp = self.max * ship.condition
        light, heavy, bomb = d.firepower
        crewed = d.chassis is not None and len(ship.crew) >= crew_needed(d, civ)
        boost = (1 + RANK_BONUS * ship_rank(ship)) * fire_bonus(civ, d)
        self.fire = (light * boost, heavy * boost, bomb * boost) if crewed else (0, 0, 0)
        self.armed = crewed and (light or heavy)


def hitpoints(civ, d):
    """The design's hitpoints as the client caches them (0x00547FC0): units
    raised by the shield strength as a percent, then by trait 17's percent,
    each step rounded. The shield strength is the fitted shields' sum raised
    by trait 10 as a percent (0x00547A50), so an unshielded ship gains
    nothing. Traits 10 and 17 are the civ's research grants (0x00516180);
    where a civ's own base traits enter is not read. Trait 11 is not applied
    in the client's units getter (0x005473F0); the simulator keeps it here."""
    granted = traits.granted(civ.completed) if civ is not None else {}
    units = traits.pct(civ, 11, d.units)
    shield = d.shield + economy.R(d.shield * granted.get(10, 0) / 100)
    hp = units + economy.R(units * shield / 100)
    return hp + economy.R(hp * granted.get(17, 0) / 100)


def fire_bonus(civ, d):
    """Trait 7 for every ship and trait 19 on top for a heavy one, as percents."""
    pct = traits.value(civ, 7) + (traits.value(civ, 19) if d.heavy else 0)
    return 1 + pct / 100


def ship_rank(ship):
    """The crew's mean experience, as a rank. Four heavy ships of 4 to 7 crew at
    8 each fired at rank 3, where the total over the 3 they need gives 4 at 6
    and 7 (`capture_live_mix*`)."""
    if not ship.crew_xp:
        return 0
    return economy.rank(sum(ship.crew_xp) / len(ship.crew_xp))


class Planet:
    """A planet's defence: turret fire and one pool of hitpoints."""

    def __init__(self, g, p):
        level = sum(1 for t in PD_TECHS if t in (g.civs[p.owner].completed or ()))
        bonus = 1 + PD_BONUS[max(level, 1) - 1] / 100
        units = light = heavy = 0
        for kind, (u, fl, fh) in TURRETS.items():
            n = p.facilities.get(kind, 0)
            units += n * u
            light += n * fl * bonus
            heavy += n * fh * bonus
        shields = p.facilities.get(SHIELD_GENERATOR, 0)
        units += shields * SHIELD_UNITS
        shield = PD_SHIELD[max(level, 1) - 1] if shields else 0
        civ = g.civs.get(p.owner)
        self.planet, self.fire = p, (traits.pct(civ, 8, light), traits.pct(civ, 8, heavy))
        self.max = units * (1 + shield / 100)
        self.hp = max(0.0, self.max - p.defence_damage)

    @classmethod
    def none(cls):
        """The open-space battle's stand-in: no defence."""
        x = cls.__new__(cls)
        x.planet, x.fire, x.max, x.hp = None, (0, 0), 0, 0
        return x


def at_war(g, a, b):
    civ = g.civs.get(a)
    return civ is not None and civ.stances.get(b) == WAR


def battles(g):
    # A ship damaged this tick is mended from the next one.
    repairs(g)
    for p in list(g.planets.values()):
        if not p.owner:
            continue
        here = [s for s in g.ships.values() if s.orbit == p.oid]
        near = [s for s in g.ships.values() if not s.orbit and inside(g, s, p)]
        foes = [s for s in here + near if s.owner != p.owner and at_war(g, s.owner, p.owner)]
        if not foes:
            # The manual: a defence the attackers leave is repaired at once.
            p.defence_damage = 0.0
            continue
        friends = [s for s in here if s.owner == p.owner]
        fight(g, p, friends, foes, passive={s.oid for s in near})
        bio_bomb(g, p, [s for s in foes if s.oid in g.ships])
    space_battles(g)
    for s in g.ships.values():
        if holds_order(s) and s.orbit and s.order.progress >= sum(x[-1] for x in s.order.legs):
            s.order = None


def inside(g, s, p):
    """Not in orbit but within the planet's radius: such a ship is shot by
    the planet's defence alone and does not fire, as an idle Destroyer 0.8
    from a planet of radius 1.6 was, while one at 2.4 was left alone and the
    armed corvettes in orbit fired at neither."""
    return not s.orbit and math.dist(s.pos, p.pos) < g.radius.get(p.oid, 0)


def holds_order(s):
    return s.order is not None and s.order.kind in (movement.ATTACK, movement.CONQUER)


def ordered(ships):
    return any(s.order is not None and s.order.kind in (movement.ATTACK, movement.CONQUER)
               for s in ships)


def attacking(g, ships):
    """An Attack or Conquer order, or a ship that moved in this tick."""
    return ordered(ships) or any(s.arrived == g.turn for s in ships)


def space_battles(g):
    """Ships away from an owned planet fight only when one side holds an
    Attack order and the other is at war with it, at the same spot."""
    spots = {}
    for s in g.ships.values():
        p = g.planets.get(s.orbit)
        if p is not None and p.owner:
            continue
        if not s.orbit and any(q.owner and inside(g, s, q) for q in g.planets.values()):
            continue
        key = s.orbit or tuple(round(c, 1) for c in s.pos)
        spots.setdefault(key, []).append(s)
    for here in spots.values():
        for civ in sorted({s.owner for s in here}):
            mine = [s for s in here if s.owner == civ and s.oid in g.ships]
            if not attacking(g, mine):
                continue
            foes = [s for s in here if s.oid in g.ships and s.owner != civ and at_war(g, civ, s.owner)]
            if foes:
                fight(g, None, foes, mine)


def fight(g, p, friends, foes, passive=()):
    """`friends` defend (the planet's owner's ships, or the attacked side in
    open space) and always fire; `foes` attack, but those in `passive` only
    take fire."""
    home = [Unit(g, s) for s in friends if s.design in g.designs]
    away = [Unit(g, s) for s in foes if s.design in g.designs]
    taking = [u for u in away if u.ship.oid not in passive]
    planet = Planet(g, p) if p is not None else Planet.none()
    opposed = p is not None and any(u.armed for u in home)
    shooters = [u for u in taking if u.armed and (opposed or holds_order(u.ship)
                                                   or u.ship.arrived == g.turn)]
    every = opposed or any(holds_order(u.ship) for u in shooters)
    # Taking part: guns under an order, on arrival or against armed ships,
    # and bombs over a planet with a defence left to bomb.
    active = shooters + [u for u in taking if u not in shooters and planet.max and u.fire[2] > 0]
    marks = home if every else [u for u in home if u.armed]
    report = _report(g, p, home, away, planet)
    for _round in range(SUB_ROUNDS):
        if not alive(away):
            break
        pfire = planet.fire if planet.hp > 0 else (0, 0)
        first = active + [u for u in away if u.armed]
        if len(taking) < len(away):
            # Only the planet's defence shoots at ships inside its radius.
            hits_home = (volley(home, (0, 0), taking, first=first) if alive(taking) else [])                 + volley([], pfire, away, first=first)
        else:
            hits_home = volley(home, pfire, away, first=first)
        hits_away = volley(shooters, (0, 0), marks) if alive(marks) else []
        for u, dmg in hits_home + hits_away:
            u.hp -= dmg
        if planet.max:
            bombs = sum(u.fire[2] for u in taking if u.hp > 0) / SUB_ROUNDS
            planet.hp = max(0.0, planet.hp - bombs)
    if p is not None and planet.max:
        dealt = planet.max - p.defence_damage - planet.hp
        p.defence_damage = planet.max - planet.hp if planet.hp > 1e-9 else 0.0
        # Bombing kills citizens as it hits the defence: 4 for 1000 in both
        # probes, none once the defence was gone.
        for _ in range(min(int(dealt // COLLATERAL), len(p.citizens))):
            p.citizens.pop()
    attacker = foes[0].owner
    defender = p.owner if p is not None else friends[0].owner
    killed_home = sum(g.designs[u.ship.design].units for u in home if u.hp <= 1e-9)
    killed_away = sum(g.designs[u.ship.design].units for u in away if u.hp <= 1e-9)
    if planet.max and planet.hp <= 1e-9:
        killed_home += defence_units(p)
    for u in home + away:
        if u.hp <= 1e-9:
            report['sides'][u.ship.owner]['destroyed'] += 1
    if planet.max:
        report['defence_damage'] = round(100 * (1 - planet.hp / planet.max))
    report['defence_left'] = planet.hp
    for civ in report['sides']:
        if civ in g.civs:
            g.civs[civ].news.append((g.turn, ('battle', report)))
    renown.battle(g, attacker, defender, killed_away, killed_home,
                  power(g, defender), power(g, attacker), at_planet=p is not None)
    renown.experience(home, active, sum(Planet(g, p).fire) if p is not None else 0.0,
                      home_scored=killed_away > 0, away_scored=killed_home > 0)
    for u in home + away:
        if u.hp <= 1e-9:
            movement.remove_ship(g, u.ship)
        else:
            u.ship.condition = u.hp / u.max
    if p is None:
        return
    if planet.max and planet.hp <= 1e-9:
        for kind in (LIGHT_TURRET, HEAVY_TURRET, SHIELD_GENERATOR):
            p.facilities.pop(kind, None)
    defended = planet.hp > 1e-9 or alive(home)
    bombing = any(u.ship.order and u.ship.order.kind == movement.BIO_BOMB and u.ship.order.runs
                  for u in alive(away))
    landing = [u.ship for u in alive(away) if u.ship.arrived == g.turn
               and u.ship.order is not None and u.ship.order.kind == movement.CONQUER]
    if not defended and landing and not bombing:
        invade(g, p, landing)


def _report(g, p, home, away, planet):
    """A battle report as the fight begins; losses are added after it."""
    sides = {}
    for u in home + away:
        side = sides.setdefault(u.ship.owner, {'firepower': [0.0, 0.0, 0.0], 'ship_hp': [0.0, 0.0],
                                               'ships': 0, 'destroyed': 0})
        for i in range(3):
            side['firepower'][i] += u.fire[i]
        side['ship_hp'][1 if u.heavy else 0] += u.hp
        side['ships'] += 1
    if p is not None:
        side = sides.setdefault(p.owner, {'firepower': [0.0, 0.0, 0.0], 'ship_hp': [0.0, 0.0],
                                          'ships': 0, 'destroyed': 0})
        side['firepower'][0] += planet.fire[0] if planet.hp > 0 else 0
        side['firepower'][1] += planet.fire[1] if planet.hp > 0 else 0
    return {'planet': p.oid if p is not None else None, 'sides': sides,
            'planet_hp': planet.hp, 'defence_damage': 0}


BIO_BOMBS = 4                   # module id
BIO_KILLS = 20                  # soldiers or citizens a bomb set kills a turn
BIO_BLIGHT = 5                  # space a set makes uninhabitable
BIO_REPUTATION = 0.1            # lost per set dropped
BIO_SHELTER = (2, 3)            # 1 in 2 in a bunker, 1 in 3 in a fortress is killed
BIO_PENALTY_CAP = 100           # the standing penalty's ceiling, a pair's KNPL +26
BIO_PENALTY_DECAY = 1           # a tick; 2 under a galaxy option the simulator does not read


def bio_bomb(g, p, ships):
    """The manual's bio-bombing, after conventional bombing: each set kills 20,
    soldiers first, those sheltered in bunkers and fortresses less often; it
    blights 5 space, costs the bomber 0.1 reputation, and adds the sets to
    the bomber's standing penalty toward the planet's owner (KNPL +26, capped
    at 100), which takes loyalty off every planet the bomber holds that it took
    from that owner, taken later too. Facilities that no longer fit the space
    left are destroyed, one of a random type at a time, as the client's
    resolution (0x004F6DE0) does. No capture has shown a bombing."""
    for s in ships:
        o = s.order
        if o is None or o.kind != movement.BIO_BOMB or not o.runs or s.orbit != p.oid:
            continue
        d = g.designs.get(s.design)
        sets = min(o.bombs or 1, (d.parts.get('modules') or ()).count(BIO_BOMBS)) if d else 0
        if not sets:
            continue
        kills = BIO_KILLS * sets
        bunkered = 4 * p.facilities.get(BUNKER, 0)
        fortified = 8 * p.facilities.get(FORTRESS, 0)
        xp = sorted(p.military_xp or [0.0] * len(p.military), reverse=True)
        sheltered = min(len(xp), fortified + bunkered)
        open_ = len(xp) - sheltered
        dead = min(open_, kills)
        kills -= dead
        if kills:
            dead_f = min(min(fortified, sheltered), kills // BIO_SHELTER[1])
            dead_b = min(sheltered - min(fortified, sheltered), (kills - dead_f) // BIO_SHELTER[0])
            kills -= dead_f * BIO_SHELTER[1] + dead_b * BIO_SHELTER[0]
            dead += dead_f + dead_b
        keep = len(xp) - dead
        p.military, p.military_xp = p.military[:keep], xp[:keep]
        if kills > 0:
            p.citizens = p.citizens[min(len(p.citizens), kills):]
        p.blight += BIO_BLIGHT * sets
        # Facilities that no longer fit the usable space are destroyed.
        economy.lose_facilities(g, p)
        g.civs[s.owner].reputation -= BIO_REPUTATION * sets
        pair = (s.owner, p.owner)
        g.biobombed[pair] = min(BIO_PENALTY_CAP, g.biobombed.get(pair, 0) + sets)
        o.runs -= 1
        if not o.runs:
            s.order = None


def defence_units(p):
    return (sum(p.facilities.get(k, 0) * u for k, (u, _l, _h) in TURRETS.items())
            + p.facilities.get(SHIELD_GENERATOR, 0) * SHIELD_UNITS)


def power(g, civ):
    """The manual's physical power: a civ's ship units and defence units."""
    return (sum(g.designs[s.design].units for s in g.ships.values()
                if s.owner == civ and s.design in g.designs)
            + sum(defence_units(p) for p in g.planets.values() if p.owner == civ))


def troops_aboard(g, ship):
    """Soldiers a ship can land: only a ship with a Troop Bay lands any, and it
    lands everyone beyond the crew it keeps, the most experienced staying
    aboard. Pilots of other ships never land."""
    d = g.designs[ship.design]
    if economy.TROOP_BAY not in (d.parts.get('modules') or ()):
        return []
    xp = sorted(ship.crew_xp or [0.0] * len(ship.crew), reverse=True)
    return xp[crew_needed(d, g.civs.get(ship.owner)):]


def ground_side(xps, bunkers, fortresses, civ=None):
    """[(health, fire)] per soldier: 1 and 2, +10% and +20% a rank, the
    best-ranked get +100% from each bunker's 4 places and +200% from each
    fortress's 8, and trait 9 raises both as a percent."""
    out = []
    strength = traits.pct(civ, traits.GROUND_STRENGTH, 1.0)
    for i, x in enumerate(sorted(xps, reverse=True)):
        r = economy.rank(x)
        boost = 1.0
        if i < 8 * fortresses:
            boost = 3.0
        elif i < 8 * fortresses + 4 * bunkers:
            boost = 2.0
        out.append([(1 + 0.1 * r) * boost * strength, (2 + 0.4 * r) * boost * strength])
    return out


def volume(side):
    """A fifth of a side's fire, from those still standing."""
    return sum(f for h, f in side if h > 0) / GROUND_ROUNDS


def strike(fire, targets):
    """Fire on the weakest target first."""
    for t in sorted((t for t in targets if t[0] > 0), key=lambda t: t[0]):
        if fire <= 0:
            break
        dealt = min(t[0], fire)
        t[0] -= dealt
        fire -= dealt


def invade(g, p, ships):
    """Ground combat once the planet's defence and ships are gone, the
    manual's rules over five sub-rounds, both sides firing at once: 6 landed
    on 3 in the one capture and 5 were left, where the defenders shooting
    first leaves 4. Survivors gain the other side's count over their own in
    experience (0.5 there), and winning troops stay as the planet's soldiers."""
    landing = [(s, x) for s in ships for x in troops_aboard(g, s)]
    if not landing:
        return
    told = g.civs.get(ships[0].owner)
    attack = ground_side([x for _s, x in landing], 0, 0, g.civs.get(ships[0].owner))
    defend = ground_side(p.military_xp or [0.0] * len(p.military),
                         p.facilities.get(BUNKER, 0), p.facilities.get(FORTRESS, 0),
                         g.civs.get(p.owner))
    for _round in range(GROUND_ROUNDS):
        a_fire, d_fire = volume(attack), volume(defend)
        strike(d_fire, attack)
        strike(a_fire, defend)
    a_gain, d_gain = len(defend) / len(attack), len(attack) / max(1, len(defend))
    for s in {id(s): s for s, _x in landing}.values():
        need = crew_needed(g.designs[s.design], g.civs.get(s.owner))
        keep = sorted(s.crew_xp or [0.0] * len(s.crew), reverse=True)[:need]
        s.crew, s.crew_xp = s.crew[:len(keep)], keep
    survivors = [x + a_gain for (_s, x), (h, _f) in zip(landing, attack) if h > 0]
    held = [x + d_gain for x, (h, _f) in zip(sorted(p.military_xp or [0.0] * len(p.military),
                                                    reverse=True), defend) if h > 0]
    if told is not None:
        told.news.append((g.turn, ('landing', {'planet': p.oid, 'landed': len(landing),
                                               'taken': not held and bool(survivors)})))
    if held or not survivors:
        p.military, p.military_xp = [(economy.MILITARY, p.owner)] * len(held), held
        return
    owner = ships[0].owner
    # The Military Camp and Academy go with the planet.
    for kind in (economy.MILITARY_CAMP, economy.MILITARY_ACADEMY):
        p.facilities.pop(kind, None)
    economy.conquered(g, p, owner)
    p.owner = owner
    p.military = [(economy.MILITARY, owner)] * len(survivors)
    p.military_xp = survivors
    p.production = st.Production('WLTH')
    p.recruit = 0
    economy.refresh_loyalty(g, p)
    # The new owner's space bonus may leave facilities that no longer fit.
    economy.lose_facilities(g, p)


def alive(units):
    return [u for u in units if u.hp > 1e-9]


def volley(shooters, extra, targets, first=None):
    """One sub-round of a side's fire: [(target, damage)]. Ships taking part
    (`first`, or every armed one) are shot before the rest."""
    light = sum(u.fire[0] for u in shooters if u.hp > 1e-9 and u.armed) + extra[0]
    heavy = sum(u.fire[1] for u in shooters if u.hp > 1e-9 and u.armed) + extra[1]
    light, heavy = light / SUB_ROUNDS, heavy / SUB_ROUNDS
    if first is None:
        first = [u for u in targets if u.armed]
    ids = {id(u) for u in first}
    pool = [u for u in alive(targets) if id(u) in ids] or alive(targets)
    left = {id(u): u.hp for u in pool}
    hits = []
    for fire, prefer_heavy in ((light, False), (heavy, True)):
        for full in (True, False):
            # Weakest first; among equals the later ship, as the one capture went.
            group = sorted((u for u in reversed(pool) if (u.heavy == prefer_heavy) == full
                            and left[id(u)] > 1e-9), key=lambda u: left[id(u)])
            scale = 1.0 if full else OFF_CLASS
            for u in group:
                if fire <= 1e-12:
                    break
                dealt = min(left[id(u)], fire * scale)
                left[id(u)] -= dealt
                fire -= dealt / scale
                hits.append((u, dealt))
    return hits


def repairs(g):
    """Damaged ships in orbit of their own civ's shipyard mend a share a turn."""
    for s in g.ships.values():
        if s.condition >= 1.0 or not s.orbit:
            continue
        p = g.planets.get(s.orbit)
        d = g.designs.get(s.design)
        if p is None or d is None or p.owner != s.owner or not p.facilities.get(SHIPYARD):
            continue
        s.condition = min(1.0, s.condition + traits.pct(g.civs.get(s.owner), 22, REPAIR[d.heavy]))
