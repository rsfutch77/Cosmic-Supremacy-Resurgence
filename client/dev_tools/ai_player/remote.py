"""
remote.py: Call the game's own functions in its own process.

Runs short x86 stubs in the game via CreateRemoteThread, so any calling
convention works, including __thiscall. Argument counts come from each
function's `ret N`. Each stub runs on a fresh page and returns EAX as the
thread exit code. A wrong address or argument count crashes the client.

Addresses (CosmicSupremacy_Resurgence.exe, image base 0x00400000):
  0x0065165A  operator new(size_t), __cdecl, one arg, ret 0
  0x004E8420  order-object constructor, __thiscall, six stack args, ret 0x18
              (this, origin*, target*, Owner*, float, int, ptr). Origin and
              target are allocation starts (EJBO tag - 8); Owner is its tag-52
              primary form.
  vftable+0x30 on a ship returns the float for argument 4; no stack args.
"""
import ctypes
import struct
from ctypes import wintypes

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_ALL_ACCESS = 0x1F0FFF
MEM_COMMIT_RESERVE = 0x3000
MEM_RELEASE        = 0x8000
PAGE_EXEC_RW       = 0x40
PAGE_READWRITE     = 0x04
INFINITE           = 0xFFFFFFFF

OPERATOR_NEW = 0x0065165A
OPERATOR_DELETE = 0x00651689    # __cdecl(void*), frees what OPERATOR_NEW returned
SELL_FACILITY = 0x004F8580      # PlanetProperties::SellFacility
HURRY_PRODUCTION = 0x004EFFF0   # PlanetProperties::HurryProduction
SHIPCOMMAND_CTOR = 0x004E9BA0   # __thiscall(int orderType, EJBO* target), ret 8
GET_RELATION_CODE = 0x00534D90  # __thiscall(Owner* other) on Owner:248, ret 4
FIRST_CONTACT     = 0x00534F90  # __thiscall(Owner* other); creates the record
RELATION_FIND     = 0x00534340  # __thiscall(Owner* other) -> record pointer
REPUTATION_ADD    = 0x00534D50  # __thiscall(Owner* other, short delta), ret 8
RELATION_CODE_OFF = 4           # within the record Find returns
OWNER_RELATIONS = 248           # Owner:248, the diplomacy container
OWNER_PRIMARY_FROM_TAG = -52    # Owner allocation starts at tag - 52
SHIP_SETCOMMAND  = 0x004D9DC0   # __thiscall(ShipCommand*, bool), ret 8
# +0 type, +4 target node, +8/+9 two bytes, +0xA word, +0xC float, +0x10 byte.
# The ctor writes +0x10, so 16 bytes overflowed the block by one.
SHIPCOMMAND_SIZE = 0x14
SHIP_ALLOC_FROM_TAG = -8        # Ship:N == ship_allocation + (N + 8)
HURRY_COST       = 0x00555660   # __cdecl(PlanetProperties*) -> cost, or -1
PRODUCTION_DONE  = 0x004F0260   # __thiscall(PP) -> production accumulated
PP_TOTAL_SLOT    = 0x74         # PP vftable slot -> total production needed
HURRY_MIN_FRACTION = 0.5        # [0x00750360]; below this the engine refuses
PLANET_PROPERTIES = 88          # PlanetProperties lives at planet_tag + 88
OFFLINE_FLAG = 0x0086F1A0       # the local-apply path runs only when this byte is set

# The resource market. Buy and sell are __thiscall(int index, int qty), ret 8,
# on the civ's resource object at Owner tag + 1116 (the UI passes
# Owner primary + 0x490, at 0x0057601D), whose +0xC is the Owner:1128 stock
# vector and +0x38 the Owner primary. Neither checks qty > 0 or the index, and
# neither returns anything usable: diff cash or stock. The price is shared by
# every civ. A wrong `this` reads a null owner and kills the client in GetTrait.
MARKET_THIS  = 1116
MARKET_OWNER_BACKPTR = 0x38
MARKET_BUY   = 0x005125D0
MARKET_SELL  = 0x00512560
# Quotes, __thiscall(int qty, Owner* primary), ret 8, on the stock record
# (*Owner:1128 + 8 * index); the total price for qty units, trait 42 applied.
QUOTE_BUY    = 0x00512090
QUOTE_SELL   = 0x00511EF0
DESIGN_RESOURCE_COST = 0x00548990   # __thiscall(int resId), ret 4, on tag + 4
# PlanetProperties::SetProduction, __thiscall(Production* item, bool resetOnFail)
# on planet tag + 88, ret 8, al = accepted. The ONLY place a ship's resource
# cost is checked and taken (0x00512E80), and the place it is refunded when
# production changes away from a ship. Every production change goes through
# it: a raw Planet:296 write skips the charge, and a later engine call then
# refunds a charge that was never made.
SET_PRODUCTION = 0x004F8290
# Scans. Held scans are a std::map<type, count> on the Owner (head Owner:64,
# size Owner:68, which counts types ever held, not scans). The getter is
# __thiscall(int type) on the Owner primary, ret 4. UseScans is
# __cdecl(Vec* out, Vec* targets, Owner* primary, int type): it builds `out`
# itself, makes one report per target group (Owner:320), and takes one scan
# from the inventory per report. Targets are allocation starts (tag - 8).
SCAN_COUNT = 0x0053B8F0
USE_SCANS  = 0x0054E840
SCAN_VEC_SIZE = 0x18              # proxy, ..., first +0xC, last +0x10, end +0x14
# The scan button's own routine, __cdecl(Vec* targets, int type), as the local
# player. Offline it runs UseScans, posts the news and runs the sight pass.
DO_SCAN    = 0x00576D40

