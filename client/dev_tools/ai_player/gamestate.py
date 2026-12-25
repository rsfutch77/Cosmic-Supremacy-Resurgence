"""
gamestate.py: Read-only snapshot of the running game for the AI player.

Wraps ejbo_viewer's EJBO scan in the entity model of STRATEGY.md §2. Nothing
here writes to the game; actuators live in actions.py.
"""
import collections
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ejbo_viewer as ev

# .data statics, stable across launches.
TURN_COUNTER     = 0x008578E8
LOCAL_PLAYER     = 0x00857904   # ref node -> the human civ's Owner

# PlanetProperties sits at planet_tag + 88 (allocation + 0x60).
PLANET_PROPERTIES = 88

# Ship:52 order types the UI can issue. Type 8 is unidentified.
ORDER_TYPES = {0: "none", 1: "move", 2: "scout", 3: "colonize", 4: "attack",
               5: "conquer", 6: "bio bomb", 7: "move near"}

# Order types that become an escort of Ship:56, the target-object reference node,
# when it is live (Ship::HasActiveTargetedOrder, 0x004D9880). With the null node
# they follow the route like any other order. Colonize and Scout use coordinates.
TARGETED_ORDER_TYPES = (1, 4, 7)
NULL_NODE        = ev.NULL_REF_NODE      # 0x00857C54
PILING_UP_WEALTH = 0x0080B540            # shared "generating wealth" singleton
FACILITY_VFTABLE = 0x00752BA4

# Id tables; full stats in docs/CosmicSupremacy_Stat_Tables.md. Job 3 is the
# UI's "Military": stationed units and ship crew are citizen records with job 3.
# Job id 4 is unused.
JOBS       = {0: "farmer", 1: "worker", 2: "scientist", 3: "military/crew",
              5: "miner", 6: "banker"}
CREW_JOB   = 3
FACILITIES = {0: "farm", 1: "factory", 2: "shipyard",
              3: "automated factory", 4: "university", 5: "science lab",
              6: "military camp", 7: "military academy", 8: "defence agency",
              9: "light turret", 10: "heavy turret", 11: "shield generator",
              12: "propaganda office", 13: "mine", 14: "robo mine",
              15: "bunker", 16: "banking center", 17: "planetary fortress",
              18: "hyperspace transmitter", 19: "hyperspace receiver",
              20: "command center"}
ORDERS     = {0: "none", 1: "move", 2: "scout", 3: "colonize", 4: "attack",
              5: "conquer", 7: "move-near"}
MODULES    = {0: "colony module", 1: "troop bay", 2: "large pilot cabin",
              3: "cloaking device", 4: "bio bombs", 5: "wormhole generator"}
CHASSIS    = {0: "shuttle", 1: "corvette", 2: "frigate", 3: "destroyer",
              4: "cruiser", 5: "battleship"}
RESOURCES  = {0: "metal", 1: "deuterium", 2: "radioactives", 3: "crystal",
              4: "exotics"}

PTR_LO, PTR_HI = 0x00010000, 0x7FFF0000


def is_ptr(v):
    return v is not None and PTR_LO < v < PTR_HI


class Obj:
    """One EJBO-tagged object, with fields read by annotation offset: p.u32(104)."""

    def __init__(self, snap, raw):
        self.snap = snap
        self.raw  = raw
        self.addr = raw["addr"]
        self.id   = raw["id"]
        self.type = raw["type"]
        self.name = raw["name"]
        self._f   = {f["offset"]: f for f in raw["fields"]}

    def __repr__(self):
        n = f" {self.name!r}" if self.name else ""
        return f"<{self.type} #{self.id}{n} @0x{self.addr:08X}>"

    # Primitive reads return None when the offset is outside the class window.
    def u32(self, off):
        f = self._f.get(off)
        return None if f is None else f["u32"]

    def i32(self, off):
        f = self._f.get(off)
        return None if f is None else f["i32"]

    def f32(self, off):
        """Decode a float from the raw bytes (the viewer's 'f32' key may be blank)."""
        f = self._f.get(off)
        if f is None:
            return None
        return struct.unpack("<f", bytes.fromhex(f["raw"]))[0]

    def byte(self, off, n):
        f = self._f.get(off)
        return None if f is None else bytes.fromhex(f["raw"])[n]

    def sso(self, off):
        """MSVC std::string in its small-buffer form: 16 chars, then _Mysize."""
        size = self.u32(off + 16)
        if size is None or not 0 <= size <= 15:
            return ""
        b = b"".join(bytes.fromhex(self._f[off + k]["raw"])
                     for k in range(0, 16, 4) if off + k in self._f)
        return b[:size].decode("latin-1", "replace")

    def vec(self, off, stride):
        """std::vector at [off, off+4, off+8] -> list of `stride`-byte records."""
        b, e = self.u32(off), self.u32(off + 4)
        if not is_ptr(b) or e is None or e <= b:
            return []
        span = e - b
        if span % stride or span > 1 << 20:
            return []
        data = self.snap.read(b, span)
        return [] if data is None else [data[i:i + stride]
                                        for i in range(0, span, stride)]

    def node_target(self, off):
        """Follow a reference node to the target's allocation start, or None."""
        v = self.u32(off)
        if not is_ptr(v) or v == NULL_NODE:
            return None
        t = self.snap.rd32(v)
        return t if is_ptr(t) else None


