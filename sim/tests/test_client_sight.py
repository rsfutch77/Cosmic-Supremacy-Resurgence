"""
test_client_sight.py: the client's rule for which rival ships it draws
======================================================================
    server\\.venv\\Scripts\\python.exe sim\\tests\\test_client_sight.py

`fog.client_seen` follows the client's code: `0x542850` lists the eyes and
`0x4DC6D0` marks each rival group an eye reaches. Each case here is one branch
of that code, on a small galaxy built in place. The comparison with a capture's
seen bytes is a separate check.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server', 'dev_tools'), ROOT):
    if d not in sys.path:
        sys.path.insert(0, d)

from sim import fog                                             # noqa: E402
from sim import state as st                                     # noqa: E402

PASS, FAIL = [], []
ME, RIVAL = 1, 2
NEUTRON, TACHYON = 0, 1         # scanner part ids, ranges 30 and 50
SCOUT, CLOAKED = 10, 11         # design ids
D4 = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'diplomacy', 'd4.b64')
GOODGUY = 656


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def galaxy(rival_at, design=SCOUT, my_scanner=NEUTRON, planet=False, version=565,
           traits=None, completed=(0,)):
    """My one ship at the origin, or my one planet there, and one rival ship."""
    g = st.Galaxy(turn=5, content_version=version, market=[], high_water=100,
                  suns={50: (500.0, 0.0, 0.0)}, radius={}, civs={}, planets={},
                  ships={}, fleets={}, designs={}, treaties={})
    g.civs[ME] = st.Civ(ME, 'Me', completed=list(completed))
    g.civs[RIVAL] = st.Civ(RIVAL, 'Rival', completed=[0], traits=traits)
    g.designs[SCOUT] = st.Design(SCOUT, RIVAL, 'scout', {'scanners': [NEUTRON]})
    g.designs[CLOAKED] = st.Design(CLOAKED, RIVAL, 'ghost',
                                   {'scanners': [NEUTRON], 'modules': [fog.CLOAKING_DEVICE]})
    g.designs[20] = st.Design(20, ME, 'eye', {'scanners': [my_scanner]})
    if planet:
        g.planets[30] = st.Planet(30, ME, 50, (0.0, 0.0, 0.0), 'Home')
    else:
        g.ships[40] = st.Ship(40, ME, (0.0, 0.0, 0.0), 20, [], 1.0)
    g.ships[41] = st.Ship(41, RIVAL, (rival_at, 0.0, 0.0), design, [], 1.0)
    return g


def seen(g):
    return 41 in fog.client_seen(g, ME)


def main():
    print('a ship sees as far as its scanner')
    check('just inside a Neutron Scanner\'s 30', seen(galaxy(29.9)))
    check('exactly at 30 is not reached: the client wants the range greater',
          seen(galaxy(30.0)), False)
    check('a Tachyon Scanner reaches 49', seen(galaxy(49.0, my_scanner=TACHYON)))

    print('\ntrait 13 raises a ship\'s scanner, rounded half away from zero')
    g = galaxy(0.0)
    g.civs[ME].traits = [0] * 14
    g.civs[ME].traits[13] = -15
    check('30 less 15% is 25: 4.5 rounds to 5',
          fog.ship_scanner(g, g.ships[40]), 25)
    g.civs[ME].traits[13] = 10
    check('30 and 10% is 33', fog.ship_scanner(g, g.ships[40]), 33)

    print('\na planet sees as far as the best scanner the civ has researched')
    check('with only the starting tech, 30', seen(galaxy(29.0, planet=True)))
    check('not 31', seen(galaxy(31.0, planet=True)), False)
    check('tech 20 grants the Subspace Scanner, so 69',
          seen(galaxy(69.0, planet=True, completed=(0, 20))))
    check('the planet takes no trait 13',
          fog.client_eyes(galaxy(0.0, planet=True, completed=(0, 21)), ME)[0][1], 100)

    print('\na cloaked ship is reached at 40% of the range, less its owner\'s trait 12')
    check('11.9 of 30 is inside 40%', seen(galaxy(11.9, design=CLOAKED)))
    check('12.1 is not', seen(galaxy(12.1, design=CLOAKED)), False)
    traits = [0] * 13
    traits[12] = 10
    check('a trait 12 of 10 hides it at 10.0',
          seen(galaxy(10.0, design=CLOAKED, traits=traits)), False)
    check('below content version 150 a cloak hides 75%: 7.4 seen, 7.6 not',
          (seen(galaxy(7.4, design=CLOAKED, version=100)),
           seen(galaxy(7.6, design=CLOAKED, version=100))), (True, False))

    print('\na fleet')
    g = galaxy(20.0, design=CLOAKED)
    g.ships[42] = st.Ship(42, RIVAL, (20.0, 0.0, 0.0), SCOUT, [], 1.0, fleet=60)
    g.ships[41].fleet = 60
    g.fleets[60] = st.Fleet(60, RIVAL, (20.0, 0.0, 0.0), 'mixed', [41, 42])
    check('partly cloaked, it is reached at the full range',
          60 in fog.client_seen(g, ME))
    check('its ships are not listed apart from it',
          fog.client_seen(g, ME) & {41, 42}, set())
    g.ships[42].design = CLOAKED
    check('wholly cloaked, it is not reached at 20 of 30',
          60 in fog.client_seen(g, ME), False)

    print('\na live system scan')
    g = galaxy(520.0, design=CLOAKED)
    check('without it, a ship far away is unseen', seen(g), False)
    check('its sun sees twice the best scanner, cloaks included',
          41 in fog.client_seen(g, ME, scanned=[50]))

    print('\nas the client drew d4 (Report, 20 November 2026)')
    import save_parser as sp
    from sim import load
    d4 = load.load(sp.load_any(D4))
    check('BadGuy\'s ship 662, 57 units from sun 232, was unseen by GoodGuy',
          662 in fog.client_seen(d4, GOODGUY), False)
    check('and seen once GoodGuy scanned the system of sun 232',
          662 in fog.client_seen(d4, GOODGUY, scanned=[232]))

    print('\nthe civ\'s own')
    g = galaxy(5.0)
    check('its own ships are not listed', 40 in fog.client_seen(g, ME), False)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    for name in FAIL:
        print(f'  failed: {name}')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
