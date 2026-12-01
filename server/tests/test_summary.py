"""
test_summary.py: what the companion app reads from one civ's view
=================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_summary.py

`summary.summarize` reads the view the relay serves a seat. A civ's own
fields read the same from its view as from the whole turn, since the view
keeps them. The news comes out as the text the client draws, without its
markup.

Fixture: `server/tests/fixtures/diplomacy/d9.b64` (turn 181, tracked).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools'),
          ROOT):
    if d not in sys.path:
        sys.path.insert(0, d)

import save_parser as sp
import fog
import news
import summary
from sim import fog as sight
from sim import load
from sim import state

GALAXY = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'diplomacy', 'd9.b64')
D4 = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'diplomacy', 'd4.b64')
PASS, FAIL = [], []

# The client's markup characters; none is left in a summary's text.
MARKUP = (summary.TOOLTIP, summary.ICON, summary.COLOUR, summary.RULE)


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def quiet(_msg=''):
    pass


OWN_FIELDS = ('turn', 'civ', 'credits', 'reputation', 'planets', 'ships',
              'recon', 'population')

# What a ship in vicinity may carry: no size, design or destination, which
# take a fleet or route scan.
VICINITY_FIELDS = {'oid', 'kind', 'owner', 'stance', 'threat', 'location', 'near',
                   'distance'}

# Turn 110 and the engine's turn 111 of one game, with facilities building and
# ships under way.
BEFORE = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'admirals', 'a0.b64')
AFTER = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'admirals', 'a3.b64')


def main():
    print('markup comes out as the text the client draws')
    check('a link marker goes',
          summary.plain("Battle \x07at Planet 'HQ' (3/1/2-1)\x07<|clickable>: "
                        "A vs B"),
          "Battle at Planet 'HQ' (3/1/2-1): A vs B")
    check('an icon goes and the text after it stays',
          summary.plain('Missing \x0c<Resource3>164 Metal'), 'Missing 164 Metal')
    check('a colour goes',
          summary.plain('\r<00ffff|20>GoodGuy\r<default>\'s fire'),
          'GoodGuy\'s fire')
    check('a tab stays and its width goes',
          summary.plain('a\t<auto>b\t<-61>c'), 'a\tb\tc')
    check('a tooltip goes with the tags nested in it',
          summary.plain('\x071,009\x07<Light\n\x0b\n\x0c<Ship>mxf: \t<auto>2 x '
                        '285>\r<default>/'),
          '1,009/')
    check('an unclosed tag ends the text rather than raising',
          summary.plain('ok \x0c<Broken'), 'ok ')
    check('text with no markup is unchanged',
          summary.plain('Research complete'), 'Research complete')

    blob = sp.load_any(GALAXY)
    galaxy = load.load(blob)
    names = sorted(c.name for c in galaxy.civs.values())
    for civ in ('BadGuy', 'GoodGuy'):
        print(f'\n{civ}\'s view')
        view = fog.project(blob, civ, log=quiet)
        out = summary.summarize(sp.encode_save(view), civ)
        whole = summary.summarize(sp.encode_save(blob), civ)
        check('it is that civ\'s', out['civ'], civ)
        check('of the turn the fixture holds', out['turn'], galaxy.turn)
        check('its own fields read as they do from the whole turn',
              {k: out.get(k) for k in OWN_FIELDS},
              {k: whole.get(k) for k in OWN_FIELDS})
        check('credits are read', isinstance(out.get('credits'), int), True)
        jobs = out['population']['jobs']
        check('population is counted by job name',
              all(isinstance(k, str) and v > 0 for k, v in jobs.items()), True)
        own = next(c for c in galaxy.civs.values() if c.name == civ)
        check('citizens add up to those on its planets',
              sum(jobs.values()),
              sum(len(p.citizens) for p in galaxy.civ_planets(own.oid)))

        scores = out.get('scores') or []
        check('the highscore list names the galaxy\'s civs',
              sorted(r['civ'] for r in scores), names)
        check('one row is the reader\'s own',
              [r['civ'] for r in scores if r['me']], [civ])
        check('highest score first',
              [r['score'] for r in scores],
              sorted((r['score'] for r in scores), reverse=True))
        mine = next(r for r in scores if r['me'])
        check('its row carries the reputation the civ holds',
              mine['reputation'], out['reputation'])

        items = out.get('news')
        held = news.items_of(view, own.oid)
        check('every news item the civ holds is there',
              len(items or []), len(held or []))
        check('in the order the civ holds them',
              [n['turn'] for n in items or []],
              [n['turn'] for n in held or []])
        check('no title or text carries markup',
              any(ch in n['title'] + n['text']
                  for n in items or [] for ch in MARKUP), False)
        check('no title keeps a link marker',
              any('|clickable' in n['title'] for n in items or []), False)

        rows = out['planets']
        check('every planet the civ owns is listed once',
              sorted(r['oid'] for r in rows),
              sorted(p.oid for p in galaxy.civ_planets(own.oid)))
        check('every planet has a label and a system',
              all(r['label'] and r['system'] and r['system_label'] for r in rows), True)
        check('no planet holds more citizens than its maximum',
              all(r['citizens'] <= r['max'] for r in rows if 'max' in r), True)
        ships = out['ships']
        check('every ship the civ owns is counted once',
              sum(r['ships'] for r in ships), len(galaxy.civ_ships(own.oid)))
        check('every ship row says where it is',
              all(r.get('location') for r in ships), True)

        scouted = out['recon']['planets']
        mine = {p.oid for p in galaxy.civ_planets(own.oid)}
        seen = {oid: (turn, got) for sun, (turn, planets) in own.seen.items()
                for oid, got in planets.items()}
        check('scouted planets are in systems the civ has entered',
              all(r['oid'] in seen for r in scouted), True)
        check('none of them is the civ\'s own',
              any(r['oid'] in mine for r in scouted), False)
        check('each carries the population and turn as the civ last saw them',
              all((r['seen'], r['population'])
                  == (seen[r['oid']][0], seen[r['oid']][1][1]) for r in scouted),
              True)
        check('an owned one names a civ of the galaxy',
              all(r['owner'] in names for r in scouted if 'owner' in r), True)
        near = out['recon']['ships']
        reached = sight.client_seen(galaxy, own.oid)
        check('ships in vicinity are the rival groups the client\'s rule reaches',
              sorted(r['oid'] for r in near), sorted(reached))
        check('a rival shows only as a ship or a fleet, its owner, place and stance',
              all(set(r) <= VICINITY_FIELDS for r in near), True)
        check('a threat names the nearest of the civ\'s own and how far',
              all('near' in r and r['distance'] >= 0 for r in near if r['threat']), True)
        check('the civ has scouted planets to list', bool(scouted), True)
        check('every planet the civ has seen and does not own is listed',
              len(scouted),
              sum(1 for oid, (_t, (o, _p)) in seen.items()
                  if oid not in mine and o != own.oid))

    print('\nplace labels as the client writes them')
    whole = summary.summarize(sp.encode_save(blob), 'BadGuy')
    hq = next(r for r in whole['planets'] if r['name'] == "BadGuy's HQ")
    check("BadGuy's HQ reads as its news does, (3/1/2-1)", hq['label'], '3/1/2-1')
    check('its system is the planet\'s label without the place', hq['system_label'], '3/1/2')
    check('a system with no stored name reads as the client writes it',
          hq['system'], 'Unnamed')

    print('\nships in vicinity on d4, from GoodGuy\'s view')
    d4 = sp.load_any(D4)
    rows = summary.summarize(sp.encode_save(fog.project(d4, 'GoodGuy', log=quiet)),
                             'GoodGuy')['recon']['ships']
    check('GoodGuy\'s ship by BadGuy\'s HQ sees the three ships in its orbit',
          sorted(r['oid'] for r in rows), [663, 677, 678])
    check('each reads as a BadGuy ship there',
          {(r['kind'], r['owner'], r['location']) for r in rows},
          {('Ship', 'BadGuy', "Orbiting BadGuy's HQ (3/1/2-1)")})
    check('at peace, none is a threat', any(r['threat'] for r in rows), False)
    check('nothing beyond what the list may carry',
          all(set(r) <= VICINITY_FIELDS for r in rows), True)

    print('\nthe next turn, as the engine ticked it')
    before, after = sp.load_any(BEFORE), sp.load_any(AFTER)
    for civ in ('GoodGuy', 'BadGuy'):
        a = summary.summarize(sp.encode_save(before), civ)
        b = summary.summarize(sp.encode_save(after), civ)
        later = {r['oid']: r.get('production') for r in b['planets']}
        building = [(r['production'], later.get(r['oid'])) for r in a['planets']
                    if r.get('production', {}).get('kind') == 'FCLT']
        if building:
            check(f'{civ}: each build gains its production a turn',
                  [n['progress'] - p['progress'] for p, n in building],
                  [p['per_turn'] for p, _n in building])
            check(f'{civ}: and has a turn fewer left, or the same',
                  all(p['turns'] - n['turns'] in (0, 1) for p, n in building), True)
        etas = {r['oid']: r.get('eta') for r in b['ships']}
        moving = [(r['eta'], etas.get(r['oid'])) for r in a['ships'] if r.get('eta')]
        check(f'{civ}: each ship under way arrives a turn sooner',
              [x - y for x, y in moving], [1] * len(moving))
    g0, g1 = load.load(before), load.load(after)
    rows = summary.summarize(sp.encode_save(before), 'GoodGuy')['ships']
    for r in rows:
        if r.get('eta') and not r['fleet']:
            gone = g1.ships[r['oid']].order.progress - g0.ships[r['oid']].order.progress
            check(f'{r["name"]}: its speed is the distance the engine moved it',
                  round(gone, 1), r['speed'])

    print('\na ship\'s command and crew, as the client\'s Ships page shows them')
    own = next(c for c in g0.civs.values() if c.name == 'GoodGuy')
    places = summary.Places(g0, summary._sector_size(before))
    ship = next(s for s in g0.civ_ships(own.oid) if s.orbit)
    away = next(sun for sun in g0.suns if sun != g0.planets[ship.orbit].system)
    # A new order carries where the ship sets out from as its id.
    order = state.Order(kind=2, target=g0.suns[away], ref=ship.orbit)
    row = summary._vessel(g0, own, places, ship.oid, 'probe', [ship], ship.orbit,
                          order, ship.pos, False)
    check('a new order names where the ship is going, not where it sets out from',
          row['command'], f'Scouting {places.named(away)}')
    check('every ship row counts its chassis\'s seats',
          all(r['seats'] >= r['crew_needed'] and r['seats'] >= r['crew']
              for r in rows if 'crew' in r), True)

    print('\nthe civ asked for')
    view = fog.project(blob, 'GoodGuy', log=quiet)
    check('a view does not say whose it is, which is why the civ is named',
          load.load(view).civs[load.load(view).player].name, 'BadGuy')
    try:
        summary.summarize(sp.encode_save(view), 'Nobody')
        raised = False
    except ValueError:
        raised = True
    check('a civ the view does not hold is refused', raised, True)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    for name in FAIL:
        print(f'  failed: {name}')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