class Civ(Obj):
    @property
    def civ_name(self):  return self.sso(-44)
    @property
    def key(self):       return self.u32(-16)          # stable registry key
    @property
    def cash(self):      return self.i32(8)
    @property
    def research(self):  return self.i32(12)
    @property
    def score(self):     return self.i32(28)
    @property
    def topic(self):     return self.i32(144)          # -1 = none

    @property
    def completed(self):
        """[(techId, cost)]: technologies and doctrines share this vector."""
        return [struct.unpack("<Ii", r) for r in self.vec(108, 8)]

    @property
    def unlocked_facilities(self):
        """Facility type ids this civ may build, from the [vftable, id] vector."""
        return [struct.unpack_from("<I", r, 4)[0] for r in self.vec(172, 8)]

    @property
    def stocks(self):
        """{resourceId: amount}, keyed as in RESOURCES."""
        return {struct.unpack_from("<I", r, 0)[0]: struct.unpack_from("<i", r, 4)[0]
                for r in self.vec(1128, 8)}

    # Both pointer forms of this object, for owner-link matching.
    @property
    def starts(self):    return (self.addr - 8, self.addr - 52)


class Design(Obj):
    """ShipDesign."""

    @staticmethod
    def _n(v):
        return None if v is None or v == -1 else v

    @property
    def design_name(self): return self.sso(8)
    @property
    def speed(self):       return self._n(self.f32(36))
    @property
    def cost(self):        return self._n(self.i32(44))
    @property
    def upkeep(self):      return self._n(self.i32(48))
    @property
    def units(self):       return self._n(self.i32(52))   # base hitpoints
    @property
    def hp(self):          return self._n(self.i32(56))   # effective, shield in
    @property
    def shield(self):      return self._n(self.i32(72))
    @property
    def space(self):       return self._n(self.i32(84))
    @property
    def cost_metal(self):  return self._n(self.i32(92))
    @property
    def cost_radio(self):  return self._n(self.i32(100))

    @property
    def stats_cached(self):

        return self.speed is not None

    # Alias; prefer stats_cached.
    computed = stats_cached

    @property
    def firepower(self):
        """(light, heavy, third): the UI's #/#/# display; uncomputed reads 0."""
        return tuple(self._n(self.i32(o)) or 0 for o in (60, 64, 68))

    def _parts(self, off):
        return [struct.unpack_from("<I", r, 4)[0] for r in self.vec(off, 8)]

    @property
    def chassis(self):  return self._parts(128)
    @property
    def scanners(self): return self._parts(152)
    @property
    def engines(self):  return self._parts(176)
    @property
    def weapons(self):  return self._parts(200)
    @property
    def modules(self):  return self._parts(224)

    # Role taxonomy: STRATEGY.md §2.4.
    @property
    def owner(self):
        """The civ this design belongs to: ShipDesign:260, a reference node.

        Every civ's designs are in memory, so build choices must filter on this.
        """
        return self.snap.civ_of(self.node_target(260))

    @property
    def is_colony(self): return 0 in self.modules
    @property
    def is_troop(self):  return 1 in self.modules
    @property
    def is_warship(self):
        """Armed if it has fitted weapons or positive firepower."""
        return bool(self.weapons) or max(self.firepower) > 0

    @property
    def role(self):
        if self.is_colony:  return "COLONY"
        if self.is_troop:   return "TROOP"
        if self.is_warship: return "WARSHIP"
        return "SCOUT"


