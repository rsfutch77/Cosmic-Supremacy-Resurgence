"""
test_ship_charge_merge.py: a ship build started in a submission costs its resources
===================================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_ship_charge_merge.py

The client takes a design's ship resources from the civ's stock when a planet
is set to build it, and gives them back in full when the build is changed. The
stock in a submission is not carried, so the referee charges a newly started
build itself, refuses one the civ cannot pay for, and returns a build left.

The referee cannot see the order a player clicked in, so a civ's credits and
resources are judged across its whole submission: metal bought pays for a
ship, a sale pays for a hurry, and a treaty's lump sum pays for a sale.

The merges run on `client/SinglePlayerGalaxy.dat`: DemoPlayer holds planet 138
with a shipyard, building wealth, the Colony Ship design 192 (a Shuttle, a
Neutron Scanner, three Nuclear Drives and a Colony Module: 164 metal and 18
radioactives), 200 credits and 630 metal, 350 deuterium and 260 radioactives.
The treaty case uses `server/tests/fixtures/diplomacy`: in d5 BadGuy accepts
GoodGuy's trade of 5 metal, served as d5b.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (ROOT, os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import inject_civ as icv                                        # noqa: E402
import merge_orders as mo                                       # noqa: E402
import save_parser as sp                                        # noqa: E402
import ship_parts                                               # noqa: E402
from sim import tables                                          # noqa: E402

GALAXY = os.path.join(ROOT, 'client', 'SinglePlayerGalaxy.dat')
DIPLOMACY = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'diplomacy')
METAL = 0
PLANET, COLONY_SHIP = 138, 192
COLONY_SHIP_COST = [164, 0, 18, 0, 0]
PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def quiet(_msg=''):
    pass


def merged(served, submissions):
    notes = {}
    return mo.merge(served, submissions, log=quiet, notes=notes), notes


def ship_prod(prod, design, pairs=()):
    """`prod` building `design`, its list at +9 holding `pairs` (u16, u16)."""
    body = prod[8:]
    old = mo._prod_list_len(prod)
    listed = b''.join(struct.pack('<HH', a, b) for a, b in pairs)
    nested = b'SHIP' + struct.pack('<I', (1 << 26) | 4) + struct.pack('<I', design)
    body = (body[:mo.PROD_LIST_OFF] + struct.pack('<I', len(pairs)) + listed
            + body[mo.PROD_LIST_OFF + 4 + old:mo.PROD_KIND_OFF + old] + nested)
    head = struct.unpack_from('<I', prod, 4)[0] & ~sp.SIZE_MASK
    return b'PROD' + struct.pack('<I', head | len(body)) + body


def building(blob, planet, design, pairs=()):
    prod = mo.planet_index(blob)[planet][1]
    return mo.replace_prod(blob, planet, ship_prod(prod, design, pairs))


def owned_by(blob, planet, civ):
    """`blob` with a planet handed to another civ, as if it were served so."""
    glxy = next(sp.parse_blob(blob)[0].find('GLXY'))
    out = bytearray(blob)
    for sola in (c for c in glxy.children if c.tag == b'SOLA'):
        for sec in sola.find('PLNT'):
            if struct.unpack_from('<I', blob, sec.payload)[0] == planet:
                struct.pack_into('<I', out, sec.payload + 16, civ)
    return bytes(out)


def less(stock, cost):
    return [h - n for h, n in zip(stock, cost)]


def traded(blob, moves):
    """`blob` with the market's counts moved as a client's trades move them:
    {resource: units}, positive sold."""
    counts = mo.market_of(blob)
    for kind, units in moves.items():
        counts[kind] += units
    return mo.set_market(blob, counts)


def hurried(blob, planet, progress):
    """`blob` with a planet's build paid off at `progress` points."""
    prod = mo.planet_index(blob)[planet][1]
    blob = mo.replace_prod(blob, planet, prod[:8] + b'' + prod[9:])
    return mo.set_progress(blob, planet, progress)


def client_charged(blob, civ, cost):
    """The stock as the client leaves it after setting the build."""
    return mo.set_resources(blob, civ, [h - n for h, n in
                                        zip(mo.resources_of(blob, civ), cost)])


