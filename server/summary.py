"""
summary.py: what the companion app shows of one civ's view of a turn

    import summary
    out = summary.summarize(wire, 'Pala')       # the view `/turn` serves Pala

    python summary.py <view.b64> <civ>          # print it as JSON

Runs on the phone under Pyodide and on a PC alike, so it imports only the
standard library and the project's own parsers, never anything installed.

Reads only the view it is given. A field the view does not hold is left out.
The civ is always named: a view keeps the whole turn's player field, so it
does not say whose view it is. The app knows its civ from `/_me`.
Holds the Overview, the News, Planets, Ships and Recon.
Values the client works out on screen (maximum population, turns left, ETA)
come from the simulator's formulas.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _d in (HERE, os.path.join(HERE, 'dev_tools'), ROOT):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import turn_store                                               # noqa: E402
import news                                                     # noqa: E402
import inject_civ                                               # noqa: E402
import merge_orders                                             # noqa: E402
import save_parser as sp                                        # noqa: E402
from sim import economy                                         # noqa: E402
from sim import fog                                             # noqa: E402
from sim import load                                            # noqa: E402
from sim import movement                                        # noqa: E402
from sim import orders                                          # noqa: E402
from sim import scans                                           # noqa: E402
from sim import state                                           # noqa: E402
from sim import tables                                          # noqa: E402

# Bumped when a field changes meaning, so a cached summary is rebuilt.
VERSION = 6

# The client's Command column, by order kind; the target's name follows.
COMMANDS = {1: 'Moving to', 2: 'Scouting', 3: 'Colonizing Planet', 4: 'Attacking',
            5: 'Conquering Planet', 6: 'Bio-bombing Planet'}
UNNAMED = merge_orders.DEFAULT_SUN_NAME.decode()    # a system with no stored name
WEALTH = 'Wealth'               # as the client's Planets list writes it
SECTOR_SIZE = 200               # GSET's sectorsize when it does not read
UNKNOWN_PLAYER = 'Unknown Player'   # the client's word for an owner it cannot name
THREATS = ('war', 'neutral')    # stances whose ships Ships Posing A Threat lists

# The client's text markup, as news and messages carry it.
TOOLTIP = '\x07'    # \x07 shown \x07<tooltip>; <|clickable> marks a link
ICON = '\x0c'       # \x0c<Name> or \x0c<Name|flag>
COLOUR = '\r'       # \r<rrggbb>, \r<rrggbb|n> or \r<default>
TAB = '\t'          # \t<width> or \t<auto> after the tab itself
RULE = '\x0b'


def _tag_end(text: str, at: int) -> int:
    """Index past the `<...>` that opens at `at`, nested tags included."""
    depth = 0
    for i in range(at, len(text)):
        if text[i] == '<':
            depth += 1
        elif text[i] == '>':
            depth -= 1
            if depth == 0:
                return i + 1
    return len(text)


def plain(text: str) -> str:
    """The text the client draws, without its tooltips, icons and colours."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        tagged = i + 1 < n and text[i + 1] == '<'
        if c in (TOOLTIP, ICON, COLOUR):
            i = _tag_end(text, i + 1) if tagged else i + 1
        elif c == TAB:
            out.append(TAB)
            i = _tag_end(text, i + 1) if tagged else i + 1
        elif c == RULE:
            i += 1
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def _text(raw: bytes) -> str:
    return plain(raw.decode('latin-1'))


def _news(blob, civ_oid):
    """Each news item the civ holds, oldest first, or None when the list does
    not read."""
    items = news.items_of(blob, civ_oid)
    if items is None:
        return None
    _next_id, strings = news.read_table(blob)
    out = []
    for item in items:
        title = item['title'] or strings.get(item['title_id'], b'')
        body = item['body'] or strings.get(item['body_id'], b'')
        out.append({'type': item['type'], 'turn': item['turn'],
                    'title': _text(title), 'text': _text(body),
                    'ids': item['ids']})
    return out


def _population(galaxy, own):
    """Citizens by job on the civ's planets, plus soldiers on them and crew on
    its ships, as the Overview's population panel splits them."""
    jobs = {}
    stationed = 0
    for p in galaxy.civ_planets(own.oid):
        for job, count in p.jobs().items():
            name = state.JOBS.get(job, str(job))
            jobs[name] = jobs.get(name, 0) + count
        stationed += len(p.military)
    crew = sum(len(s.crew) for s in galaxy.civ_ships(own.oid))
    return {'jobs': jobs, 'stationed': stationed, 'crew': crew}


def _scores(blob, own):
    """The highscore list as saved, highest first, or None when it does not
    read. Each row is a civ name, its score and its reputation."""
    rows = inject_civ.score_table(blob)
    if rows is None:
        return None
    out = [{'civ': name.decode('latin-1').rstrip('\0'), 'score': score,
            'reputation': round(rep, 2), 'me': uid == own.uid}
           for uid, name, score, rep in rows]
    return sorted(out, key=lambda r: -r['score'])


