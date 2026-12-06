"""
test_gov_encode.py: the governor encoder reproduces client-made GVNRs
=====================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_gov_encode.py

The fixtures are governors built by hand in the client on 3 December 2026 and
read back from their saves: Check Build (id 202 in another galaxy), and Dummy
(202) and Probe (204) from one galaxy. Probe holds every rule and condition
the encoder writes, with odd values so each can be found.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'server', 'dev_tools'))

from gov_encode import *                                      # noqa: E402,F403

FIX = os.path.join(ROOT, 'server', 'tests', 'fixtures', 'governors')
FAILED = []


def check(name, ok):
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        FAILED.append(name)


def fixture(name):
    return open(os.path.join(FIX, name), 'rb').read()


def probe():
    def cv(*conds):
        return Convert(CITIZEN, WORKER, conds)

    rules = [
        NamePlanet(),
        Convert(CITIZEN, FARMER),
        Recruit(37),
        RunGovernor(202),
        Hurry(),
        EnoughFarmers(),
        SwitchQueue(203),
        Convert(CITIZEN, MINER),
        Convert(CITIZEN, SCIENTIST),
        Convert(CITIZEN, BANKER),
        Convert(FARMER, SCIENTIST),
        Convert(FARMER, BANKER),
        BuildFacility(FARM),
        BuildFacility(FACTORY),
        BuildFacility(LIGHT_TURRET),
        BuildFacility(MILITARY_CAMP),
        BuildShip(192),
        BuildScan(0),
        cv(Count(CITIZEN, 'higher', 41)),
        cv(Count(FARMER, 'lower', 42)),
        cv(Count(MILITARY, 'higher', 43)),
        cv(FacilityCount(FARM, 'lower', 44)),
        cv(Count(CITIZEN, 'higher', 45, PCT_LIMIT)),
        cv(Count(CITIZEN, 'lower', 46, PCT_COUNT)),
        cv(Turn('higher', 111)),
        cv(Turn('lower', 112)),
        cv(NameContains('XQZ')),
        cv(GrowthProgress('lower', 47)),
        cv(PlanetSpace('higher', 48)),
        cv(Resource(STOCK, METAL, 'lower', 49)),
        cv(Resource(STOCK, EXOTICS, 'lower', 50)),
        cv(Resource(BASE_PER_MINER, METAL, 'higher', 51)),
        cv(Resource(BASE_PER_MINER, EXOTICS, 'higher', 52)),
        cv(Resource(EMPIRE_PER_TURN, METAL, 'lower', 53)),
        cv(RecruitRate('higher', 54)),
        cv(Unmanned()),
        cv(NoProduction()),
        cv(LowMoney()),
        cv(CurrentFacility()),
        cv(CurrentDesign()),
        cv(CurrentScan()),
        cv(Count(CITIZEN, 'higher', 61), Turn('higher', 62)),
        Convert(CITIZEN, WORKER,
                [Count(CITIZEN, 'higher', 63), Turn('higher', 64)], 'or'),
        # item 44 is stored as the client saved it; see the While open question
        cv(Count(SCIENTIST, 'higher', 65, PCT_COUNT)),
        Group([Turn('higher', 66)], [cv()]),
        Group([], [Group([NameContains('ZXQ')], [cv()])]),
    ]
    return Governor('Probe', rules)


def probe2():
    def cv(*conds):
        return Convert(CITIZEN, WORKER, conds)

    return Governor('Probe 2', [
        cv(ScanCount(0, 'lower', 71)),
        cv(ScanCount(7, 'lower', 72)),
        cv(FacilityCount(13, 'lower', 73)),
        cv(FacilityCount(16, 'lower', 74)),
        cv(Resource(STOCK, 1, 'lower', 75)),
        cv(Resource(STOCK, 2, 'lower', 76)),
        cv(Resource(STOCK, 3, 'lower', 77)),
        BuildFacility(13),
        BuildFacility(14),
        BuildFacility(16),
        BuildFacility(17),
        BuildFacility(19),
        BuildShip(192),
    ])


def main():
    g = Governor('Check Build', [
        Group([ProductionProgress(100, 'lower')], [
            Convert(CITIZEN, WORKER, [CurrentProduction()]),
        ]),
    ])
    check('Check Build matches the client byte for byte',
          g.gvnr(202, 1) == fixture('check_build_by_hand.gvnr'))

    d = Governor('Dummy', [Recruit(0)])
    check('Dummy matches the client byte for byte',
          d.gvnr(202, 0) == fixture('dummy_by_hand.gvnr'))

    got, want = probe().gvnr(204, 0), fixture('probe_by_hand.gvnr')
    if got != want:
        n = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b),
                 min(len(got), len(want)))
        print(f'        first difference at byte {n}: '
              f'{len(got)} bytes, client {len(want)}')
    check('Probe (46 rules) matches the client byte for byte', got == want)

    check('Probe 2 (scan counts, Mine ids, deuterium to crystal) matches',
          probe2().gvnr(205, 0) == fixture('probe2_by_hand.gvnr'))

    for label, build in (
            ('an unmeasured mineral is refused',
             lambda: Resource(STOCK, 5, 'lower', 1)),
            ('an unmeasured job is refused', lambda: Convert(9, WORKER)),
            ('an unmeasured count target is refused',
             lambda: Count(9, 'higher', 1))):
        try:
            build()
            check(label, False)
        except NotMeasured:
            check(label, True)

    print(f'\n{len(FAILED)} failed' if FAILED else '\nall passed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