def main():
    served = open(GALAXY, 'rb').read()
    civs = {o['name']: o['oid'] for o in icv.owner_records(served)}
    me, them = civs['DemoPlayer'], civs['BadGuy']
    stock = mo.resources_of(served, me)

    print('the part table is the simulator\'s')
    for key, table in (('chassis', tables.CHASSIS),
                       ('scanners', tables.SCANNERS),
                       ('engines', tables.ENGINES),
                       ('weapons', tables.WEAPONS),
                       ('modules', tables.MODULES),
                       ('list6', tables.SHIELDS)):
        check(f'{key} rows agree', list(ship_parts.PART_RESOURCES[key]),
              [p.resources for p in table])
    check('the Colony Ship costs 164 metal and 18 radioactives',
          mo.design_cost(served, COLONY_SHIP), COLONY_SHIP_COST)
    check('a part past its table has no cost',
          ship_parts.design_resources({'chassis': [99]}), None)

    print('what a PROD builds, with and without a list at +9')
    plain = ship_prod(mo.planet_index(served)[PLANET][1], COLONY_SHIP)
    listed = ship_prod(plain, COLONY_SHIP, pairs=((1, 3), (2, 5)))
    check('a ship read with an empty list', mo.prod_builds(plain), COLONY_SHIP)
    check('and with two pairs in the list', mo.prod_builds(listed), COLONY_SHIP)
    check('wealth builds no design',
          mo.prod_builds(mo.planet_index(served)[PLANET][1]), None)
    check('renumbering a listed PROD moves its design',
          mo.prod_builds(mo.with_prod_design(listed, 4242)), 4242)
    check('and leaves its list alone',
          mo.with_prod_design(listed, 4242)[:-4], listed[:-4])

    print('a submission that starts a ship build')
    sub = client_charged(building(served, PLANET, COLONY_SHIP), me,
                         COLONY_SHIP_COST)
    out, notes = merged(served, [('DemoPlayer', sub)])
    check('the build is carried',
          mo.prod_builds(mo.planet_index(out)[PLANET][1]), COLONY_SHIP)
    check("the design's resources leave the stock",
          mo.resources_of(out, me), [h - n for h, n in zip(stock, COLONY_SHIP_COST)])
    check('with no note', notes, {})
    check("the other civ's stock is untouched", mo.resources_of(out, them),
          mo.resources_of(served, them))

    print('a submission whose stock was not lowered is charged all the same')
    out, notes = merged(served, [('DemoPlayer',
                                  building(served, PLANET, COLONY_SHIP))])
    check('the referee charges from the stock served', mo.resources_of(out, me),
          [h - n for h, n in zip(stock, COLONY_SHIP_COST)])

    print('a submission that raises its own stock gains nothing')
    rich = mo.set_resources(building(served, PLANET, COLONY_SHIP), me,
                            [99999] * 5)
    out, _ = merged(served, [('DemoPlayer', rich)])
    check('the stock comes from the state served', mo.resources_of(out, me),
          [h - n for h, n in zip(stock, COLONY_SHIP_COST)])

    print('a build listed at +9 is charged too')
    out, notes = merged(served, [('DemoPlayer', building(
        served, PLANET, COLONY_SHIP, pairs=((1, 3),)))])
    check('the build is carried',
          mo.prod_builds(mo.planet_index(out)[PLANET][1]), COLONY_SHIP)
    check('and charged', mo.resources_of(out, me),
          [h - n for h, n in zip(stock, COLONY_SHIP_COST)])

    print('a build the civ cannot pay for')
    poor = mo.set_resources(served, me, [100, 350, 260, 0, 0])
    out, notes = merged(poor, [('DemoPlayer',
                                building(poor, PLANET, COLONY_SHIP))])
    check('is refused', mo.planet_index(out)[PLANET][1],
          mo.planet_index(poor)[PLANET][1])
    check('the stock is untouched', mo.resources_of(out, me),
          [100, 350, 260, 0, 0])
    check('and the player is told what is short',
          [n for n in notes.get('DemoPlayer', []) if '164 metal (100 held)' in n]
          != [])

    print('a build the planet was already served')
    already = building(served, PLANET, COLONY_SHIP)
    out, notes = merged(already, [('DemoPlayer', already)])
    check('costs nothing more', mo.resources_of(out, me), stock)
    switched = mo.replace_prod(already, PLANET,
                               mo.planet_index(served)[PLANET][1])
    out, notes = merged(already, [('DemoPlayer', switched)])
    check('switching it to wealth is carried',
          mo.prod_builds(mo.planet_index(out)[PLANET][1]), None)
    check("and returns the design's resources", mo.resources_of(out, me),
          [h + n for h, n in zip(stock, COLONY_SHIP_COST)])

    print('a build changed to another design')
    bad_planet = next(p for p, v in mo.planet_index(served).items()
                      if v[0] == them and v[1] is not None)
    f1 = mo.design_cost(served, 200)
    tight = mo.set_resources(building(served, bad_planet, 196), them,
                             [10, 350, 10, 0, 0])
    out, notes = merged(tight, [('BadGuy', building(tight, bad_planet, 200))])
    check('is carried when what the old one returns pays for it',
          mo.prod_builds(mo.planet_index(out)[bad_planet][1]), 200)
    check('the old design comes back and the new one is paid',
          mo.resources_of(out, them),
          less([h + n for h, n in zip([10, 350, 10, 0, 0],
                                      mo.design_cost(served, 196))], f1))
    broke = mo.set_resources(building(served, bad_planet, 199), them,
                             [0, 0, 0, 0, 0])
    out, notes = merged(broke, [('BadGuy', building(broke, bad_planet, 201))])
    check('and refused when it does not',
          mo.prod_builds(mo.planet_index(out)[bad_planet][1]), 199)
    check('nothing comes back for the build kept', mo.resources_of(out, them),
          [0, 0, 0, 0, 0])

    print('a build left on one planet pays for one started on another')
    two = owned_by(served, bad_planet, me)
    two = mo.set_resources(building(two, bad_planet, COLONY_SHIP), me,
                           [100, 350, 260, 0, 0])
    sub = building(two, PLANET, COLONY_SHIP)
    sub = mo.replace_prod(sub, bad_planet, mo.planet_index(served)[bad_planet][1])
    check('the planet left comes after the one started', bad_planet > PLANET)
    out, notes = merged(two, [('DemoPlayer', sub)])
    check('the new build is carried',
          mo.prod_builds(mo.planet_index(out)[PLANET][1]), COLONY_SHIP)
    check('and the old one left',
          mo.prod_builds(mo.planet_index(out)[bad_planet][1]), None)
    check('the stock ends where it began', mo.resources_of(out, me),
          [100, 350, 260, 0, 0])
    check('with no notes', notes, {})

    print('a ship set and hurried at once, on banked points')
    banked = mo.set_credits(mo.set_progress(served, PLANET, 500), me, 5000)
    sub = building(banked, PLANET, COLONY_SHIP)
    sub = mo.replace_prod(sub, PLANET, b''.join((
        mo.planet_index(sub)[PLANET][1][:8], b'\x01',
        mo.planet_index(sub)[PLANET][1][9:])))
    sub = mo.set_progress(sub, PLANET, 835)
    out, notes = merged(banked, [('DemoPlayer', sub)])
    check('the build is carried hurried',
          (mo.prod_builds(mo.planet_index(out)[PLANET][1]),
           mo.is_hurried(mo.planet_index(out)[PLANET][1])), (COLONY_SHIP, True))
    check('the hurry is paid', mo.credits_of(out, me), 5000 - 4 * 335)
    check('and so are the resources', mo.resources_of(out, me),
          less(stock, COLONY_SHIP_COST))
    check('with no notes', notes, {})
    poor = mo.set_resources(banked, me, [100, 350, 260, 0, 0])
    out, notes = merged(poor, [('DemoPlayer', mo.set_resources(sub, me,
                                                               [100] * 5))])
    check('one the civ cannot pay for is refused, hurry and all',
          mo.planet_index(out)[PLANET][1], mo.planet_index(poor)[PLANET][1])
    check('the credits are untouched', mo.credits_of(out, me), 5000)
    check('the player is told',
          any('the hurry with it' in n for n in notes.get('DemoPlayer', [])))

    print('the order the player clicked in does not matter')
    trait = mo.market_trait(mo.completed_research(served, me))
    short = mo.set_credits(mo.set_resources(served, me, [100, 350, 260, 0, 0]),
                           me, 5000)
    sub = traded(building(short, PLANET, COLONY_SHIP), {METAL: -100})
    out, notes = merged(short, [('DemoPlayer', sub)])
    price = mo.market_total(METAL, 100, 0, trait, buying=True)
    check('metal bought pays for a ship started with too little',
          mo.prod_builds(mo.planet_index(out)[PLANET][1]), COLONY_SHIP)
    check('the metal and the credits both move',
          (mo.resources_of(out, me), mo.credits_of(out, me)),
          ([36, 350, 242, 0, 0], 5000 - price))
    check('with no notes', notes, {})

    paying = mo.set_progress(building(served, PLANET, COLONY_SHIP), PLANET, 700)
    sub = traded(hurried(paying, PLANET, 835), {METAL: 400})
    out, notes = merged(paying, [('DemoPlayer', sub)])
    proceeds = mo.market_total(METAL, 400, 0, trait)
    check('the fixture needs the sale: 200 credits do not pay 540',
          (mo.credits_of(paying, me) < 4 * 135, mo.credits_of(paying, me)
           + proceeds >= 4 * 135), (True, True))
    check('a sale pays for a hurry',
          mo.is_hurried(mo.planet_index(out)[PLANET][1]), True)
    check('the sale and the hurry both move the credits',
          (mo.credits_of(out, me), mo.resources_of(out, me)[METAL]),
          (200 + proceeds - 4 * 135, 230))
    check('with no notes', notes, {})

    d5b = sp.load_any(os.path.join(DIPLOMACY, 'd5b.b64'))
    d5 = sp.load_any(os.path.join(DIPLOMACY, 'd5.b64'))
    good = mo.civ_by_name(d5b, 'GoodGuy')['oid']
    bad = mo.civ_by_name(d5b, 'BadGuy')['oid']
    broke = mo.set_resources(d5b, bad, [0, 350, 260, 0, 0])
    sub = traded(mo.set_resources(d5, bad, [0, 350, 260, 0, 0]), {METAL: 5})
    out, notes = merged(broke, [('BadGuy', sub)])
    check("a treaty's lump sum pays for a sale",
          ([mo.resources_of(out, c)[METAL] for c in (good, bad)],
           mo.market_of(out)[METAL]), ([625, 0], 5))
    check('the sale is paid', mo.credits_of(out, bad),
          mo.credits_of(broke, bad) + mo.market_total(
              METAL, 5, 0, mo.market_trait(mo.completed_research(d5b, bad))))
    check('with no notes', notes, {})

    tight = mo.set_resources(d5b, bad, [160, 350, 260, 0, 0])
    sub = building(mo.set_resources(d5, bad, [1, 350, 242, 0, 0]), 384, 661)
    out, notes = merged(tight, [('BadGuy', sub)])
    check("a treaty's lump sum pays for a ship, though diplomacy is merged "
          "after production",
          (mo.prod_builds(mo.planet_index(out)[384][1]),
           mo.resources_of(out, bad)), (661, [1, 350, 242, 0, 0]))
    check('with no notes', notes, {})

    print('a submission that spends more than the civ holds')
    sub = traded(building(short, PLANET, COLONY_SHIP), {METAL: -100})
    poor = mo.set_credits(short, me, 0)
    out, notes = merged(poor, [('DemoPlayer', sub)])
    check('is paid one order at a time: the ship is refused',
          mo.prod_builds(mo.planet_index(out)[PLANET][1]), None)
    check('and the purchase too', (mo.resources_of(out, me),
                                   mo.credits_of(out, me), mo.market_of(out)),
          ([100, 350, 260, 0, 0], 0, mo.market_of(poor)))
    check('and the player is told about both',
          [any(w in n for n in notes.get('DemoPlayer', []))
           for w in ('164 metal (100 held)', 'purchase of 100 metal')],
          [True, True])

    print('each civ pays for its own')
    theirs = next(p for p, v in mo.planet_index(served).items()
                  if v[0] == them and v[1] is not None)
    out, notes = merged(served, [
        ('DemoPlayer', building(served, PLANET, COLONY_SHIP)),
        ('BadGuy', building(served, theirs, 196))])
    check('DemoPlayer pays for its Colony Ship', mo.resources_of(out, me),
          [h - n for h, n in zip(stock, COLONY_SHIP_COST)])
    check('BadGuy pays for its own', mo.resources_of(out, them),
          [h - n for h, n in zip(mo.resources_of(served, them),
                                 mo.design_cost(served, 196))])
    check('with no notes', notes, {})

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