# Declaring war the way the declare-war button does (0x00442A70): a Treaty
# proposal of kind 1, applied by the engine. The apply copies it into a
# registered Treaty, makes first contact and writes War into both relation
# records.
TREATY_SIZE      = 0x5C
TREATY_CTOR      = 0x00559A60   # __thiscall(), the default constructor
TREATY_SET_KIND  = 0x0055AD90   # __thiscall(int kind), ret 4; 1 declares war
TREATY_APPLY     = 0x0055C3E0   # __thiscall(), returns the registered Treaty
TREATY_DTOR      = 0x00559B00   # __thiscall(); the proposal is destroyed after apply
TREATY_PARTY_1   = 0x0C         # reference node, the declaring civ
TREATY_PARTY_2   = 0x10         # reference node, the other civ
TREATY_KIND_WAR  = 1
REF_NODE_FOR_ID  = 0x00537BF0   # __cdecl(int objectId) -> reference node
# Answering a treaty the way the treaty screen's response routine 0x0056F470
# does offline, with the answering civ named rather than taken as the local
# player, so the Single Player opponent answers as itself.
TREATY_ACCEPT    = 0x0055BD40   # __thiscall(Owner* actor, bool* flag), ret 8; 0 accepted
TREATY_DECLINE   = 0x00558590   # __thiscall(); status 2
OWNER_TREATY_SEEN = 0x19A       # byte on the other party's Owner, set after either
# Build-up protection, as checked by the declare-war validator 0x004BDE50.
GET_GAME_OPTION  = 0x004D4320   # __cdecl(int index) -> option record
TURNS_PLAYED     = 0x0052AC40   # __cdecl(int turn, Owner* primary) -> turns
PROTECT_OPTION   = 4            # option record whose byte at +0x30 enables it
PROTECT_FLAG_OFF = 0x30
PROTECT_TURNS    = 0x0076F378   # int, turns a new player is protected for
TURN_COUNTER     = 0x008578E8
ORDER_CTOR   = 0x004E8420
ORDER_SIZE   = 0x60

# A citizen and a stationed military unit are the same 16-byte record in two
# vectors. Drafting sets the job id to 3; PlanetProperties::CommitPopulation
# migrates every job-3 record across.
CHANGE_CITIZEN_JOBS = 0x00574180  # __cdecl(Planet* alloc, container* indices,
                                  #         int newJobId, bool bFromMilitaryList)
GET_DRAFT_COST      = 0x00516060  # __thiscall(int count), ret 4
GET_TRAIT           = 0x00516180  # __thiscall(int traitId), ret 4, same `this`
DRAFT_COST_THIS     = 728         # ECX = Owner_primary + 0x30c == civ_tag + 728
DRAFT_JOB           = 3           # job id 3 is crew/military
CONTAINER_VECTOR    = 12          # a container holds its vector 12 bytes in
DRAFT_FREE_BELOW    = 0x0080AA00  # content version; below 150 drafting is free
PLANET_ALLOC_FROM_TAG = -8        # Planet allocation starts at tag - 8

DESIGN_SIZE = 0x118           # 280 bytes
DESIGN_CTOR = 0x00546EC0      # __thiscall, no stack arguments

DESIGN_STREAM_CTOR = 0x005470A0

# A civ's designs are a vector of reference nodes, begin at Owner:84. The vector
# object starts 12 bytes before that, which is what push_back takes as ECX.
REFERENCE_NODE_FOR = 0x00537BF0  # __cdecl(int objectId) -> node, inserts on miss
VECTOR_PUSH_BACK   = 0x00442D40  # __thiscall(const T&), ret 4, 4-byte elements
OWNER_DESIGNS      = 84 - CONTAINER_VECTOR

# ShipDesignData lives at EJBO tag + 4. Derived stats are lazy caches reset
# to -1 when parts change; each getter computes, caches and returns.
DESIGN_DATA_OFFSET  = 4        # from the EJBO tag
DESIGN_SPEED_GETTER = 0x005480A0   # __thiscall, no args, returns in st(0)
DESIGN_MINCREW_GETTER = 0x005490E0 # __thiscall, no args, returns in eax
# Firepower pools: 1 and 2 are anti-ship, 3 counts toward planetary defence.
DESIGN_FP_GETTERS = (0x00548CC0, 0x00548E20, 0x00548F80)

# A constructed ShipDesign shows these at its allocation start.
DESIGN_VFTABLE_1 = 0x00771DF8   # at block + 0
DESIGN_VFTABLE_2 = 0x00771DF0   # at block + 4
EJBO_TAG         = 0x4F424A45   # 'EJBO' at block + 12

kernel32.VirtualAllocEx.restype  = ctypes.c_void_p
kernel32.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                    ctypes.c_size_t, wintypes.DWORD,
                                    wintypes.DWORD]
kernel32.VirtualFreeEx.argtypes  = [wintypes.HANDLE, ctypes.c_void_p,
                                    ctypes.c_size_t, wintypes.DWORD]
kernel32.CreateRemoteThread.restype  = wintypes.HANDLE
kernel32.CreateRemoteThread.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.c_void_p,
                                        ctypes.c_void_p, wintypes.DWORD,
                                        ctypes.c_void_p]
