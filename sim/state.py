"""
The simulator's galaxy state: the subset of a save blob the turn rules read
and write, as plain Python objects keyed by the engine's object ids.
"""
from dataclasses import dataclass, field

from . import tables

JOBS = {0: 'farmer', 1: 'worker', 2: 'scientist', 3: 'military', 5: 'miner',
        6: 'banker'}
STANCES = {0: 'neutral', 1: 'war', 2: 'cease-fire', 3: 'peace', 4: 'alliance'}
ORDERS = {0: 'none', 1: 'move', 3: 'colonise'}


@dataclass
class Design:
    oid: int
    owner: int
    name: str
    parts: dict                     # category -> [part id], tables.CATEGORIES order
    inactive: bool = False

    def _all(self):
        for cat in tables.CATEGORIES:
            table = tables.TABLES[cat]
            for pid in self.parts.get(cat, ()):
                yield cat, table[pid]

    def _sums(self):
        """The parts' totals, worked out once: a design's parts never change."""
        got = self.__dict__.get('_cached')
        if got is None:
            fp, res = [0, 0, 0], [0] * len(tables.RESOURCES)
            got = {'units': 0, 'shield': 0, 'thrust': 0, 'space_used': 0, 'space': 0,
                   'cost': 0, 'upkeep': 0}
            for c, p in self._all():
                got['units'] += p.units
                got['cost'] += p.cost
                got['upkeep'] += p.upkeep
                res = [a + b for a, b in zip(res, p.resources)]
                if c == 'shields':
                    got['shield'] += p.stat
                elif c == 'weapons':
                    fp = [a + b for a, b in zip(fp, p.fp)]
                elif c == 'engines':
                    got['thrust'] += p.stat
                if c == 'chassis':
                    got['space'] += p.space
                else:
                    got['space_used'] += p.space
            got['firepower'], got['resources'] = tuple(fp), tuple(res)
            self.__dict__['_cached'] = got
        return got

    @property
    def chassis(self):
        ids = self.parts.get('chassis') or [None]
        return ids[0]

    @property
    def heavy(self):
        return self.chassis is not None and self.chassis not in tables.LIGHT_CHASSIS

    @property
    def units(self):
        return self._sums()['units']

    @property
    def shield(self):
        """Shield strength in percent of units."""
        return self._sums()['shield']

    @property
    def hitpoints(self):
        """Units raised by shields, at full condition."""
        return self.units * (100 + self.shield) / 100

    @property
    def firepower(self):
        """(vs light ships, vs heavy ships, vs planets), before rank."""
        return self._sums()['firepower']

    @property
    def thrust(self):
        return self._sums()['thrust']

    @property
    def space_used(self):
        return self._sums()['space_used']

    @property
    def space(self):
        return self._sums()['space']

    @property
    def cost(self):
        return self._sums()['cost']

    @property
    def upkeep(self):
        return self._sums()['upkeep']

    @property
    def resources(self):
        return self._sums()['resources']


@dataclass
class Order:
    kind: int                       # ORDERS
    target: tuple = None            # x, z, y
    progress: float = 0.0
    legs: list = field(default_factory=list)    # [(origin, dest, length)]
    ref: int = 0                    # object behind the order, 0 for a point
    flown: list = field(default_factory=list)   # legs already behind the ship
    runs: int = 0                   # bio-bombing turns left
    bombs: int = 0                  # bio-bomb sets dropped a turn


@dataclass
class Ship:
    oid: int
    owner: int
    pos: tuple                      # x, z, y
    design: int
    crew: list                      # [(job, owner)]
    condition: float                # 1.0 undamaged
    orbit: int = 0                  # planet id, 0 in open space
    order: Order = None
    admiral: int = 0
    fleet: int = 0                  # the fleet it is in, 0 for none
    crew_xp: list = field(default_factory=list)     # experience, one per crew member
    arrived: int = -1               # the turn it last reached its order's target


@dataclass
class Fleet:
    oid: int
    owner: int
    pos: tuple
    name: str
    ships: list                     # ship ids, in order
    orbit: int = 0
    order: Order = None
    admiral: int = 0


@dataclass
class Production:
    kind: str                       # 'WLTH', 'FCLT', 'SCAN' or 'SHIP'
    item: int = None                # facility type or design id
    progress: int = 0               # production points toward the item
    hurried: bool = False
    queue: int = 0                  # production queue id, 0 for none
    entry: int = 0                  # the queue entry being built


