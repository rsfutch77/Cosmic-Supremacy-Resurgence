"""
patch_original_bugs.py: fix client bugs from the original developers' list

    python patch_original_bugs.py --source CosmicSupremacy.exe --out <stage>\\game\\CosmicSupremacy.exe
    python patch_original_bugs.py --status <exe> [<exe> ...]

`--out` may be `--source` when neither is tracked by git; the release build
patches each staged client in place. The three clients hold these bytes at the
same offsets. Each fix is a set of sites, every one checked against the bytes
it replaces, and stubs go in `.text` int3 padding clear of the other patches.

- part_cost (GitHub #11): a part's tooltip (`0x0055FA40`) prints its table
  cost, while a design's cost (`0x005481D0`) halves the summed parts when the
  galaxy's speed setting (`get_setting(1)`, `0x004D4320`, byte `+0x30`) is set.
  The tooltip's cost call goes through a stub that halves it the same way. The
  Ship Design screen and the research page's unlock tooltips share it.
- columns (GitHub #166): default column widths, the third argument of
  `SkinnedListCtrl::AddColumn` (`0x0061CB80`). A hook at its entry looks the
  caller up in a table and sets the width, for the Planets, Ships, Ship Design,
  Scanning, Recon and both Battle Calculator lists.
- governor_groups (GitHub #14, #18): Create group (`0x0049E5E0`) and Copy
  (`0x0049EB40`) skip a selected row whose ancestor row is also selected, Create
  group never places the new group inside a subtree it takes, and Copy keeps a
  copied group's rules. Rows are numbered in pre-order, so an ancestor's row is
  lower; a rule's `+0x28` virtual finds a row in its subtree.
- radar_menu (GitHub #17, #20): the Radar Marks window's right-click handler
  (`0x00487CC0`) shows the ship and planet menus and drops the command `Track`
  returns, which MFC never routes. It now hands the admiral or governor choice
  to each selected object the player owns, as the map's handler does
  (`0x0048C730`, `0x0049A2D0`), then refreshes once.
- radar_width: the Radar Marks window opens at its full width, with a wider
  list and room for Sufficient Crew's text.
- renamed_planet (GitHub #13): the Ships tab draws a row once and redraws it
  only when the row's ship object changes, so a ship's destination and hover
  keep a renamed planet's old name. Renaming (`0x005730A0`) now marks every
  Ships row for redrawing. It also copies the new name into the local civ's
  cached map of the system, which names planets the player does not own; the
  rename updated only the cached sun name.
- governor_target (GitHub #25): the Assign Governor and Run Governor rules
  hold a link to their governor and, while it is unresolved, its name. Choosing
  a governor in the editor sets the link and leaves the old name, and relinking
  (`0x005C3570`) looks the old name up again and drops the link. A rule whose
  link is set now only clears its stale name.
- pd_condition (GitHub #10): the Battle Calculator's planet keeps its
  defence's damage in units (`+0x7C`) and shows its condition as the units
  left over its total (virtual `+0x80`), so a damaged defence went negative as
  turrets were removed and recovered as they were added. Adding or removing a
  facility now scales the damage with the total, so the condition stays put.
- space_next_turn: the developers' Next Turn key command (`0x0056E6D0`) runs
  the turn's processing in the player's own client, so Space on the galaxy map
  ran turns locally and a civ could build ships ahead of the galaxy. It now
  returns at once. The routine it jumps into (`0x0056DE20`) is also what the
  Resurgence build's own turn timer calls, so that stays as it is: the
  launcher's Next Turn button and the referee's ticks go through the timer.
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT_DIR = os.path.dirname(HERE)
REPO_ROOT = os.path.dirname(CLIENT_DIR)

CREATE_NO_WINDOW = 0x08000000

TEXT_VA = 0x00401000                  # .text, file offset 0x400
TEXT_RAW = 0x400
PAD = b'\xCC'


def offset(va):
    return va - TEXT_VA + TEXT_RAW


def raw(file_offset):
    """A site outside `.text`, named so that `offset` returns `file_offset`."""
    return file_offset - TEXT_RAW + TEXT_VA


def h(s):
    return bytes.fromhex(s.replace(' ', ''))


def asm(base, items):
    """Assemble `items` at `base`: bytes, ('call'|'jmp', target or label),
    ('jcc8', opcode, label), ('jmp8', label) and ('label', name)."""
    labels = {}
    for _ in range(2):
        out, pc, found = bytearray(), base, {}
        for it in items:
            if isinstance(it, bytes):
                out += it
                pc += len(it)
                continue
            kind = it[0]
            if kind == 'label':
                found[it[1]] = pc
            elif kind in ('call', 'jmp'):
                to = it[1] if isinstance(it[1], int) else labels.get(it[1], pc)
                out += bytes([0xE8 if kind == 'call' else 0xE9]) + struct.pack('<i', to - (pc + 5))
                pc += 5
            elif kind == 'jcc32':
                to = labels.get(it[2], pc + 6)
                out += bytes([0x0F, it[1] + 0x10]) + struct.pack('<i', to - (pc + 6))
                pc += 6
            else:
                op, name = (it[1], it[2]) if kind == 'jcc8' else (0xEB, it[1])
                to = labels.get(name, pc + 2)
                assert name not in labels or -128 <= to - (pc + 2) <= 127, name
                out += bytes([op, (to - (pc + 2)) & 0xFF])
                pc += 2
        labels = found
    return bytes(out)


def jmp_at(site, to, size):
    """A jump at `site` to `to`, padded to `size` bytes with NOPs."""
    return b'\xE9' + struct.pack('<i', to - (site + 5)) + b'\x90' * (size - 5)


def call_at(site, to):
    return b'\xE8' + struct.pack('<i', to - (site + 5))


def stub_site(va, code):
    return (va, PAD * len(code), code)


# part_cost (#11)
GET_SETTING = 0x004D4320              # cdecl, the setting record in eax
SPEED = 1                             # the speed setting's index
COST_HOOK = 0x0055FC03
COST_STUB = 0x006D2540                # after the window-size stub


def part_cost():
    stub = asm(COST_STUB, [
        h('8B CF'),                   # mov ecx, edi (the part)
        h('FF 52 0C'),                # call [edx+0Ch], its table cost
        h('50'),                      # push eax
        h('6A') + bytes([SPEED]),
        ('call', GET_SETTING),
        h('83 C4 04'),
        h('80 78 30 00'),             # cmp byte [eax+30h], 0
        h('58'),                      # pop eax
        ('jcc8', 0x74, 'done'),
        h('99 2B C2 D1 F8'),          # halve toward zero, as the design's idiv
        ('label', 'done'),
        h('C3'),
    ])
    hook = h('C6 44 24 7C 05') + call_at(COST_HOOK + 5, COST_STUB) + h('90 90')
    return [(COST_HOOK, h('8B 42 0C 8B CF C6 44 24 7C 05 FF D0'), hook),
            stub_site(COST_STUB, stub)]


# columns (#166): every column's width passes through AddColumn, so one hook
# looks the call's return address up in a table and replaces the width. The
# widths are Robert's, read from his client (29 November 2026).
ADD_COLUMN = 0x0061CB80
ADD_COLUMN_HEAD = h('55 8B EC 51 89 4D FC')    # push ebp; mov ebp, esp; push ecx; mov [ebp-4], ecx
COLUMN_STUB = 0x006D4880
COLUMN_TABLE = 0x006D48C0
COLUMN_END = 0x006D5000               # the int3 run's end
# (where its AddColumn calls start, how many there), the widths in call order
COLUMN_LISTS = {
    'Planets': ([(0x0041E240, 15)], [160, 127, 91, 85, 92, 67, 38, 40, 40, 93, 139, 168, 142, 190, 127]),
    'Ships': ([(0x004595F0, 11)], [140, 116, 96, 90, 93, 80, 169, 162, 260, 40, 100]),
    'Ship Design': ([(0x0043E6E0, 16)], [62, 90, 73, 91, 110, 100, 80, 104, 70, 117, 124, 120, 135, 87, 82, 105]),
    'Scanning': ([(0x0043B810, 3)], [120, 110, 1300]),
    'Battle Calculator': ([(0x0044A4D0, 6)], [207, 60, 100, 120, 87, 120]),
    'Recon planets': ([(0x00436DBE, 9)], [100, 100, 100, 100, 45, 30, 30, 30, 109]),
    'Recon ships': ([(0x004371BC, 4)], [100, 100, 110, 110]),
    'Diplomacy known players': ([(0x00443EF2, 1), (0x00443FE1, 6)], [136, 114, 120, 83, 90, 97, 101]),
    'Radar Marks': ([(0x00487220, 3)], [133, 91, 55]),     # its list is 320 wide (radar_width)
}


def column_calls(data, start, count):
    """The first `count` direct calls to AddColumn from `start` on."""
    found, at = [], offset(start)
    while len(found) < count:
        assert at < offset(start) + 0x2000, f'{start:08X}: {len(found)} of {count} AddColumn calls'
        if data[at] == 0xE8 and at + 5 + struct.unpack_from('<i', data, at + 1)[0] == offset(ADD_COLUMN):
            found.append(at - TEXT_RAW + TEXT_VA)
            at += 5
        else:
            at += 1
    return found


def columns(data=None):
    if data is None:
        with open(os.path.join(CLIENT_DIR, 'CosmicSupremacy_TestBed.exe'), 'rb') as f:
            data = f.read()
    table = bytearray()
    for name, (segments, widths) in COLUMN_LISTS.items():
        calls = [c for start, n in segments for c in column_calls(data, start, n)]
        assert len(calls) == len(widths), name
        for call, width in zip(calls, widths):
            table += struct.pack('<II', call + 5, width)
    table += bytes(8)
    stub = asm(COLUMN_STUB, [
        h('B8') + struct.pack('<I', COLUMN_TABLE),
        ('label', 'loop'),
        h('8B 10'), h('85 D2'), ('jcc8', 0x74, 'done'),     # the end
        h('3B 14 24'), ('jcc8', 0x74, 'hit'),              # the return address
        h('83 C0 08'), ('jmp8', 'loop'),
        ('label', 'hit'),
        h('8B 50 04'), h('89 54 24 0C'),                  # the width argument
        ('label', 'done'),
        ADD_COLUMN_HEAD,
        ('jmp', ADD_COLUMN + len(ADD_COLUMN_HEAD)),
    ])
    assert COLUMN_STUB + len(stub) <= COLUMN_TABLE and COLUMN_TABLE + len(table) <= COLUMN_END
    return [(ADD_COLUMN, ADD_COLUMN_HEAD, jmp_at(ADD_COLUMN, COLUMN_STUB, len(ADD_COLUMN_HEAD))),
            stub_site(COLUMN_STUB, stub),
            stub_site(COLUMN_TABLE, bytes(table))]


# governor_groups (#14, #18)
FIND_BY_ID = 0x005BA0C0               # the root container's row lookup
CARET = 0x006315B0                    # the listbox's caret row
HELPER, GROUP_A, GROUP_B, COPY_C = 0x006D4700, 0x006D4760, 0x006D47A0, 0x006D4800


def governor_groups():
    # bool __stdcall HasSelectedAncestor(root, first, last, row): a selected
    # row below `row` whose rule holds `row` in its subtree.
    helper = asm(HELPER, [
        h('53 56 57 55'),
        h('8B 6C 24 14'), h('8B 74 24 18'), h('8B 7C 24 1C'), h('8B 5C 24 20'),
        ('label', 'loop'),
        h('3B F7'), ('jcc8', 0x73, 'no'),
        h('8B 06'), h('3B C3'), ('jcc8', 0x7D, 'next'),
        h('50'), h('8B CD'), ('call', FIND_BY_ID),
        h('85 C0'), ('jcc8', 0x74, 'next'),
        h('53'), h('8B C8'), h('8B 10'), h('FF 52 28'),
        h('85 C0'), ('jcc8', 0x75, 'yes'),
        ('label', 'next'),
        h('83 C6 04'), ('jmp8', 'loop'),
        ('label', 'no'),
        h('33 C0'), ('jmp8', 'out'),
        ('label', 'yes'),
        h('B8 01 00 00 00'),
        ('label', 'out'),
        h('5D 5F 5E 5B'), h('C2 10 00'),
    ])
    # Create group's first loop: skip a row with a selected ancestor.
    group_a = asm(GROUP_A, [
        h('8B 03'), h('8D 8D C4 46 00 00'), h('50'), h('FF 74 24 64'), h('FF 74 24 64'), h('51'),
        ('call', HELPER), h('84 C0'), ('jcc8', 0x75, 'skip'),
        h('8B 03'), h('50'), h('8D 8D C4 46 00 00'), ('jmp', 0x0049E6D4),
        ('label', 'skip'), ('jmp', 0x0049E731),
    ])
    # Create group's placement: before the caret row, unless a selected row
    # holds it; then before the last rule taken.
    group_b = asm(GROUP_B, [
        h('8D B5 C4 46 00 00'), h('8D 8D 38 03 00 00'), ('call', CARET),
        h('50'), h('50'), h('FF 74 24 68'), h('FF 74 24 68'), h('56'),
        ('call', HELPER), h('84 C0'), h('58'), ('jcc8', 0x74, 'caret'),
        h('8B 44 24 48'), h('8B 40 FC'), ('jmp', 0x0049E774),
        ('label', 'caret'),
        h('50'), h('8B CE'), ('call', FIND_BY_ID), ('jmp', 0x0049E774),
    ])
    # Copy's loop: the same skip, so a group copied with its rows is copied once.
    copy_c = asm(COPY_C, [
        h('8B 03'), h('8B 4C 24 18'), h('81 C1 C4 46 00 00'), h('50'),
        h('FF 74 24 38'), h('FF 74 24 38'), h('51'),
        ('call', HELPER), h('84 C0'), ('jcc8', 0x75, 'skip'),
        h('8B 03'), h('8B 4C 24 18'), h('50'), h('81 C1 C4 46 00 00'), ('jmp', 0x0049EC7A),
        ('label', 'skip'), ('jmp', 0x0049ED80),
    ])
    return [
        (0x0049E6CB, h('8B 03 50 8D 8D C4 46 00 00'), jmp_at(0x0049E6CB, GROUP_A, 9)),
        (0x0049E75B, h('8D 8D 38 03 00 00'), jmp_at(0x0049E75B, GROUP_B, 6)),
        (0x0049EC6D, h('8B 03 8B 4C 24 18 50 81 C1 C4 46 00 00'), jmp_at(0x0049EC6D, COPY_C, 13)),
        (0x0049EC99, h('74 40'), h('EB 40')),      # Copy keeps a group's children
        stub_site(HELPER, helper),
        stub_site(GROUP_A, group_a),
        stub_site(GROUP_B, group_b),
        stub_site(COPY_C, copy_c),
    ]


# radar_menu (#17, #20)
RADAR_SHIP, RADAR_PLANET, RADAR_TRACKED = 0x00487F61, 0x00487FA6, 0x00487FFD
RADAR_DISPATCH = 0x00487FD5           # the menu's Track call
RADAR_AFTER = 0x00488007
RADAR_A, RADAR_C, RADAR_B = 0x006DB500, 0x006DB510, 0x006DB520
LOCAL_OWNER = 0x0052A8D0              # the local civ's Owner*
RT_DYNCAST = 0x0066FB35               # __RTDynamicCast
TD_SPACEOBJ = 0x007FAB34              # SpaceObject's type descriptor
TD_DSO = 0x007FADF8                   # DynamicSpaceObject's (ships, fleets)
TD_PLANET = 0x007FAA4C                # Planet's
ADMIRAL_CMD = 0x0048C730              # cdecl (dso, cmd, refresh)
GOVERNOR_CMD = 0x0049A2D0             # cdecl (planet, cmd, refresh)
FIRST_CHOICE = 0xEA5F                 # None; then 0xEA60 + the Admiral* or Governor*
REFRESH_A, REFRESH_A_THIS = 0x00406880, 0x0086EFDC
REFRESH_B, REFRESH_B_THIS = 0x004828E0, 0x0086EFD8


def radar_menu():
    def imm(v):
        return struct.pack('<I', v)
    # The menu's kind goes in [esp+40h], the selection loop's dead temporary:
    # 1 ships and fleets, 2 planets, else an object pointer.
    stub_a = asm(RADAR_A, [h('83 C4 24'), h('C7 44 24 40 01 00 00 00'), ('jmp', RADAR_DISPATCH)])
    stub_c = asm(RADAR_C, [h('83 C4 28'), h('C7 44 24 40 02 00 00 00'), ('jmp', RADAR_DISPATCH)])
    # Entered with eax the command, esi the dialog, ebx 0; the selection's
    # first and last at [esp+54h] and [esp+58h].
    stub_b = asm(RADAR_B, [
        h('89 9E 08 12 00 00'),                    # mov [esi+1208h], ebx, as replaced
        h('3D') + imm(FIRST_CHOICE), ('jcc32', 0x7C, 'out'),
        h('8B 54 24 40'),
        h('83 FA 01'), ('jcc8', 0x74, 'kind_ok'),
        h('83 FA 02'), ('jcc32', 0x75, 'out'),
        ('label', 'kind_ok'),
        h('60'),                                   # pushad
        h('8B E8'),                                # ebp = the command
        ('call', LOCAL_OWNER),
        h('8B F8'),                                # edi = the local civ
        h('8B 5C 24 74'),                          # ebx = first
        ('label', 'loop'),
        h('3B 5C 24 78'), ('jcc8', 0x73, 'done'),
        h('6A 00'),
        h('83 7C 24 64 02'), ('jcc8', 0x74, 'td_planet'),
        h('68') + imm(TD_DSO), ('jmp8', 'td_done'),
        ('label', 'td_planet'),
        h('68') + imm(TD_PLANET),
        ('label', 'td_done'),
        h('68') + imm(TD_SPACEOBJ),
        h('6A 00'),
        h('FF 33'),
        ('call', RT_DYNCAST),
        h('83 C4 14'),
        h('85 C0'), ('jcc8', 0x74, 'next'),
        h('8B 48 30'), h('8B 09'),                 # the owner, as the map tests it
        h('85 C9'), ('jcc8', 0x74, 'next'),
        h('83 C1 D4'),
        h('3B CF'), ('jcc8', 0x75, 'next'),
        h('6A 00'), h('55'), h('50'),              # (object, command, no refresh)
        h('83 7C 24 6C 02'), ('jcc8', 0x74, 'gov'),
        ('call', ADMIRAL_CMD), ('jmp8', 'called'),
        ('label', 'gov'),
        ('call', GOVERNOR_CMD),
        ('label', 'called'),
        h('83 C4 0C'),
        ('label', 'next'),
        h('83 C3 04'), ('jmp8', 'loop'),
        ('label', 'done'),
        h('8B 0D') + imm(REFRESH_A_THIS), h('6A 00'), ('call', REFRESH_A),
        h('8B 0D') + imm(REFRESH_B_THIS), h('6A 01'), ('call', REFRESH_B),
        h('61'),                                   # popad
        ('label', 'out'),
        h('8D 4C 24 60'),                          # lea ecx, [esp+60h], as replaced
        ('jmp', RADAR_AFTER),
    ])
    return [
        (RADAR_SHIP, h('83 C4 24 EB 6F'), jmp_at(RADAR_SHIP, RADAR_A, 5)),
        (RADAR_PLANET, h('83 C4 28 EB 2A'), jmp_at(RADAR_PLANET, RADAR_C, 5)),
        (RADAR_TRACKED, h('8D 4C 24 60 89 9E 08 12 00 00'), jmp_at(RADAR_TRACKED, RADAR_B, 10)),
        stub_site(RADAR_A, stub_a),
        stub_site(RADAR_C, stub_c),
        stub_site(RADAR_B, stub_b),
    ]


# radar_width (Robert, 29 November 2026): the Radar Marks window opens 138
# pixels wide (`0x0048727F`), plus 164 for its list once it has marks
# (`0x00487667`). It now opens at the full width with its list 160 pixels
# wider: the list's template width goes from 88 dialog units to 176.
RADAR_OPEN_WIDTH = 0x0048727F         # lea eax, [ecx+138], on opening
RADAR_LIST_ROOM = 0x00487667          # and eax, 164 (0 with no marks)
RADAR_BASE_WIDTH = 0x0048766C         # add eax, 138
RADAR_EMPTY_WIDTH = 0x00488A75        # lea eax, [ecx+138], on emptying
RADAR_LIST_CX = 0x007D3784 + 16       # the list item's cx in the template
RADAR_CREW_CX = 0x007D36A0 + 16       # Sufficient Crew's cx, its text clipped
RADAR_FULL = 138 + 164 + 160


def radar_width():
    def imm(v):
        return struct.pack('<I', v)
    return [
        (RADAR_OPEN_WIDTH, h('8D 81') + imm(138), h('8D 81') + imm(RADAR_FULL)),
        (RADAR_LIST_ROOM, h('25') + imm(164), h('25') + imm(0)),
        (RADAR_BASE_WIDTH, h('05') + imm(138), h('05') + imm(RADAR_FULL)),
        (RADAR_EMPTY_WIDTH, h('8D 81') + imm(138), h('8D 81') + imm(RADAR_FULL)),
        (raw(RADAR_LIST_CX), struct.pack('<h', 88), struct.pack('<h', 176)),
        (raw(RADAR_CREW_CX), struct.pack('<h', 60), struct.pack('<h', 75)),
    ]


# renamed_planet (#13)
RENAME_SITE = 0x00573251              # call 0x526D00, the cached sun name
SUN_NAME = 0x00526D00                 # thiscall (system), ret 4
CACHED_PLANET = 0x00526DC0            # thiscall (planet, &owner, &pop, &name), ret 10h
ASSIGN = 0x00401470                   # thiscall string assign (src, pos, count)
RENAME_STUB = 0x006DB600              # after the radar stubs
RENAME_TAIL = 0x00573256              # push edi; call 0x403450; add esp, 4
RENAME_TAIL_CALL = 0x00403450
REDRAW_STUB = 0x006DB680
MAIN_FRAME = 0x0086EFDC               # the main frame
SHIP_ROWS = 0x388 + 0x324 + 0xEF0 + 0x18    # Ships page, its list, row map's head


def renamed_planet():
    stub = asm(RENAME_STUB, [
        h('51'),                      # push ecx, the civ's map
        h('FF 74 24 08'),             # push the system
        ('call', SUN_NAME),
        h('59'),                      # pop ecx
        h('83 EC 0C'),                # owner, pop and name slots
        h('8D 44 24 08 50'),          # push &name
        h('8D 44 24 08 50'),          # push &pop
        h('8D 44 24 08 50'),          # push &owner
        h('57'),                      # push the renamed object
        ('call', CACHED_PLANET),      # false for a sun or a system never seen
        h('84 C0'),
        ('jcc8', 0x74, 'done'),
        h('56'),                      # push esi
        h('8B 74 24 0C'),             # mov esi, the cached name
        h('8B 46 1C 85 C0'),          # its converted copy, freed as 0x526D00 does
        h('74 10'),
        h('8B 08 8B 51 04 8D 0C 02 8B 01 8B 10 6A 01 FF D2'),
        h('6A FF 6A 00'),
        h('8D 47 38 50'),             # push the new name, object +38h
        h('8B CE'),
        h('C7 46 1C 00 00 00 00'),
        ('call', ASSIGN),
        h('5E'),                      # pop esi
        ('label', 'done'),
        h('83 C4 0C'),
        h('C2 04 00'),
    ])
    # Walks the row map in order and clears each row's drawn byte (+14h).
    # Nodes: left +0, parent +4, right +8, the head's nil byte +35h.
    redraw = asm(REDRAW_STUB, [
        h('A1') + struct.pack('<I', MAIN_FRAME),
        h('85 C0'),
        ('jcc8', 0x74, 'done'),
        h('8B 90') + struct.pack('<I', SHIP_ROWS),    # mov edx, the head
        h('85 D2'),
        ('jcc8', 0x74, 'done'),
        h('8B 0A'),                   # the leftmost row
        ('label', 'next'),
        h('3B CA'),
        ('jcc8', 0x74, 'done'),
        h('C6 41 14 00'),             # not drawn
        h('8B 41 08'),                # right child
        h('80 78 35 00'),
        ('jcc8', 0x75, 'up'),
        ('label', 'down'),            # its leftmost descendant
        h('8B C8 8B 01'),
        h('80 78 35 00'),
        ('jcc8', 0x74, 'down'),
        ('jmp8', 'next'),
        ('label', 'up'),              # the first ancestor reached from the left
        h('8B 41 04'),
        h('80 78 35 00'),
        ('jcc8', 0x75, 'parent'),
        h('3B 48 08'),
        ('jcc8', 0x75, 'parent'),
        h('8B C8'),
        ('jmp8', 'up'),
        ('label', 'parent'),
        h('8B C8'),
        ('jmp8', 'next'),
        ('label', 'done'),
        h('57'),
        ('call', RENAME_TAIL_CALL),
        h('83 C4 04'),
        h('C3'),
    ])
    tail_old = h('57') + call_at(RENAME_TAIL + 1, RENAME_TAIL_CALL) + h('83 C4 04')
    return [(RENAME_SITE, call_at(RENAME_SITE, SUN_NAME), call_at(RENAME_SITE, RENAME_STUB)),
            (RENAME_TAIL, tail_old, call_at(RENAME_TAIL, REDRAW_STUB) + h('90') * 4),
            stub_site(RENAME_STUB, stub),
            stub_site(REDRAW_STUB, redraw)]


# governor_target (#25)
RELINK = 0x005C3570                   # thiscall (civ), al = linked; ret 4
RELINK_HEAD = h('56 8B F1 83 7E 24 00')     # push esi; mov esi, ecx; cmp [esi+24h], 0
RELINK_REST = 0x005C3577
CLEAR_NAME = 0x00402900               # thiscall string clear
TARGET_STUB = 0x006DB700


def governor_target():
    stub = asm(TARGET_STUB, [
        h('56 8B F1'),                # push esi; mov esi, ecx
        h('8B 46 0C'),                # the link
        h('83 38 00'),
        ('jcc8', 0x74, 'unlinked'),
        h('8D 4E 10'),                # its stale name
        ('call', CLEAR_NAME),
        h('B0 01 5E C2 04 00'),       # linked
        ('label', 'unlinked'),
        h('83 7E 24 00'),             # the name's length
        ('jmp', RELINK_REST),
    ])
    return [(RELINK, RELINK_HEAD, jmp_at(RELINK, TARGET_STUB, len(RELINK_HEAD))),
            stub_site(TARGET_STUB, stub)]


# pd_condition (#10)
PD_DEC = 0x0044B9DA                   # add [eax], -1; jne, one facility fewer
PD_DEC_OLD = h('83 00 FF 0F 85 84 00 00 00')
PD_DEC_NONZERO = 0x0044BA67
PD_DEC_ZERO = 0x0044B9E3
PD_ERASE = 0x0044D711                 # lea ecx, [ebx+5Ch]; call, a facility type gone
PD_ERASE_OLD = h('8D 4B 5C E8 17 C9 FF FF')
PD_ADD = (0x0044B814, 0x0044DDCD)    # call; inc [eax], one facility more
PD_ADD_OLD = (h('E8 77 E7 FF FF FF 00'), h('E8 BE C1 FF FF FF 00'))
FACILITY_COUNT = 0x00449F90           # thiscall (map, &type), ret 4; &count
ERASE_FACILITY = 0x0044A030           # thiscall (map, &type), ret 4
UNITS_SLOT = 0x80                     # the planet's defence, out-param 1 its units
PD_STUB = 0x006DB740                  # after the governor_target stub


def pd_condition():
    units, scale, dec, erase, add = (PD_STUB + 0x30 * i for i in range(5))
    units_code = asm(units, [         # ecx = planet; eax = its defence's units
        h('83 EC 10'),
        h('6A 00 6A 00 6A 00'),
        h('8D 44 24 18 50') * 4,      # the four out-params, the units first
        h('8B 01 FF 90'), struct.pack('<I', UNITS_SLOT),
        h('8B 04 24 83 C4 10 C3'),
    ])
    scale_code = asm(scale, [         # ecx = planet, arg = the units before; ret 4
        h('51 52 56 8B F1'),
        ('call', units),
        h('8B 4C 24 10'),             # the units before
        h('3B C1'),
        ('jcc8', 0x74, 'done'),       # unchanged
        h('85 C9'),
        ('jcc8', 0x7E, 'done'),       # no defence before
        h('F7 6E 7C'),                # damage * units now
        h('51 D1 F9 03 C1 83 D2 00 59'),    # rounded
        h('F7 F9 89 46 7C'),          # / units before
        ('label', 'done'),
        h('5E 5A 59 C2 04 00'),
    ])
    dec_code = asm(dec, [             # eax = &count, ebx = planet
        h('50 8B CB'), ('call', units),
        h('59 83 01 FF 9C 50 8B CB'), ('call', scale),
        h('9D'),
        ('jcc32', 0x75, 'nonzero'),
        ('jmp', PD_DEC_ZERO),
        ('label', 'nonzero'), ('jmp', PD_DEC_NONZERO),
    ])
    erase_code = asm(erase, [         # ebx = planet, arg = &type; ret 4
        h('8B CB'), ('call', units),
        h('50 FF 74 24 08 8D 4B 5C'), ('call', ERASE_FACILITY),
        h('8B CB'), ('call', scale),
        h('C2 04 00'),
    ])
    add_code = asm(add, [             # ecx = the planet's facility map, arg = &type; ret 4
        h('56 8D 71 A4 51 8B CE'), ('call', units),
        h('59 50 FF 74 24 0C'), ('call', FACILITY_COUNT),
        h('FF 00 8B CE'), ('call', scale),
        h('5E C2 04 00'),
    ])
    stubs = ((units, units_code), (scale, scale_code), (dec, dec_code),
             (erase, erase_code), (add, add_code))
    for at, code in stubs:
        assert len(code) <= 0x30, hex(at)
    return ([(PD_DEC, PD_DEC_OLD, jmp_at(PD_DEC, dec, len(PD_DEC_OLD))),
             (PD_ERASE, PD_ERASE_OLD, call_at(PD_ERASE, erase) + b'\x90' * 3)]
            + [(va, old, call_at(va, add) + b'\x90' * 2) for va, old in zip(PD_ADD, PD_ADD_OLD)]
            + [stub_site(at, code) for at, code in stubs])


NEXT_TURN_KEY = 0x0056E6D0            # cdecl, no arguments; cmp byte [86F4F8h], 0


def space_next_turn():
    return [(NEXT_TURN_KEY, h('80'), h('C3'))]             # the cmp's opcode -> ret


FIXES = {
    'part_cost': part_cost,
    'columns': columns,
    'governor_groups': governor_groups,
    'radar_menu': radar_menu,
    'radar_width': radar_width,
    'renamed_planet': renamed_planet,
    'governor_target': governor_target,
    'pd_condition': pd_condition,
    'space_next_turn': space_next_turn,
}


def check_layout():
    """No two sites overlap."""
    spans = sorted((va, va + len(new), name) for name, fix in FIXES.items()
                   for va, old, new in fix())
    for (a0, a1, an), (b0, b1, bn) in zip(spans, spans[1:]):
        assert a1 <= b0, f'{an} at {a0:08X} overlaps {bn} at {b0:08X}'
    for name, fix in FIXES.items():
        for va, old, new in fix():
            assert len(old) == len(new), f'{name} at {va:08X}'


def state(data, fix):
    """'original', 'patched' or 'unknown'."""
    sites = fix()
    now = [bytes(data[offset(va):offset(va) + len(new)]) for va, _old, new in sites]
    if all(n == new for n, (_va, _old, new) in zip(now, sites)):
        return 'patched'
    if all(n == old for n, (_va, old, _new) in zip(now, sites)):
        return 'original'
    return 'unknown'


def patch(data):
    """Patch `data` (a bytearray) in place. Returns the fixes applied."""
    check_layout()
    done = []
    for name, fix in FIXES.items():
        now = state(data, fix)
        if now == 'unknown':
            raise SystemExit(f'{name}: the client is not as measured')
        if now == 'original':
            for va, _old, new in fix():
                data[offset(va):offset(va) + len(new)] = new
            done.append(name)
    return done


def is_tracked(path):
    try:
        r = subprocess.run(['git', 'ls-files', '--error-unmatch', path],
                           cwd=REPO_ROOT, capture_output=True,
                           creationflags=CREATE_NO_WINDOW if os.name == 'nt' else 0)
    except OSError:
        return False
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--status', nargs='+', metavar='EXE',
                    help='report each fix in these clients')
    ap.add_argument('--source', help='client to read')
    ap.add_argument('--out', help='patched client to write')
    a = ap.parse_args()

    if a.status:
        for path in a.status:
            if not os.path.exists(path):
                print(f'  {os.path.basename(path):<34} missing')
                continue
            with open(path, 'rb') as f:
                data = f.read()
            states = ', '.join(f'{n} {state(data, fix)}' for n, fix in FIXES.items())
            print(f'  {os.path.basename(path):<34} {states}')
        return 0

    if not (a.source and a.out):
        ap.error('give --status, or both --source and --out')
    src = a.source if os.path.isabs(a.source) else os.path.join(CLIENT_DIR, a.source)
    out = os.path.abspath(a.out)
    if not os.path.exists(src):
        sys.exit(f'no such client: {src}')
    if is_tracked(out):
        sys.exit(f'{out} is tracked by git; refusing to patch it')

    with open(src, 'rb') as f:
        data = bytearray(f.read())
    done = patch(data)
    tmp = out + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    shutil.copystat(src, tmp)
    os.replace(tmp, out)
    print(f'wrote {os.path.basename(out)} from {os.path.basename(src)}, '
          f'fixed: {", ".join(done) or "nothing new"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