kernel32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                        ctypes.c_void_p, ctypes.c_size_t,
                                        ctypes.POINTER(ctypes.c_size_t)]


class RemoteCallError(Exception):
    pass


class RemoteThreadStuck(RemoteCallError):
    """A remote thread did not finish in time. Its stub page must be leaked."""


def push_imm(v):     return b"\x68" + struct.pack("<I", v & 0xFFFFFFFF)
def mov_ecx_imm(v):  return b"\xB9" + struct.pack("<I", v & 0xFFFFFFFF)
def mov_eax_imm(v):  return b"\xB8" + struct.pack("<I", v & 0xFFFFFFFF)
CALL_EAX   = b"\xFF\xD0"
MOVZX_EAX_AL = b"\x0F\xB6\xC0"   # movzx eax, al
RET_4      = b"\xC2\x04\x00"
PUSH_ECX   = b"\x51"
FSTP_ESP   = b"\xD9\x1C\x24"      # fstp dword ptr [esp]
POP_EAX    = b"\x58"
SUB_ESP_4  = b"\x83\xEC\x04"
ADD_ESP_4  = b"\x83\xC4\x04"      # __cdecl callees leave their args to us
ADD_ESP_8  = b"\x83\xC4\x08"      # two of them
ADD_ESP_16 = b"\x83\xC4\x10"      # four of them