class Ship(Obj):
    @property
    def pos(self):        return (self.f32(4), self.f32(8), self.f32(12))
    @property
    def order_type(self): return self.i32(52)
    @property
    def order_ptr(self):  return self.u32(48)
    @property
    def condition(self):  return self.f32(136)
    @property
    def owner(self):      return self.snap.civ_of(self.node_target(40))
    @property
    def design(self):     return self.snap.design_of(self.node_target(108))
    @property
    def orbiting(self):   return self.snap.planet_of(self.node_target(44))
    @property
    def role(self):
        d = self.design
        return d.role if d else "?"
    @property
    def idle(self):       return (self.order_type or 0) == 0

    @property
    def crew(self):
        """Crew aboard: 16-byte citizen records at Ship:124, job id 3."""
        return [struct.unpack_from("<I", r, 0)[0] for r in self.vec(124, 16)]

    @property
    def crewed(self):     return len(self.crew) > 0

    @property
    def crew_allocated(self):
        """Ship:124 already holds a buffer; only its spare capacity can be added to."""
        return is_ptr(self.u32(124))

    @property
    def crew_spare(self):
        """Records the crew buffer can still take without reallocating.

        A troop hull that has landed its troops keeps its capacity: landing
        walks `end` back and frees nothing.
        """
        end, cap = self.u32(128), self.u32(132)
        if not self.crew_allocated or end is None or cap is None or cap < end:
            return 0
        return (cap - end) // 16


def facility_map(snap, head):
    """{typeId: count} from a facility map's head node, wherever the map lives
    (a planet's Planet:204, or the copy inside a planetary scan report)."""
    if not is_ptr(head):
        return {}
    out, seen, stack = {}, set(), [head]
    while stack and len(seen) < 256:
        n = stack.pop()
        if not is_ptr(n) or n in seen:
            continue
        seen.add(n)
        blob = snap.read(n, 24)
        if not blob or len(blob) < 24:
            continue
        left, parent, right, vf, tid, cnt = struct.unpack_from("<IIIIII", blob, 0)
        if vf == FACILITY_VFTABLE:
            out[tid] = cnt
        stack.extend((left, parent, right))
    return out


class Planet(Obj):
    @property
    def pos(self):          return (self.f32(4), self.f32(8), self.f32(12))
    @property
    def planet_name(self):  return self.sso(52)
    @property
    def space(self):        return (self.u32(104) or 0) >> 16
    @property
    def resource(self):
        """(resourceId, base units per miner) of this planet's one deposit.

        The planet's resource object sits at Planet:400; its vector of 8-byte
        [resId, base] records runs Planet:412..416. Galaxy generation pushes
        exactly one record per planet.
        """
        recs = self.vec(412, 8)
        return struct.unpack_from("<Ii", recs[0]) if recs else (None, 0)
    @property
    def total_space(self):
        """Space after the owner's planet-space trait (38), rounded as the
        engine's space getter (0x004F1140) rounds it."""
        import research
        civ = self.owner
        pct = research.trait(civ, research.PLANET_SPACE_TRAIT) if civ else 0
        extra = self.space * pct / 100
        return self.space + (int(extra + 0.5) if extra >= 0 else int(extra))
    @property
    def max_pop(self):      return self.total_space // 10
    @property
    def food(self):         return self.i32(112)
    @property
    def food_cap(self):     return self.i32(116)
    @property
    def rates(self):
        """Per-unit output bytes at Planet:96: food/farmer, production/worker,
        science/scientist. Includes the homeworld customisation."""
        return (self.byte(96, 0), self.byte(96, 1), self.byte(96, 2))
    @property
    def food_rate(self):    return self.byte(96, 0)
    @property
    def build_progress(self): return self.i32(120)
    @property
    def selected_building(self): return self.i32(284)
    @property
    def building_now(self): return self.i32(344) == 1
    @property
    def recruitment(self):  return self.byte(100, 3)
    @property
    def colonised_turn(self): return self.i32(92)
    @property
    def owner(self):        return self.snap.civ_of(self.node_target(40))
    @property
    def colonised(self):    return self.owner is not None

    @property
    def population(self):
        """[jobId] per citizen: 16-byte records, job at +0."""
        return [struct.unpack_from("<I", r, 0)[0] for r in self.vec(144, 16)]

    @property
    def jobs(self):
        return collections.Counter(self.population)

    @property
    def military(self):
        """Stationed military unit count: 16-byte records at Planet:168."""
        return len(self.vec(168, 16))

    @property
    def facilities(self):
        """{typeId: count} walked out of the Planet:204 map. An empty map points
        all three head slots at itself."""
        return facility_map(self.snap, self.u32(204))

    @property
    def production(self):
        """Name of the class at Planet:296: the current production mode."""
        p = self.u32(296)
        if p == PILING_UP_WEALTH:
            return "PilingUpWealth"
        if not is_ptr(p):
            return None
        head = self.snap.rd32(p)
        return self.snap.class_at(head) if head else None


