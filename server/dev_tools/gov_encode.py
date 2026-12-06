"""
gov_encode.py: write a governor as the client's GVNR section
==============================================================
    from gov_encode import *

    g = Governor('Check Build', [
        Group([ProductionProgress(100, 'lower')], [
            Convert(CITIZEN, WORKER, [CurrentProduction()]),
        ]),
    ])
    blob = g.gvnr(object_id=202, planets_governed=0)

Layouts measured from governors built by hand in the client
(`tests/fixtures/governors/`: Check Build, Dummy and Probe, the last holding
every rule and condition below); `test_gov_encode.py` reproduces them byte for
byte. A kind the fixtures have not shown raises `NotMeasured`; the client
crashes on a tag it does not know, so nothing is guessed.

    GVNR  u32 id, u32 planets governed, u8 0, GVDT
    GVDT  v1: u32 name length, name, u8 0, u8 0, u32 rule count, rules
    rule  RULE v1 {u8 checked} then the rule's own section
    COND  v1: u8 connector (0 and, 1 or), u8 always (1 when empty), u32 count,
          condition sections
    COOP  u32 operator, 0 higher than, 1 lower than
    CVAL  u32 value, u32 unit: 1 absolute, 2 % of Population Count,
          3 % of Population Limit

Rules (each followed by a COND unless noted):
    RLAN  name planet after system, no payload, no COND
    RLSP  enough farmers, no payload, no COND
    RLPC  u32 from job, u32 to job
    RLRR  u32 0, u32 recruitment percent
    RLRG  v1: u32 governor id, u32 0
    RLHP  hurry production, no payload
    RLSQ  u32 queue id
    RLPR  u32 facility index (Farm 0, Factory 1, Military Camp 6, Light Turret 9)
    RLBS  u32 ship design id
    RLBC  u32 scan id
    RLGR  COND, u8 1, u32 child count, children (RULE + section each)

Conditions:
    CNCC  CVAL, COOP, u32 job counted (0 farmer, 2 scientist, 3 stationed
          military, 4 citizen)
    CNFC  CVAL, COOP, u32 facility index
    CNSC  CVAL, COOP, u32 scan id (0 planetary, 7 leader-name)
    CNCT  u32 turn, COOP
    CNPC  u32 length, text
    CNPG  u32 percent, COOP
    CNAS  CVAL, COOP, u8 0
    CNRO  u32 kind (0 base per miner, 3 empire per turn, 4 stock), u32 mineral
          (0 metal, 4 exotics), COOP, u32 amount
    CNRR  u32 percent, COOP
    CNNP  no production, no payload
    CNLM  low on money, no payload
    CNCP  i32 facility, -1 any
    CNSP  i32 scan, -1 any
    CNPD  v1: u32 design, u8 1 (only "any" measured)
    CNUS  6 bytes, only the "any design" form measured
    CNPP  u32 percent, COOP

Jobs: 0 farmer, 1 worker, 2 scientist, 4 citizen, 5 miner, 6 banker.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from save_parser import build_section                            # noqa: E402

HIGHER, LOWER = 0, 1
ABSOLUTE, PCT_COUNT, PCT_LIMIT = 1, 2, 3
FARMER, WORKER, SCIENTIST, MILITARY, CITIZEN, MINER, BANKER = 0, 1, 2, 3, 4, 5, 6
JOBS = {FARMER, WORKER, SCIENTIST, CITIZEN, MINER, BANKER}
METAL, EXOTICS = 0, 4
BASE_PER_MINER, EMPIRE_PER_TURN, STOCK = 0, 3, 4
FARM, FACTORY, MILITARY_CAMP, LIGHT_TURRET = 0, 1, 6, 9


class NotMeasured(Exception):
    """A rule or condition whose layout no client sample has shown."""


def section(tag, version, payload=b''):
    return build_section(tag, version, payload)


def u32(n):
    return struct.pack('<I', n)


def _op(op):
    if op not in ('higher', 'lower'):
        raise ValueError(op)
    return section(b'COOP', 0, u32(HIGHER if op == 'higher' else LOWER))


def _cval(value, unit):
    return section(b'CVAL', 0, u32(value) + u32(unit))


def cond_block(conds, connector='and'):
    conds = list(conds)
    head = bytes([1 if connector == 'or' else 0, 0 if conds else 1])
    return section(b'COND', 1, head + u32(len(conds))
                   + b''.join(c.encode() for c in conds))


# conditions

class Count:
    """CNCC: number of citizens or a job, against a value, absolute or a share."""

    def __init__(self, what, op, value, unit=ABSOLUTE):
        if what not in JOBS | {MILITARY}:
            raise NotMeasured(f'count of {what}')
        self.what, self.op, self.value, self.unit = what, op, value, unit

    def encode(self):
        return section(b'CNCC', 0, _cval(self.value, self.unit)
                       + _op(self.op) + u32(self.what))


class FacilityCount:
    def __init__(self, facility, op, value):
        self.facility, self.op, self.value = facility, op, value

    def encode(self):
        return section(b'CNFC', 0, _cval(self.value, ABSOLUTE)
                       + _op(self.op) + u32(self.facility))


class ScanCount:
    """CNSC: number of scans of one type held (0 planetary ... 7 leader-name)."""

    def __init__(self, scan, op, value):
        if scan not in range(8):
            raise NotMeasured(f'scan {scan}')
        self.scan, self.op, self.value = scan, op, value

    def encode(self):
        return section(b'CNSC', 0, _cval(self.value, ABSOLUTE)
                       + _op(self.op) + u32(self.scan))


class Turn:
    def __init__(self, op, value):
        self.op, self.value = op, value

    def encode(self):
        return section(b'CNCT', 0, u32(self.value) + _op(self.op))


class NameContains:
    def __init__(self, text):
        self.text = text

    def encode(self):
        t = self.text.encode('latin-1')
        return section(b'CNPC', 0, u32(len(t)) + t)


class GrowthProgress:
    def __init__(self, op, percent):
        self.op, self.percent = op, percent

    def encode(self):
        return section(b'CNPG', 0, u32(self.percent) + _op(self.op))


class PlanetSpace:
    def __init__(self, op, value):
        self.op, self.value = op, value

    def encode(self):
        return section(b'CNAS', 0, _cval(self.value, ABSOLUTE)
                       + _op(self.op) + b'\x00')


class Resource:
    def __init__(self, kind, mineral, op, value):
        if kind not in (BASE_PER_MINER, EMPIRE_PER_TURN, STOCK):
            raise NotMeasured(f'resource kind {kind}')
        # metal 0 and exotics 4 are measured; 1 to 3 follow the resource order
        if mineral not in range(5):
            raise NotMeasured(f'mineral {mineral}')
        self.kind, self.mineral, self.op, self.value = kind, mineral, op, value

    def encode(self):
        return section(b'CNRO', 0, u32(self.kind) + u32(self.mineral)
                       + _op(self.op) + u32(self.value))


class RecruitRate:
    def __init__(self, op, percent):
        self.op, self.percent = op, percent

    def encode(self):
        return section(b'CNRR', 0, u32(self.percent) + _op(self.op))


class Unmanned:
    """Insufficiently-manned ships of any design in orbit."""

    def encode(self):
        return section(b'CNUS', 0, bytes.fromhex('000000000100'))


class NoProduction:
    def encode(self):
        return section(b'CNNP', 0)


class LowMoney:
    def encode(self):
        return section(b'CNLM', 0)


class CurrentFacility:
    """If Current Production is any facility (-1)."""

    def encode(self):
        return section(b'CNCP', 0, struct.pack('<i', -1))


class CurrentDesign:
    """If Current Production is any ship design."""

    def encode(self):
        return section(b'CNPD', 1, bytes.fromhex('0000000001'))


class CurrentScan:
    def encode(self):
        return section(b'CNSP', 0, struct.pack('<i', -1))


class ProductionProgress:
    """If Production Progress is lower|higher than a percentage."""

    def __init__(self, percent, op='lower'):
        self.percent, self.op = percent, op

    def encode(self):
        return section(b'CNPP', 0, u32(self.percent) + _op(self.op))


# the earlier Check Build sample named this one; CNCP is the facility check
CurrentProduction = CurrentFacility


# rules

class _Rule:
    tag = b''
    version = 0
    has_cond = True

    def __init__(self, conds=(), connector='and'):
        self.conds, self.connector = list(conds), connector

    def own(self):
        return b''

    def encode(self):
        body = self.own()
        if self.has_cond:
            body += cond_block(self.conds, self.connector)
        return section(self.tag, self.version, body)


class NamePlanet(_Rule):
    tag, has_cond = b'RLAN', False


class EnoughFarmers(_Rule):
    tag, has_cond = b'RLSP', False


class Hurry(_Rule):
    tag = b'RLHP'


class Convert(_Rule):
    """Convert all of one job to another."""
    tag = b'RLPC'

    def __init__(self, from_id, to_id, conds=(), connector='and'):
        if from_id not in JOBS or to_id not in JOBS:
            raise NotMeasured(f'convert {from_id} to {to_id}')
        super().__init__(conds, connector)
        self.from_id, self.to_id = from_id, to_id

    def own(self):
        return u32(self.from_id) + u32(self.to_id)


class Recruit(_Rule):
    tag = b'RLRR'

    def __init__(self, percent, conds=(), connector='and'):
        super().__init__(conds, connector)
        self.percent = percent

    def own(self):
        return u32(0) + u32(self.percent)


class RunGovernor(_Rule):
    tag, version = b'RLRG', 1

    def __init__(self, governor_id, conds=(), connector='and'):
        super().__init__(conds, connector)
        self.governor_id = governor_id

    def own(self):
        return u32(self.governor_id) + u32(0)


class SwitchQueue(_Rule):
    tag = b'RLSQ'

    def __init__(self, queue_id, conds=(), connector='and'):
        super().__init__(conds, connector)
        self.queue_id = queue_id

    def own(self):
        return u32(self.queue_id)


class BuildFacility(_Rule):
    tag = b'RLPR'

    def __init__(self, facility, conds=(), connector='and'):
        super().__init__(conds, connector)
        self.facility = facility

    def own(self):
        return u32(self.facility)


class BuildShip(_Rule):
    tag = b'RLBS'

    def __init__(self, design_id, conds=(), connector='and'):
        super().__init__(conds, connector)
        self.design_id = design_id

    def own(self):
        return u32(self.design_id)


class BuildScan(_Rule):
    tag = b'RLBC'

    def __init__(self, scan_id, conds=(), connector='and'):
        super().__init__(conds, connector)
        self.scan_id = scan_id

    def own(self):
        return u32(self.scan_id)


class Group:
    """Group: conditions, then the rules that run only when they hold."""

    def __init__(self, conds, rules, connector='and'):
        self.conds, self.rules, self.connector = list(conds), list(rules), connector

    def encode(self):
        body = cond_block(self.conds, self.connector) + b'\x01'
        body += u32(len(self.rules))
        body += b''.join(rule_block(r) for r in self.rules)
        return section(b'RLGR', 0, body)


def rule_block(rule, checked=True):
    return (section(b'RULE', 1, b'\x01' if checked else b'\x00')
            + rule.encode())


class Governor:
    def __init__(self, name, rules):
        self.name, self.rules = name, list(rules)

    def gvdt(self):
        name = self.name.encode('latin-1')
        body = u32(len(name)) + name + b'\x00\x00'
        body += u32(len(self.rules))
        body += b''.join(rule_block(r) for r in self.rules)
        return section(b'GVDT', 1, body)

    def gvnr(self, object_id, planets_governed=0):
        return section(b'GVNR', 0,
                       u32(object_id) + u32(planets_governed)
                       + b'\x00' + self.gvdt())