class Remote:
    """A privileged handle to the game plus the ability to run stubs in it."""
    def __init__(self, pid, log=print):
        self.pid = pid
        self.log = log
        self._design_cache = {}
        self._pass_cache = {}
        self.cache_hits = 0
        self.cache_misses = 0
        # Stub pages left allocated because a remote thread may still run them.
        self.leaked_pages = []
        self.h = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, pid)
        if not self.h:
            raise RemoteCallError(
                f"OpenProcess(PROCESS_ALL_ACCESS) failed on pid {pid} "
                f"(error {ctypes.get_last_error()}). CreateRemoteThread needs "
                f"more rights than the viewer's read/write handle.")
        self._selftest()

    def _selftest(self):
        """Prove the remote-call machinery works."""
        probe = 0x5EE1F00D
        code = mov_eax_imm(probe) + RET_4
        got = self.run_stub(code, "self-test")
        if got != probe:
            raise RemoteCallError(
                f"remote-call self-test failed: expected 0x{probe:08X}, got "
                f"{got!r}. Engine calls do not work in this process, so every "
                f"rule that needs one would fail silently; refusing to start "
                f"rather than play a hollow game.")

    def begin_pass(self):
        """Drop everything that is only true of the turn just gone."""
        self._pass_cache.clear()

    def invalidate(self, *keys):
        """Forget specific cached facts after we change the thing they describe."""
        for k in keys:
            self._pass_cache.pop(k, None)

    def _cached(self, store, key, compute):
        if key in store:
            self.cache_hits += 1
            return store[key]
        self.cache_misses += 1
        value = compute()
        # A failed call returns None and is not cached.
        if value is not None:
            store[key] = value
        return value

    def cache_summary(self):
        total = self.cache_hits + self.cache_misses
        if not total:
            return "no engine calls"
        return (f"{self.cache_hits}/{total} engine call(s) served from cache "
                f"({100 * self.cache_hits // total}%)")

    def close(self):
        if self.leaked_pages:
            self.log(f"  [stub] {len(self.leaked_pages)} page(s) left allocated "
                     f"in the client "
                     f"({', '.join(f'0x{p:08X}' for p in self.leaked_pages)}). "
                     f"A stuck remote thread was in each, so freeing them would "
                     f"crash it; they go when the client exits.")
        if self.h:
            kernel32.CloseHandle(self.h)
            self.h = None

    def alloc(self, size, exec_=False):
        p = kernel32.VirtualAllocEx(self.h, None, size, MEM_COMMIT_RESERVE,
                                    PAGE_EXEC_RW if exec_ else PAGE_READWRITE)
        if not p:
            raise RemoteCallError(f"VirtualAllocEx({size}) failed "
                                  f"(error {ctypes.get_last_error()})")
        return int(p)

    def free(self, addr):
        kernel32.VirtualFreeEx(self.h, ctypes.c_void_p(addr), 0, MEM_RELEASE)

    def write(self, addr, data):
        n = ctypes.c_size_t()
        buf = (ctypes.c_char * len(data))(*data)
        if not kernel32.WriteProcessMemory(self.h, ctypes.c_void_p(addr), buf,
                                           len(data), ctypes.byref(n)):
            raise RemoteCallError(f"WriteProcessMemory(0x{addr:08X}) failed "
                                  f"(error {ctypes.get_last_error()})")
        return n.value

    def _run(self, start, param, timeout_ms=15000):
        """Start a thread at `start` and return its exit code (EAX)."""
        th = kernel32.CreateRemoteThread(self.h, None, 0,
                                         ctypes.c_void_p(start),
                                         ctypes.c_void_p(param), 0, None)
        if not th:
            raise RemoteCallError(f"CreateRemoteThread(0x{start:08X}) failed "
                                  f"(error {ctypes.get_last_error()})")
        try:
            if kernel32.WaitForSingleObject(th, timeout_ms) != 0:
                raise RemoteThreadStuck(
                    f"remote thread at 0x{start:08X} did not finish within "
                    f"{timeout_ms}ms")
            code = wintypes.DWORD()
            kernel32.GetExitCodeThread(th, ctypes.byref(code))
            return code.value
        finally:
            kernel32.CloseHandle(th)

    def run_stub(self, code, what=""):
        """Run a self-contained stub. Returns EAX at its `ret`."""
        page = self.alloc(max(len(code), 64), exec_=True)
        try:
            self.write(page, code)
            self.log(f"  [stub] 0x{page:08X} {len(code)}B  {what}")
            result = self._run(page, 0)
        except RemoteThreadStuck:
            self.leaked_pages.append(page)
            self.log(f"  [stub] LEAKING page 0x{page:08X}: a thread is still "
                     f"executing it and freeing it would crash the client")
            raise
        except BaseException:
            self.free(page)      # no thread was ever started; safe to reclaim
            raise
        self.free(page)
        return result

    def operator_new(self, size=ORDER_SIZE):
        """Allocate from the engine's heap, so the engine may free it.

        __cdecl with one argument, the shape CreateRemoteThread passes, so no
        stub is needed.
        """
        p = self._run(OPERATOR_NEW, size)
        if not p:
            raise RemoteCallError("operator new returned NULL")
        self.log(f"  [new] {size} bytes at 0x{p:08X} (engine heap)")
        return p

    def ship_speed_float(self, ship_alloc):
        """Call the ship's vftable[0x30] getter and return its float bits."""
        code = (mov_ecx_imm(ship_alloc) +
                b"\x8B\x01" +              # mov eax, [ecx]        vftable
                b"\x8B\x40\x30" +          # mov eax, [eax+0x30]
                CALL_EAX +                 # float returned in ST0
                SUB_ESP_4 + FSTP_ESP + POP_EAX +
                RET_4)
        return self.run_stub(code, "ship vftable[0x30] getter")

    def construct_design(self, block):
        """Default-construct a ShipDesign, leaving its five part vectors empty."""
        code = (mov_ecx_imm(block) +
                mov_eax_imm(DESIGN_CTOR) +
                CALL_EAX +
                RET_4)
        return self.run_stub(code, f"ShipDesign default ctor -> 0x{block:08X}")

    def register_design(self, design_id, civ_tag):
        """Append a design to a civ's design list, the way the engine does.

        The Owner initialiser at 0x00546430 registers a civ's default design
        with these two calls. Both allocate through the engine, so the vector
        can reallocate itself. Returns the design's reference node.
        """
        code = (push_imm(design_id) +
                mov_eax_imm(REFERENCE_NODE_FOR) +
                CALL_EAX +
                ADD_ESP_4 +
                b"\x50" +                  # push eax      the node, as the T
                b"\x54" +                  # push esp      and a const T& to it
                mov_ecx_imm(civ_tag + OWNER_DESIGNS) +
                mov_eax_imm(VECTOR_PUSH_BACK) +
                CALL_EAX +
                POP_EAX +                  # the node again, as the result
                RET_4)
        return self.run_stub(code, f"register design #{design_id} with civ "
                                   f"0x{civ_tag:08X}")

    def verify_design(self, block):
        """Check that a block really is a constructed ShipDesign."""
        raw = self.read(block, 16)
        if not raw or len(raw) < 16:
            return False, "block is unreadable"
        v1, v2, oid, tag = struct.unpack("<IIII", raw)
        problems = []
        if v1 != DESIGN_VFTABLE_1:
            problems.append(f"+0 vftable 0x{v1:08X} != 0x{DESIGN_VFTABLE_1:08X}")
        if v2 != DESIGN_VFTABLE_2:
            problems.append(f"+4 vftable 0x{v2:08X} != 0x{DESIGN_VFTABLE_2:08X}")
        if tag != EJBO_TAG:
            problems.append(f"+12 tag 0x{tag:08X} is not 'EJBO'")
        if problems:
            return False, "; ".join(problems)
        return True, f"ShipDesign #{oid}, EJBO-tagged"

    def read(self, addr, size):
        buf = (ctypes.c_char * size)()
        n = ctypes.c_size_t()
        if not kernel32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf,
                                          size, ctypes.byref(n)):
            return None
        return bytes(buf[:n.value])

    def design_speed(self, design_tag):
        """Call the engine's speed getter for a design; returns the float bits."""
        def call():
            code = (mov_ecx_imm(design_tag + DESIGN_DATA_OFFSET) +
                    mov_eax_imm(DESIGN_SPEED_GETTER) +
                    CALL_EAX +
                    SUB_ESP_4 + FSTP_ESP + POP_EAX +
                    RET_4)
            return self.run_stub(code, f"design speed getter on 0x{design_tag:08X}")
        return self._cached(self._design_cache, ("speed", design_tag), call)

    def hurry_production(self, planet_tag):
        """Spend cash to finish this planet's current production immediately."""
        code = (mov_ecx_imm(planet_tag + PLANET_PROPERTIES) +
                mov_eax_imm(HURRY_PRODUCTION) +
                CALL_EAX +
                RET_4)
        return self.run_stub(code, f"HurryProduction on 0x{planet_tag:08X}")

    def hurry_cost(self, planet_tag):
        """4 x (total production needed - progress); -1 when not hurryable."""
        def call():
            code = (push_imm(planet_tag + PLANET_PROPERTIES) +
                    mov_eax_imm(HURRY_COST) +
                    CALL_EAX +
                    ADD_ESP_4 +
                    RET_4)
            v = self.run_stub(code, f"hurry cost on 0x{planet_tag:08X}")
            return None if v is None else struct.unpack("<i", struct.pack("<I", v))[0]
        return self._cached(self._pass_cache, ("hurry_cost", planet_tag), call)

    def production_total(self, planet_tag, vftable_slot_addr):
        """PP vftable[0x74]: the production this build needs in total."""
        def call():
            code = (mov_ecx_imm(planet_tag + PLANET_PROPERTIES) +
                    mov_eax_imm(vftable_slot_addr) +
                    CALL_EAX +
                    RET_4)
            return self.run_stub(code, f"production total on 0x{planet_tag:08X}")
        return self._cached(self._pass_cache,
                            ("prod_total", planet_tag, vftable_slot_addr), call)

    def production_done(self, planet_tag):
        def call():
            code = (mov_ecx_imm(planet_tag + PLANET_PROPERTIES) +
                    mov_eax_imm(PRODUCTION_DONE) +
                    CALL_EAX +
                    RET_4)
            return self.run_stub(code, f"production done on 0x{planet_tag:08X}")
        return self._cached(self._pass_cache, ("prod_done", planet_tag), call)

    def make_ship_command(self, block, order_type, target_alloc):
        """Run the engine's ShipCommand constructor on a block we hand it."""
        code = (push_imm(target_alloc) +
                push_imm(order_type) +
                mov_ecx_imm(block) +
                mov_eax_imm(SHIPCOMMAND_CTOR) +
                CALL_EAX +
                RET_4)
        return self.run_stub(
            code, f"ShipCommand({order_type}, 0x{target_alloc:08X}) "
                  f"-> 0x{block:08X}")

    def ship_set_command(self, ship_tag, cmd_block):
        """Ship::SetCommand: writes Ship:52/56/60/61 from the ShipCommand.

        ECX is the ship's allocation start (tag - 8). The second argument is a
        bool that, when set, also writes Ship:76 = 1. The player-order path
        (0x0056EBC0) passes 1 and engine-internal callers pass 0; 0 is used
        here (STRATEGY.md §4.4). Pushing only the ShipCommand let `ret 8` pop
        the thread's return address, so the stub returned to lpParameter (0)
        and the client died.
        """
        code = (push_imm(0) +
                push_imm(cmd_block) +
                mov_ecx_imm(ship_tag + SHIP_ALLOC_FROM_TAG) +
                mov_eax_imm(SHIP_SETCOMMAND) +
                CALL_EAX +
                RET_4)
        return self.run_stub(code, f"Ship::SetCommand on 0x{ship_tag:08X}")

    def relation_code(self, civ_tag, other_tag):
        """The diplomacy relation code between two civs, via the engine.

        0 Neutral (also when there is no record), 1 War, 2 Cease-Fire, 3 Peace,
        4 Alliance.
        """
        code = (push_imm(other_tag + OWNER_PRIMARY_FROM_TAG) +
                mov_ecx_imm(civ_tag + OWNER_RELATIONS) +
                mov_eax_imm(GET_RELATION_CODE) +
                CALL_EAX +
                RET_4)
        return self.run_stub(code, f"relation code vs 0x{other_tag:08X}")

    def design_firepower(self, design_tag):
        """(light, heavy, third) via the engine's getters, warming the cache.

        ShipDesign:60/64/68 read -1 until a getter computes them.
        """
        def call():
            out = []
            for fn in DESIGN_FP_GETTERS:
                v = self.run_stub(
                    mov_ecx_imm(design_tag + DESIGN_DATA_OFFSET) +
                    mov_eax_imm(fn) + CALL_EAX + RET_4,
                    f"firepower getter 0x{fn:08X}")
                out.append(0 if v is None else struct.unpack("<i",
                           struct.pack("<I", v))[0])
            return tuple(out)
        # Three remote threads per call, for a value that changes only on refit.
        return self._cached(self._design_cache, ("firepower", design_tag), call)

    def first_contact(self, civ_tag, other_tag):
        """Create the relation record between two civs if it does not exist.

        Safe to call unconditionally. The engine picks the initial code
        (Neutral when GetGameOption(2) reads 0).
        """
        code = (push_imm(other_tag + OWNER_PRIMARY_FROM_TAG) +
                mov_ecx_imm(civ_tag + OWNER_RELATIONS) +
                mov_eax_imm(FIRST_CONTACT) + CALL_EAX + RET_4)
        return self.run_stub(code, f"first contact 0x{civ_tag:08X} <-> "
                                   f"0x{other_tag:08X}")

    def relation_record(self, civ_tag, other_tag):
        """Pointer to the relation record, or None. Code lives at +4."""
        code = (push_imm(other_tag + OWNER_PRIMARY_FROM_TAG) +
                mov_ecx_imm(civ_tag + OWNER_RELATIONS) +
                mov_eax_imm(RELATION_FIND) + CALL_EAX + RET_4)
        p = self.run_stub(code, f"find relation record vs 0x{other_tag:08X}")
        return p if p and 0x10000 < p < 0x7FFF0000 else None

    def add_reputation(self, civ_tag, other_tag, delta):
        """Add to the standing score at record +0x10, clamped above at 100 only."""
        code = (push_imm(delta & 0xFFFFFFFF) +
                push_imm(other_tag + OWNER_PRIMARY_FROM_TAG) +
                mov_ecx_imm(civ_tag + OWNER_RELATIONS) +
                mov_eax_imm(REPUTATION_ADD) + CALL_EAX + RET_4)
        return self.run_stub(code, f"reputation {delta:+d} vs 0x{other_tag:08X}")

    def declare_war(self, civ_tag, civ_id, other_tag, other_id):
        """Declare war from `civ` on `other` through the engine's own path.

        Returns the registered Treaty. The proposal is an engine-heap copy
        that is destroyed and freed once applied, as the UI's stack one is.
        """
        block = self.operator_new(TREATY_SIZE)
        self.run_stub(mov_ecx_imm(block) + mov_eax_imm(TREATY_CTOR) +
                      CALL_EAX + RET_4, "Treaty ctor")
        for off, oid in ((TREATY_PARTY_1, civ_id), (TREATY_PARTY_2, other_id)):
            node = self.run_stub(push_imm(oid) + mov_eax_imm(REF_NODE_FOR_ID) +
                                 CALL_EAX + ADD_ESP_4 + RET_4,
                                 f"reference node for object {oid}")
            if not node:
                raise RemoteCallError(f"no reference node for object {oid}")
            self.write(block + off, struct.pack("<I", node))
        self.run_stub(push_imm(TREATY_KIND_WAR) + mov_ecx_imm(block) +
                      mov_eax_imm(TREATY_SET_KIND) + CALL_EAX + RET_4,
                      "Treaty kind -> declaration of war")
        treaty = self.run_stub(mov_ecx_imm(block) + mov_eax_imm(TREATY_APPLY) +
                               CALL_EAX + RET_4, "apply the war treaty")
        self.run_stub(mov_ecx_imm(block) + mov_eax_imm(TREATY_DTOR) +
                      CALL_EAX + RET_4, "Treaty dtor on the proposal")
        self.run_stub(push_imm(block) + mov_eax_imm(OPERATOR_DELETE) +
                      CALL_EAX + ADD_ESP_4 + RET_4, "free the proposal")
        if not treaty:
            raise RemoteCallError("the treaty apply returned NULL")
        return treaty

    def accept_treaty(self, treaty_alloc, civ_tag, other_tag):
        """Accept a pending treaty as `civ`. Returns the engine's answer, 0
        when it accepted; otherwise the terms or a party's means failed and
        nothing changed."""
        flag = self.operator_new(4)
        try:
            self.write(flag, b"\x00\x00\x00\x00")
            got = self.run_stub(
                push_imm(flag) + push_imm(civ_tag + OWNER_PRIMARY_FROM_TAG) +
                mov_ecx_imm(treaty_alloc) + mov_eax_imm(TREATY_ACCEPT) +
                CALL_EAX + RET_4, f"accept treaty 0x{treaty_alloc:08X}")
        finally:
            self.run_stub(push_imm(flag) + mov_eax_imm(OPERATOR_DELETE) +
                          CALL_EAX + ADD_ESP_4 + RET_4, "free the flag")
        # The response routine marks the other party whatever the answer.
        self.write(other_tag + OWNER_PRIMARY_FROM_TAG + OWNER_TREATY_SEEN,
                   b"\x01")
        return got

    def decline_treaty(self, treaty_alloc, other_tag):
        """Decline a pending treaty, as the response routine does."""
        self.run_stub(mov_ecx_imm(treaty_alloc) + mov_eax_imm(TREATY_DECLINE) +
                      CALL_EAX + RET_4, f"decline treaty 0x{treaty_alloc:08X}")
        self.write(other_tag + OWNER_PRIMARY_FROM_TAG + OWNER_TREATY_SEEN,
                   b"\x01")

    def war_protection(self, other_tag):
        """(protected, turns played, turns protected) for a war on `other`.

        The declare-war validator refuses while build-up protection is on and
        the target has played fewer than PROTECT_TURNS turns.
        """
        opt = self.run_stub(push_imm(PROTECT_OPTION) +
                            mov_eax_imm(GET_GAME_OPTION) + CALL_EAX +
                            ADD_ESP_4 + RET_4, "game option 4")
        raw = self.read(opt + PROTECT_FLAG_OFF, 1) if opt else None
        need_raw = self.read(PROTECT_TURNS, 4)
        need = struct.unpack("<i", need_raw)[0] if need_raw else 0
        if not raw or raw[0] == 0:
            return False, None, need
        turn = struct.unpack("<I", self.read(TURN_COUNTER, 4))[0]
        played = self.run_stub(push_imm(other_tag + OWNER_PRIMARY_FROM_TAG) +
                               push_imm(turn) + mov_eax_imm(TURNS_PLAYED) +
                               CALL_EAX + ADD_ESP_8 + RET_4,
                               "turns the target has played")
        played = struct.unpack("<i", struct.pack("<I", played or 0))[0]
        return played < need, played, need

    def design_resource_cost(self, design_tag, res_id):
        """ShipDesign:(92 + 4 * res_id): units of a resource one build uses."""
        def call():
            code = (push_imm(res_id) +
                    mov_ecx_imm(design_tag + DESIGN_DATA_OFFSET) +
                    mov_eax_imm(DESIGN_RESOURCE_COST) +
                    CALL_EAX +
                    RET_4)
            return self.run_stub(code, f"design resource {res_id} on 0x{design_tag:08X}")
        return self._cached(self._design_cache, ("resource", design_tag, res_id), call)

    def set_production(self, planet_tag, item, reset_on_fail=False):
        """SetProduction(item): True when the engine accepted it.

        `item` is a ShipDesign at its allocation start, the planet's embedded
        Facility (tag + 280) or Scan (tag + 288), or the PilingUpWealth
        singleton. With reset_on_fail a refusal drops the planet to wealth,
        as the UI's handler does; without it production is left alone.
        """
        code = (push_imm(1 if reset_on_fail else 0) +
                push_imm(item) +
                mov_ecx_imm(planet_tag + PLANET_PROPERTIES) +
                mov_eax_imm(SET_PRODUCTION) +
                CALL_EAX +
                MOVZX_EAX_AL +
                RET_4)
        got = self.run_stub(code, f"SetProduction(0x{item:08X}) on 0x{planet_tag:08X}")
        return got == 1

    def market_quote(self, civ_tag, record_addr, qty, buy=True):
        """The engine's total price for qty units (read-only)."""
        code = (push_imm(civ_tag + OWNER_PRIMARY_FROM_TAG) +
                push_imm(qty) +
                mov_ecx_imm(record_addr) +
                mov_eax_imm(QUOTE_BUY if buy else QUOTE_SELL) +
                CALL_EAX +
                RET_4)
        return self.run_stub(code, f"{'buy' if buy else 'sell'} quote for {qty}")

    def market_trade(self, civ_tag, index, qty, buy=True):
        """Buy or sell qty units of the resource at stock index `index`."""
        if qty <= 0:
            raise RemoteCallError(f"refusing a market trade of {qty}: the engine "
                                  f"does not check the sign")
        back = self.read(civ_tag + MARKET_THIS + MARKET_OWNER_BACKPTR, 4)
        if not back or struct.unpack("<I", back)[0] != civ_tag + OWNER_PRIMARY_FROM_TAG:
            raise RemoteCallError(
                f"the market object at civ tag + {MARKET_THIS} does not point back "
                f"at its Owner; calling it would fault on a null owner")
        code = (push_imm(qty) +
                push_imm(index) +
                mov_ecx_imm(civ_tag + MARKET_THIS) +
                mov_eax_imm(MARKET_BUY if buy else MARKET_SELL) +
                CALL_EAX +
                RET_4)
        self.run_stub(code, f"market {'buy' if buy else 'sell'} {qty} of index {index}")

    def scan_count(self, civ_tag, scan_type):
        """Scans of this type the civ holds (read-only)."""
        code = (push_imm(scan_type) +
                mov_ecx_imm(civ_tag + OWNER_PRIMARY_FROM_TAG) +
                mov_eax_imm(SCAN_COUNT) +
                CALL_EAX +
                RET_4)
        return self.run_stub(code, f"scans of type {scan_type} held")

    def use_scans(self, civ_tag, scan_type, target_allocs):
        """Use held scans of one type on these targets; the reports made.

        Runs the engine's own UseScans, which checks the inventory and the
        target class itself. Returns the new report pointers, which Owner:320
        owns. The UI's wrapper also posts news and recomputes vision; neither
        is needed for the report.
        """
        n = len(target_allocs)
        if not n:
            return []
        # [0, 0x18) out, built by the engine; [0x20, 0x38) targets;
        # [0x40] targets' proxy; [0x48 ..) the element array.
        block = self.alloc(0x48 + 4 * n)
        out, targets, proxy, arr = block, block + 0x20, block + 0x40, block + 0x48
        vec = bytearray(SCAN_VEC_SIZE)
        struct.pack_into("<I", vec, 0, proxy)
        struct.pack_into("<III", vec, 0xC, arr, arr + 4 * n, arr + 4 * n)
        self.write(targets, bytes(vec))
        self.write(proxy, struct.pack("<I", targets))
        self.write(arr, struct.pack(f"<{n}I", *target_allocs))
        code = (push_imm(scan_type) +
                push_imm(civ_tag + OWNER_PRIMARY_FROM_TAG) +
                push_imm(targets) +
                push_imm(out) +
                mov_eax_imm(USE_SCANS) +
                CALL_EAX +
                ADD_ESP_16 +
                RET_4)
        self.run_stub(code, f"use {n} scan(s) of type {scan_type}")
        raw = self.read(out, SCAN_VEC_SIZE)
        out_proxy = struct.unpack_from("<I", raw, 0)[0]
        first, last = struct.unpack_from("<II", raw, 0xC)
        made = []
        if first and last > first:
            made = list(struct.unpack(f"<{(last - first) // 4}I",
                                      self.read(first, last - first)))
        # The engine allocated out's buffer and proxy; the reports stay.
        for p in (first, out_proxy):
            if p:
                self.run_stub(push_imm(p) + mov_eax_imm(OPERATOR_DELETE) +
                              CALL_EAX + ADD_ESP_4 + RET_4, "free a UseScans buffer")
        self.free(block)
        return made

    def do_scan(self, scan_type, target_allocs):
        """Scan as the scan button does, as the local player.

        Runs `DO_SCAN`, which takes the scan's online branch only on a client
        that is online. The reports land on the local player's list.
        """
        n = len(target_allocs)
        if not n:
            return
        block = self.alloc(0x28 + 4 * n)
        targets, proxy, arr = block, block + 0x20, block + 0x28
        vec = bytearray(SCAN_VEC_SIZE)
        struct.pack_into("<I", vec, 0, proxy)
        struct.pack_into("<III", vec, 0xC, arr, arr + 4 * n, arr + 4 * n)
        self.write(targets, bytes(vec))
        self.write(proxy, struct.pack("<I", targets))
        self.write(arr, struct.pack(f"<{n}I", *target_allocs))
        code = (push_imm(scan_type) +
                push_imm(targets) +
                mov_eax_imm(DO_SCAN) +
                CALL_EAX +
                ADD_ESP_8 +
                RET_4)
        self.run_stub(code, f"scan button: {n} scan(s) of type {scan_type}")
        self.free(block)

    def design_min_crew(self, design_tag):
        """ShipDesign:76: the minimum crew a design needs to function."""
        def call():
            code = (mov_ecx_imm(design_tag + DESIGN_DATA_OFFSET) +
                    mov_eax_imm(DESIGN_MINCREW_GETTER) +
                    CALL_EAX +
                    RET_4)
            return self.run_stub(code, f"design min-crew on 0x{design_tag:08X}")
        return self._cached(self._design_cache, ("min_crew", design_tag), call)

    def draft_cost(self, civ_tag, count=1):
        """What the engine will charge to draft `count` citizens (read-only).

        The price rises with the civ's military across the whole empire
        (every planet's Planet:168 count plus every owned ship's crew).
        """
        def call():
            code = (push_imm(count) +
                    mov_ecx_imm(civ_tag + DRAFT_COST_THIS) +
                    mov_eax_imm(GET_DRAFT_COST) +
                    CALL_EAX +
                    RET_4)
            return self.run_stub(code,
                                 f"draft cost for {count} on 0x{civ_tag:08X}")
        # Per pass only; callers that change military call invalidate_draft_cost().
        return self._cached(self._pass_cache, ("draft_cost", civ_tag, count),
                            call)

    def trait(self, civ_tag, trait_id):
        """GetTrait (read-only): the engine's own value for a civ trait.

        Shares GetDraftCost's `this`. Used to check research.trait, which
        computes the same thing from memory without a remote thread.
        """
        code = (push_imm(trait_id) +
                mov_ecx_imm(civ_tag + DRAFT_COST_THIS) +
                mov_eax_imm(GET_TRAIT) +
                CALL_EAX +
                RET_4)
        got = self.run_stub(code, f"trait {trait_id} on 0x{civ_tag:08X}")
        return None if got is None else struct.unpack("<i", struct.pack("<I", got))[0]

    def invalidate_draft_cost(self, civ_tag=None):
        """Forget cached draft prices after the military count changes."""
        for key in [k for k in self._pass_cache
                    if k[0] == "draft_cost"
                    and (civ_tag is None or k[1] == civ_tag)]:
            del self._pass_cache[key]

    def draft_is_free(self):
        """True when drafting is free: the content version at [0x0080AA00] is below 150."""
        b = self.read(DRAFT_FREE_BELOW, 4)
        if not b or len(b) != 4:
            return None
        return struct.unpack("<I", b)[0] < 150

    def change_citizen_jobs(self, planet_tag, indices, new_job=DRAFT_JOB,
                            from_military=0):
        """Set the job of the listed citizens; the engine does the rest."""
        if not indices:
            raise RemoteCallError("no citizens selected to draft")
        n = len(indices)
        # [0 .. 24) container wrapper, [32 ..) the int array it points at.
        block = self.alloc(32 + 4 * n)
        arr = block + 32
        wrapper = bytearray(32)
        struct.pack_into("<III", wrapper, CONTAINER_VECTOR,
                         arr, arr + 4 * n, arr + 4 * n)   # first, last, end
        self.write(block, bytes(wrapper))
        self.write(arr, struct.pack(f"<{n}I", *indices))

        code = (push_imm(1 if from_military else 0) +
                push_imm(new_job) +
                push_imm(block) +
                push_imm(planet_tag + PLANET_ALLOC_FROM_TAG) +
                mov_eax_imm(CHANGE_CITIZEN_JOBS) +
                CALL_EAX +
                ADD_ESP_16 +
                RET_4)
        try:
            r = self.run_stub(code, f"draft {n} citizen(s) on "
                                    f"0x{planet_tag:08X} -> job {new_job}")
        except RemoteThreadStuck:
            raise                      # the page and this block both leak
        self.free(block)
        return r

    def construct_order(self, order, origin_alloc, target_alloc, owner_alloc,
                        f_bits, a5=1, a6=0):
        """Run the engine's order constructor on an engine-allocated block."""
        code = (push_imm(a6) +
                push_imm(a5) +
                push_imm(f_bits) +          # the float, as raw bits
                push_imm(owner_alloc) +
                push_imm(target_alloc) +
                push_imm(origin_alloc) +
                mov_ecx_imm(order) +
                mov_eax_imm(ORDER_CTOR) +
                CALL_EAX +
                RET_4)
        return self.run_stub(code, f"order ctor on 0x{order:08X}")

    # __thiscall bool PlanetProperties::SellFacility(int typeId, int count), ret 8.
    # The engine prices the sale, credits Owner:8 and removes the units, so cash
    # is never written here (STRATEGY.md 1.1). Price is
    # round(facilityValue * 0.05) * count; the 0.05 is the double at 0x753CF8.
    def sell_facility(self, planet_tag, type_id, count=1):
        code = (push_imm(count) +
                push_imm(type_id) +
                mov_ecx_imm(planet_tag + PLANET_PROPERTIES) +
                mov_eax_imm(SELL_FACILITY) +
                CALL_EAX +
                RET_4)
        return self.run_stub(
            code, f"SellFacility(type {type_id} x{count}) on planet "
                  f"0x{planet_tag:08X}")