@dataclass
class Planet:
    oid: int
    owner: int                      # 0 for unowned
    system: int                     # the SUN's object id
    pos: tuple
    name: str
    rates: tuple = None             # PLPR+4..+6, food, production and science per worker
    ore: int = None                 # the ship resource it mines, tables.RESOURCES index
    ore_rate: int = None            # ship resource per miner
    citizens: list = field(default_factory=list)    # [(job, owner)]
    military: list = field(default_factory=list)    # [(job, owner)]
    military_xp: list = field(default_factory=list)  # experience, one per soldier
    facilities: dict = field(default_factory=dict)  # type -> count
    food: tuple = None              # (store, capacity)
    recruit: int = None             # percent of food diverted to recruitment
    base_space: int = None
    lost_space: int = None          # battle damage
    production: Production = None
    founded: int = None             # turn
    pop_history: list = None        # 8 words, newest first; bit 12 marks pre-growth
    history_len: int = 0            # filled slots
    military_cost: int = None       # food per soldier
    military_food: int = None       # the military store
    governor: int = 0
    loyalty: float = 100.0          # percent, derived from rulers and the citizens on load
    bio_penalty: float = 0.0        # the ruler's standing bio-bomb penalty toward the civ it took the planet from
    rulers: list = field(default_factory=list)  # [(owner, influence, first turn, last turn)]
    prior_owner: int = 0            # who held it before a conquest
    unrest: int = 0                 # turns in a row below the rebellion line
    blight: int = 0                 # space bio-bombs have made uninhabitable
    defence_damage: float = 0.0     # bombed off the defence while attackers stay in orbit

    def loyal(self):
        """Loyalty as the planet feels it: the conqueror list's figure less the
        ruler's standing bio-bomb penalty."""
        return max(0.0, self.loyalty - self.bio_penalty)

    def jobs(self):
        out = {}
        for job, _owner in self.citizens:
            out[job] = out.get(job, 0) + 1
        return out


@dataclass
class Civ:
    oid: int
    name: str
    credits: int = None
    research: int = None            # points banked toward the topic, Owner:12
    uid: int = None                 # Owner:4; 0 leaves research unticked
    goal: int = None                # second research field, the topic aimed for
    resources: list = None          # tables.RESOURCES order
    completed: list = None          # technology ids
    topic: int = None               # technology being researched, -1 none
    traits: tuple = None
    active_turn: int = None         # SERV baseline, the turn last seen active
    active: bool = False            # SERV flag, set while active this turn
    explored: set = field(default_factory=set)      # EXSY, system ids entered
    seen: dict = field(default_factory=dict)  # EXSY: system -> (turn, {planet: (owner, pop)})
    scans: dict = field(default_factory=dict)  # scan kind -> built and unused
    watching: dict = field(default_factory=dict)  # system -> turns of a system scan left
    intel: list = field(default_factory=list)  # scan reports, newest last
    news: list = field(default_factory=list)   # (turn, what) the civ was told
    golden_age: int = 0             # turns left, CVTR+12
    score: float = 0.0              # Owner:28 as loaded, plus battle score the simulator counts
    reputation: float = 0.0         # Owner:32, which the corruption formula reads
    stances: dict = field(default_factory=dict)     # other civ -> STANCES code


@dataclass
class Treaty:
    oid: int
    proposer: int
    recipient: int
    kind: int
    status: int
    length: int
    start: int


@dataclass
class Galaxy:
    turn: int
    content_version: int
    market: list                    # units the market holds, tables.RESOURCES order
    high_water: int                 # highest object id in use
    suns: dict                      # sun id -> pos
    radius: dict                    # sun or planet id -> radius
    civs: dict
    planets: dict
    ships: dict                     # every ship, in a fleet or not
    fleets: dict
    designs: dict
    treaties: dict
    gaps: list = field(default_factory=list)    # what the loader could not read
    declared: set = field(default_factory=set)  # (declarer, target) wars declared in the simulator
    fought: set = field(default_factory=set)    # (civ, enemy) past civ's first scoring battle
    system_planets: dict = field(default_factory=dict)  # sun id -> planet ids in SOLA order
    player: int = 0                 # the civ the client plays as when it loads the save, GLOB
    homes: dict = field(default_factory=dict)  # civ -> homeworld, for scoring; filled by sim/galaxies.py
    score_terms: dict = field(default_factory=dict)  # civ -> score's state terms as the tick began
    biobombed: dict = field(default_factory=dict)  # (bomber, victim) -> standing bomb sets, KNPL +26

    def civ_planets(self, civ):
        return [p for p in self.planets.values() if p.owner == civ]

    def civ_ships(self, civ):
        return [s for s in self.ships.values() if s.owner == civ]
