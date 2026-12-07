"""
test_original_bugs_patch.py: the client fixes for bugs on the original list
    server\\.venv\\Scripts\\python.exe release\\tests\\test_original_bugs_patch.py

Patches a copy of each tracked client in memory, then each through the chain
of patch scripts the build runs. No game, no window.
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile

import pathlib
REPO = str(pathlib.Path(__file__).resolve().parents[2])
TOOLS = os.path.join(REPO, "client", "dev_tools")
sys.path.insert(0, TOOLS)

import patch_original_bugs as P                                 # noqa: E402
import patch_window_size as W                                   # noqa: E402

fails = []
CLIENTS = ("CosmicSupremacy.exe", "CosmicSupremacy_Resurgence.exe",
           "CosmicSupremacy_TestBed.exe")


def check(label, got, want):
    ok = want(got) if callable(want) else got == want
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: {got!r}")
    if not ok:
        fails.append(label)


def read(name):
    with open(os.path.join(REPO, "client", name), "rb") as f:
        return f.read()


print("1. every tracked client is unpatched and each fix takes")
for name in CLIENTS:
    original = read(name)
    data = bytearray(original)
    check(f"{name} reads as original",
          {n: P.state(original, f) for n, f in P.FIXES.items()},
          {n: "original" for n in P.FIXES})
    check("    the patch applies every fix", P.patch(data), list(P.FIXES))
    check("    and each reads back as patched",
          {n: P.state(data, f) for n, f in P.FIXES.items()},
          {n: "patched" for n in P.FIXES})
    again = bytearray(data)
    check("    a second run changes nothing",
          (P.patch(again), bytes(again) == bytes(data)), ([], True))
    check("    the file is the same size", len(data), len(original))

original = read("CosmicSupremacy_TestBed.exe")
data = bytearray(original)
P.patch(data)

print("\n2. only the listed sites change")
inside = set()
for fix in P.FIXES.values():
    for va, _old, new in fix():
        inside |= set(range(P.offset(va), P.offset(va) + len(new)))
changed = {i for i, (a, b) in enumerate(zip(original, data)) if a != b}
check("no other byte changed", changed - inside, set())
check("no two sites overlap", P.check_layout(), None)

print("\n3. the column table names every list's calls")
table = P.offset(P.COLUMN_TABLE)
rows = []
while struct.unpack_from("<I", data, table + 8 * len(rows))[0]:
    rows.append(struct.unpack_from("<II", data, table + 8 * len(rows)))
want = sum(len(widths) for _segments, widths in P.COLUMN_LISTS.values())
check("one row per column", len(rows), want)
check("every row returns from a call to AddColumn",
      all(data[P.offset(ret - 5)] == 0xE8 and ret + struct.unpack_from(
          "<i", data, P.offset(ret - 4))[0] == P.ADD_COLUMN for ret, _w in rows), True)
check("no call is listed twice", len({ret for ret, _w in rows}), len(rows))
check("the Recon lists keep their own calls",
      [P.column_calls(original, s, n)[0] for s, n in
       (P.COLUMN_LISTS["Recon planets"][0][0], P.COLUMN_LISTS["Recon ships"][0][0])],
      [0x00436DCF, 0x004371CD])

print("\n4. the radar window keeps one width")
check("opening, listing and emptying all give the full width",
      [struct.unpack_from("<I", data, P.offset(va) + k)[0] for va, k in
       ((P.RADAR_OPEN_WIDTH, 2), (P.RADAR_BASE_WIDTH, 1), (P.RADAR_EMPTY_WIDTH, 2))],
      [P.RADAR_FULL] * 3)
check("and the list's room is no longer added",
      struct.unpack_from("<I", data, P.offset(P.RADAR_LIST_ROOM) + 1)[0], 0)
check("the template's list is the one with id 1009",
      struct.unpack_from("<I", original, P.RADAR_LIST_CX + 4)[0], 1009)
check("the template's Sufficient Crew is id 1099",
      struct.unpack_from("<I", original, P.RADAR_CREW_CX + 4)[0], 1099)

print("\n4b. a rename marks the Ships rows for redrawing")
tail = P.offset(P.RENAME_TAIL)
check("the rename's tail calls the redraw stub",
      bytes(data[tail:tail + 9]), P.call_at(P.RENAME_TAIL, P.REDRAW_STUB) + b"\x90" * 4)
stub = P.offset(P.REDRAW_STUB)
check("which still runs the call it replaced",
      P.RENAME_TAIL_CALL in [P.REDRAW_STUB + i + 5 + struct.unpack_from(
          "<i", data, stub + i + 1)[0] for i in range(0x60) if data[stub + i] == 0xE8], True)
check("and the rename still updates the cached sun name first",
      struct.unpack_from("<i", data, P.offset(P.RENAME_STUB) + 6)[0] + P.RENAME_STUB + 10,
      P.SUN_NAME)

print("\n4c. a linked governor rule keeps its link")
entry = P.offset(P.RELINK)
check("the relink's entry jumps to the stub",
      bytes(data[entry:entry + 5]), P.jmp_at(P.RELINK, P.TARGET_STUB, 5)[:5])
stub = P.offset(P.TARGET_STUB)
jumps = [P.TARGET_STUB + i + 5 + struct.unpack_from("<i", data, stub + i + 1)[0]
         for i in range(0x30) if data[stub + i] in (0xE8, 0xE9)]
check("which clears the stale name or goes on with the relink",
      (P.CLEAR_NAME in jumps, P.RELINK_REST in jumps), (True, True))

print("\n4d. changing the turrets keeps the defence's condition")
def calls_from(va, n):
    o = P.offset(va)
    return {va + i + 5 + struct.unpack_from("<i", data, o + i + 1)[0]
            for i in range(n) if data[o + i] in (0xE8, 0xE9)}
sites = [P.PD_DEC, P.PD_ERASE] + list(P.PD_ADD)
check("every count change goes through a stub",
      all(calls_from(va, 1) and min(calls_from(va, 1)) >= P.PD_STUB for va in sites), True)
check("which still change the count",
      (P.ERASE_FACILITY in calls_from(P.PD_STUB + 0x90, 0x30),
       P.FACILITY_COUNT in calls_from(P.PD_STUB + 0xC0, 0x30)), (True, True))
check("and the units come from the planet's defence virtual",
      struct.unpack_from("<I", data, P.offset(P.PD_STUB) + 0x21)[0], P.UNITS_SLOT)

print("\n4e. the developers' Next Turn key command does nothing")
at = P.offset(P.NEXT_TURN_KEY)
check("it returns at its entry", bytes(data[at:at + 1]), b"\xC3")
check("and only its first byte changes", len(P.space_next_turn()[0][2]), 1)
routine = P.offset(0x0056DE20)
check("the routine it jumps into is as it was, since the turn timer calls it",
      bytes(data[routine:routine + 3]), b"\x83\xEC\x18")

print("\n5. the main window opens at Robert's size")
check("on a large screen", W.size_for(3440, 1440), (W.WANT_W, W.WANT_H))
check("shrunk to fit a small one", W.size_for(1366, 768), (1266, 668))
check("never below the original", W.size_for(800, 600), (W.BASE_W, W.BASE_H))

print("\n6. it stacks with the patches the build runs")
work = tempfile.mkdtemp(prefix="originalbugs_")
try:
    py = sys.executable
    for name in CLIENTS:
        out = os.path.join(work, name)
        steps = [["patch_launch_messages.py", "--source", name, "--out", out]]
        steps += [[s, "--source", out, "--out", out] for s in (
            "patch_window_size.py", "patch_save_message.py", "patch_notes_label.py")]
        if name == "CosmicSupremacy.exe":
            steps.append(["patch_tutorial.py", "--source", out, "--out", out])
        if name == "CosmicSupremacy_Resurgence.exe":
            steps.append(["patch_civ_name.py", "--source", out, "--out", out])
        if name == "CosmicSupremacy_TestBed.exe":
            steps += [[s, "--source", out, "--out", out] for s in (
                "patch_status_bar.py", "patch_scan_online.py")]
        steps.append(["patch_original_bugs.py", "--source", out, "--out", out])
        codes = [subprocess.run([py, os.path.join(TOOLS, s[0])] + s[1:],
                                capture_output=True, text=True).returncode
                 for s in steps]
        check(f"{name}: the build's chain runs", codes, [0] * len(steps))
        with open(out, "rb") as f:
            staged = f.read()
        check("    and leaves every fix patched",
              {n: P.state(staged, f) for n, f in P.FIXES.items()},
              {n: "patched" for n in P.FIXES})
finally:
    shutil.rmtree(work, ignore_errors=True)

print()
if fails:
    print(f"FAILURES: {fails}")
    sys.exit(1)
print("ALL PASSED")