def _sector_size(blob):
    """The galaxy's sector size, which the client's place labels divide by."""
    gset = next((s for s in sp.flatten(sp.parse_blob(blob)) if s.tag == b'GSET'), None)
    got = sp.parse_gset(blob, gset).get('sectorsize', {}).get('value') if gset else None
    return got if isinstance(got, int) and got > 0 else SECTOR_SIZE


class Places:
    """Names and labels as the client writes them: a planet is `(3/1/2-1)`,
    each coordinate's sector then its place in the system, and a system is
    `(3/1/2)`."""

    def __init__(self, galaxy, sector):
        self.g = galaxy
        self.sector = sector

    def _sectors(self, pos):
        return '/'.join(str(int(c // self.sector)) for c in pos)

    def system(self, sun):
        return self.g.system_names.get(sun) or UNNAMED

    def system_label(self, sun):
        return self._sectors(self.g.suns[sun]) if sun in self.g.suns else ''

    def planet_label(self, oid):
        p = self.g.planets[oid]
        row = self.g.system_planets.get(p.system, [])
        at = row.index(oid) + 1 if oid in row else 0
        return f'{self._sectors(p.pos)}-{at}'

    def named(self, oid):
        """A planet, system, fleet or ship as a command or location names it."""
        g = self.g
        if oid in g.planets:
            name = g.planets[oid].name
            label = f'({self.planet_label(oid)})'
            return f'{name} {label}' if name else label
        if oid in g.suns:
            return f'{self.system(oid)} ({self.system_label(oid)})'
        if oid in g.fleets:
            return g.fleets[oid].name
        if oid in g.ships:
            d = g.designs.get(g.ships[oid].design)
            return d.name if d else None
        return None

    def nearest_system(self, pos):
        return min(self.g.suns, key=lambda s: math.dist(self.g.suns[s], pos), default=None)


def _item(galaxy, prod):
    """The name of what a planet is building."""
    if prod.kind == 'FCLT' and prod.item is not None and prod.item < len(tables.FACILITIES):
        return tables.FACILITIES[prod.item].name
    if prod.kind == 'SHIP' and prod.item in galaxy.designs:
        return galaxy.designs[prod.item].name
    if prod.kind == 'SCAN' and prod.item in scans.SCANS:
        return f'{scans.SCANS[prod.item][0].title()} Scan'
    return None


def _building(galaxy, p, own, corruption, share):
    """What the planet produces and how far along it is, or None."""
    prod = p.production
    if prod is None:
        return None
    if prod.kind == 'WLTH':
        return {'kind': prod.kind, 'item': WEALTH}
    out = {'kind': prod.kind, 'progress': prod.progress}
    name = _item(galaxy, prod)
    if name is not None:
        out['item'] = name
    cost = orders.cost_of(galaxy, p)
    if cost is None:
        return out
    out['cost'] = cost
    made = economy.production(p, own, corruption, share) if p.rates else 0
    out['per_turn'] = made
    if prod.hurried or prod.progress >= cost:
        out['turns'] = 1
    elif made > 0:
        out['turns'] = math.ceil((cost - prod.progress) / made)
    return out


def _planets(galaxy, own, places):
    """The civ's planets, in the order the view holds them."""
    owned = galaxy.civ_planets(own.oid)
    working = sum(1 for p in owned if p.food is not None and p.rates)
    bonus = economy.space_bonus(own)
    empire = economy.empire_corruption(working, own.reputation)
    share = economy.idle_share(galaxy.turn, own.active_turn)
    out = []
    for p in owned:
        row = {'oid': p.oid, 'name': p.name, 'label': places.planet_label(p.oid),
               'system': places.system(p.system),
               'system_label': places.system_label(p.system),
               'citizens': len(p.citizens), 'military': len(p.military)}
        if p.founded is not None:
            row['founded'] = p.founded
        if p.base_space is not None:
            row['max'] = economy.max_pop(p, bonus)
            corruption = economy.corruption_of(p, own, bonus, empire)
        else:
            corruption = 0
        building = _building(galaxy, p, own, corruption, share)
        if building is not None:
            row['production'] = building
        out.append(row)
    return out


def _seats(d):
    """A ship's crew seats, the chassis's most crew, as the client's Ships page shows."""
    if d is None or d.chassis is None:
        return 0
    return tables.CHASSIS[d.chassis].crew[1]


def _vessel(galaxy, own, places, oid, name, members, orbit, order, pos, fleet):
    """One row of the Ships page: a fleet or a lone ship."""
    row = {'oid': oid, 'name': name or '', 'fleet': fleet, 'ships': len(members)}
    if members:
        row['condition'] = round(100 * sum(s.condition for s in members) / len(members))
        row['speed'] = round(min(movement.speed(galaxy, s) for s in members), 1)
        row['crew'] = sum(len(s.crew) for s in members)
        row['crew_needed'] = sum(movement.crew_needed(galaxy.designs.get(s.design), own)
                                 for s in members)
        row['seats'] = sum(_seats(galaxy.designs.get(s.design)) for s in members)
    if orbit in galaxy.planets:
        row['location'] = f'Orbiting {places.named(orbit)}'
    else:
        sun = places.nearest_system(pos)
        if sun is not None:
            row['location'] = f'Near {places.named(sun)}'
    if order is not None and order.kind in COMMANDS:
        # The point names the target. A new order's id is where the ship sets
        # out from, and a moving ship's order drops it.
        target = None
        if order.target is not None:
            target = places.named(movement.body_at(galaxy, order.target))
        if target is None and order.ref:
            target = places.named(order.ref)
        row['command'] = f'{COMMANDS[order.kind]} {target}' if target else COMMANDS[order.kind]
        left = sum(length for *_e, length in order.legs) - order.progress
        if order.legs and left > 0 and row.get('speed', 0) > 0:
            row['eta'] = math.ceil(left / row['speed'])
    return row


def _ships(galaxy, own, places):
    """The civ's fleets, then its ships in no fleet, as the Ships page lists them."""
    out = []
    for f in galaxy.fleets.values():
        if f.owner != own.oid:
            continue
        members = [galaxy.ships[i] for i in f.ships if i in galaxy.ships]
        out.append(_vessel(galaxy, own, places, f.oid, f.name, members, f.orbit,
                           f.order, f.pos, True))
    for s in galaxy.civ_ships(own.oid):
        if s.fleet and s.fleet in galaxy.fleets:
            continue
        d = galaxy.designs.get(s.design)
        out.append(_vessel(galaxy, own, places, s.oid, d.name if d else '', [s],
                           s.orbit, s.order, s.pos, False))
    return out


def _scouted(galaxy, own, places):
    """Recon's Scouted Planets: each planet in a system the civ has entered
    and does not own, with the owner and population as it last saw them."""
    out = []
    for sun, (turn, planets) in own.seen.items():
        for oid, (owner, population) in planets.items():
            p = galaxy.planets.get(oid)
            if p is None or p.owner == own.oid or owner == own.oid:
                continue
            row = {'oid': oid, 'name': p.name, 'label': places.planet_label(oid),
                   'system': places.system(sun), 'system_label': places.system_label(sun),
                   'population': population, 'seen': turn}
            if owner:
                civ = galaxy.civs.get(owner)
                row['owner'] = civ.name if civ else UNKNOWN_PLAYER
            out.append(row)
    return out


def _in_vicinity(galaxy, own, places):
    """Recon's Ships In Vicinity: each rival fleet or fleetless ship the
    client's sight rule reaches. A rival shows as a ship or a fleet, with no
    size or destination: those take a fleet or route scan. Live system scans
    are not read yet, so ships only a system scan reaches are left out."""
    seen = fog.client_seen(galaxy, own.oid)
    mine = [(p.pos, places.named(p.oid)) for p in galaxy.civ_planets(own.oid)]
    mine += [(pos, galaxy.fleets[oid].name if oid in galaxy.fleets else places.named(oid))
             for oid, owner, pos, ships in fog.groups(galaxy) if owner == own.oid and ships]
    out = []
    for oid, owner, pos, ships in fog.groups(galaxy):
        if oid not in seen:
            continue
        civ = galaxy.civs.get(owner)
        stance = state.STANCES.get(own.stances.get(owner, 0), 'neutral')
        row = {'oid': oid, 'kind': 'Fleet' if oid in galaxy.fleets else 'Ship',
               'owner': civ.name if civ else UNKNOWN_PLAYER, 'stance': stance,
               'threat': stance in THREATS}
        orbit = ships[0].orbit
        if orbit in galaxy.planets or orbit in galaxy.suns:
            row['location'] = f'Orbiting {places.named(orbit)}'
        else:
            row['location'] = f'Near {places.named(movement.body_at(galaxy, pos))}'
        if row['threat'] and mine:
            gap, name = min((math.dist(at, pos), name) for at, name in mine)
            row['near'], row['distance'] = name, round(gap)
        out.append(row)
    return out


def summarize(wire, civ: str) -> dict:
    """`civ`'s summary of a view in the wire form (base64 of size and zlib)."""
    blob = turn_store.decode_capped(wire)
    galaxy = load.load(blob)
    own = next((c for c in galaxy.civs.values() if c.name == civ), None)
    if own is None:
        raise ValueError(f'the view holds no civ {civ!r}')
    places = Places(galaxy, _sector_size(blob))
    out = {
        'version': VERSION,
        'turn': galaxy.turn,
        'civ': own.name,
        'reputation': round(own.reputation, 2),
        'planets': _planets(galaxy, own, places),
        'ships': _ships(galaxy, own, places),
        'recon': {'planets': _scouted(galaxy, own, places),
                  'ships': _in_vicinity(galaxy, own, places)},
        'population': _population(galaxy, own),
    }
    if own.credits is not None:
        out['credits'] = own.credits
    scores = _scores(blob, own)
    if scores is not None:
        out['scores'] = scores
    items = _news(blob, own.oid)
    if items is not None:
        out['news'] = items
    return out


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip().split('\n\n')[1])
        return 2
    with open(argv[1], 'rb') as f:
        wire = f.read()
    print(json.dumps(summarize(wire, argv[2]), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
