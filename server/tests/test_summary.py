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
from sim import load

GALAXY = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'diplomacy', 'd9.b64')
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
              'fleets', 'population')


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