class Sun(Obj):
    @property
    def pos(self):        return (self.f32(4), self.f32(8), self.f32(12))
    @property
    def system_name(self): return self.sso(52)


class Fleet(Obj):
    """Fleet. A ship that joins a fleet stops existing as a Ship object; each
    member is a 44-byte record at Fleet:116, with its ShipDesign reference node
    at +4. Fields are read directly: the measured extent can stop short."""

    MEMBER = 44

    def _u32(self, off):
        raw = self.snap.read(self.addr + off, 4)
        return struct.unpack("<I", raw)[0] if raw and len(raw) == 4 else None

    def _target(self, node):
        if not is_ptr(node) or node == NULL_NODE:
            return None
        t = self.snap.rd32(node)
        return t if is_ptr(t) else None

    @property
    def pos(self):
        raw = self.snap.read(self.addr + 4, 12)
        return (struct.unpack("<fff", raw) if raw and len(raw) == 12
                else (None, None, None))

    @property
    def owner(self):
        return self.snap.civ_of(self._target(self._u32(40)))

    @property
    def member_designs(self):
        b, e = self._u32(116), self._u32(120)
        if not is_ptr(b) or e is None or e <= b or (e - b) % self.MEMBER:
            return []
        out = []
        for at in range(b, e, self.MEMBER):
            node = self.snap.rd32(at + 4)
            d = self.snap.design_of(self._target(node))
            if d is not None:
                out.append(d)
        return out


class Treaty(Obj):
    """A registered treaty, read whole from its allocation (`tag - 8`, 0x5C
    bytes) rather than through the scan's field window.

    Offsets below are from the allocation, as the engine's own code uses them
    (`0x55BD40`): the two party reference nodes, the kind, the status, and the
    demands and offers vectors of item pointers.
    """
    SIZE = 0x5C
    PARTY_A, PARTY_B = 0x0C, 0x10      # proposer, recipient
    KIND, STATUS = 0x14, 0x18
    DEMANDS, OFFERS = 0x38, 0x50       # [first, last) of item pointers
    KINDS = {0: "trade", 1: "war", 2: "cease-fire", 3: "peace",
             4: "alliance"}
    PENDING, BINDING, DECLINED = 0, 1, 2

    @property
    def alloc(self):
        return self.addr - 8

    def _raw(self):
        if not hasattr(self, "_bytes"):
            self._bytes = self.snap.read(self.alloc, self.SIZE) or b""
        return self._bytes

    def _u32(self, off):
        b = self._raw()
        return struct.unpack_from("<I", b, off)[0] if len(b) >= off + 4 \
            else None

    def _party(self, off):
        node = self._u32(off)
        if not is_ptr(node) or node == NULL_NODE:
            return None
        return self.snap.civ_of(self.snap.rd32(node))

    @property
    def proposer(self):  return self._party(self.PARTY_A)

    @property
    def recipient(self): return self._party(self.PARTY_B)

    @property
    def kind(self):      return self._u32(self.KIND)

    @property
    def status(self):    return self._u32(self.STATUS)

    def _items(self, off):
        first, last = self._u32(off), self._u32(off + 4)
        if not is_ptr(first) or last is None or last < first \
                or (last - first) % 4 or last - first > 4096:
            return []
        data = self.snap.read(first, last - first) or b""
        out = []
        for i in range(0, len(data), 4):
            item = struct.unpack_from("<I", data, i)[0]
            vft = self.snap.rd32(item) if is_ptr(item) else None
            out.append(self.snap.class_at(vft) if vft else None)
        return out

    @property
    def demands(self):
        """Class names of what the recipient gives, None where unnamed."""
        return self._items(self.DEMANDS)

    @property
    def offers(self):
        """Class names of what the proposer gives."""
        return self._items(self.OFFERS)


WRAPPERS = {"Owner": Civ, "Planet": Planet, "Ship": Ship,
            "ShipDesign": Design, "Sun": Sun, "Fleet": Fleet,
            "Treaty": Treaty}


def resolve_civ(snap, name=None, quiet=False):
    """The civ a tool should act for, or None with a printed reason.

    An explicit --civ must exist; with none, the local player is used.
    `quiet` suppresses the error for callers polling a client that is still
    starting.
    """
    try:
        return snap.our_civ(name)
    except LookupError as e:
        if not quiet:
            print(f"error: {e}")
        return None


def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


class Snapshot:
    """One scan of the game. Construct, then read; nothing refreshes itself."""

    def __init__(self, state=None):
        self.state = state or ev.ViewerState()
        if self.state.handle is None and not self.state.connect():
            raise RuntimeError("CosmicSupremacy is not running")
        self.h = self.state.handle
        self.refresh()

    def read(self, addr, n):
        return ev.read_bytes(self.h, addr, n)

    def rd32(self, addr):
        b = self.read(addr, 4)
        return struct.unpack("<I", b)[0] if b and len(b) == 4 else None

    def class_at(self, vftable):
        return ev.resolve_class_name(self.h, vftable, self.state.rtti_cache)

    def refresh(self, full=False):
        self.state.scan(full=full)
        self.turn = self.rd32(TURN_COUNTER)
        by = collections.defaultdict(list)
        for raw in self.state.objects:
            # Objects inside the module image are static templates.
            if raw["static"]:
                continue
            cls = WRAPPERS.get(raw["type"])
            if cls:
                by[raw["type"]].append(cls(self, raw))
        self.civs    = by["Owner"]
        self.planets = by["Planet"]
        self.ships   = by["Ship"]
        self.designs = by["ShipDesign"]
        self.suns    = by["Sun"]
        self.fleets  = by["Fleet"]
        self.treaties = by["Treaty"]

        # Allocation start -> entity, for every pointer form a node may carry.
        self._civ_by_start = {}
        for c in self.civs:
            for s in c.starts:
                self._civ_by_start[s] = c
        self._design_by_start = {}
        for d in self.designs:
            self._design_by_start[d.addr - 8]  = d
            self._design_by_start[d.addr - 12] = d
        self._planet_by_start = {p.addr - 8: p for p in self.planets}

    def civ_of(self, start):    return self._civ_by_start.get(start)
    def design_of(self, start): return self._design_by_start.get(start)
    def planet_of(self, start): return self._planet_by_start.get(start)

    def civ(self, name):
        """A civ by the name at Owner:-44."""
        return next((c for c in self.civs if c.civ_name == name), None)

    def local_civ(self):
        """The human player's civ, from the .data local-player node.

        The civ name is editable during customisation; this pointer is stable.
        """
        node = self.rd32(LOCAL_PLAYER)
        if not is_ptr(node) or node == NULL_NODE:
            return None
        return self.civ_of(self.rd32(node))

    def our_civ(self, name=None):
        """The civ a tool should act for: the named one, else the local player."""
        if name:
            c = self.civ(name)
            if c is None:
                raise LookupError(f"no civ named {name!r}; saw "
                                  f"{[x.civ_name for x in self.civs]}")
            return c
        c = self.local_civ()
        if c is None:
            raise LookupError(f"could not resolve the local player from "
                              f"0x{LOCAL_PLAYER:08X}; pass --civ explicitly")
        return c

    def owned_planets(self, civ):
        return [p for p in self.planets if p.owner is civ]

    def owned_ships(self, civ):
        return [s for s in self.ships if s.owner is civ]

    def unowned_planets(self):
        return [p for p in self.planets if p.owner is None]

    def nearest_sun(self, planet):
        """(Sun, distance), or (None, None) when no position is readable.

        An object allocated during the scan can read with blank fields.
        """
        suns = [x for x in self.suns if None not in x.pos]
        if not suns or None in planet.pos:
            return None, None
        s = min(suns, key=lambda x: dist(planet.pos, x.pos))
        return s, dist(planet.pos, s.pos)

    def systems(self):
        """{Sun: [Planet]} by nearest sun, a heuristic; see system_report()."""
        groups = collections.defaultdict(list)
        for p in self.planets:
            s, _ = self.nearest_sun(p)
            if s is not None:
                groups[s].append(p)
        return groups

    def system_report(self):
        """Numbers that test the nearest-sun grouping: orbit radii vs sun gaps."""
        groups = self.systems()
        sizes  = sorted(len(v) for v in groups.values())
        radii  = [dist(p.pos, s.pos) for s, ps in groups.items() for p in ps]
        gaps = []
        for s in self.suns:
            others = [dist(s.pos, o.pos) for o in self.suns if o is not s]
            if others:
                gaps.append(min(others))
        return {
            "suns": len(self.suns),
            "planets": len(self.planets),
            "grouped_suns": len(groups),
            "planets_per_system_min_med_max": (
                sizes[0], sizes[len(sizes) // 2], sizes[-1]) if sizes else None,
            "max_orbit_radius": max(radii) if radii else None,
            "min_sun_separation": min(gaps) if gaps else None,
        }
