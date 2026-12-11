"""
Stopping the opponent leaves nothing in TEMP.

The frozen opponent is an outer process that unpacks Python to TEMP and an
inner one that plays. Only the outer one deletes the copy, and only once the
inner one has exited, so the launcher ends the inner one first.

Needs nothing running for the stand-in checks; the last check starts a real
two-process tree (cmd starting ping) and ends its inner process.
"""
import os
import pathlib
import subprocess
import sys
import time

REPO = str(pathlib.Path(__file__).resolve().parents[2])
sys.path.insert(0, os.path.join(REPO, "release"))
import launcher as L

fails = []


def check(label, got, want):
    ok = want(got) if callable(want) else got == want
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: {got!r}")
    if not ok:
        fails.append(label)


class Proc:
    """A stand-in opponent: exits after `exits_after` waits, or never."""

    def __init__(self, exits_after=None, ends_with_inner=False):
        self.pid = 4242
        self.waits, self.exits_after = 0, exits_after
        self.ends_with_inner, self.inner_gone = ends_with_inner, False
        self.terminated = self.killed = False

    def wait(self, timeout=None):
        self.waits += 1
        if self.terminated or self.killed:
            return 1
        if self.ends_with_inner and self.inner_gone:
            return 0
        if self.exits_after is not None and self.waits >= self.exits_after:
            return 0
        raise subprocess.TimeoutExpired("ai", timeout)

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


print("1. an opponent that exits on its own is left alone")
p, ended = Proc(exits_after=1), []
check("it says it exited", L.end_ai(p, children=lambda pid: [7],
                                    terminate=ended.append), "exited")
check("no process was ended", (ended, p.terminated), ([], False))

print("2. one still running has its inner process ended, not its outer one")
p, ended = Proc(ends_with_inner=True), []


def end_inner(pid):
    ended.append(pid)
    p.inner_gone = True


check("it says it stopped",
      L.end_ai(p, children=lambda pid: [7, 8] if pid == 4242 else [],
               terminate=end_inner), "stopped")
check("both inner processes were ended", ended, [7, 8])
check("the outer one was left to clean up", (p.terminated, p.killed),
      (False, False))

print("3. with no inner process, or an outer one that hangs, the old stop")
p = Proc()
check("no inner process: killed", L.end_ai(p, children=lambda pid: [],
                                           terminate=lambda pid: None),
      "killed")
check("the outer one was terminated", p.terminated, True)
p = Proc()
check("outer one hangs after its inner one ends: killed",
      L.end_ai(p, grace=0, cleanup=0, children=lambda pid: [7],
               terminate=lambda pid: None), "killed")
check("the outer one was terminated", p.terminated, True)

if os.name == "nt":
    print("4. a real process tree: the inner process is found and ended")
    outer = subprocess.Popen(["cmd", "/c", "ping -n 30 127.0.0.1 >nul"],
                             creationflags=L.CREATE_NO_WINDOW)
    try:
        inner = []
        for _ in range(50):
            inner = L.child_pids(outer.pid)
            if inner:
                break
            time.sleep(0.1)
        check("the outer process has an inner one", len(inner) >= 1, True)
        started = time.monotonic()
        how = L.end_ai(outer, grace=0.5)
        check("ending the inner one lets the outer one exit by itself", how,
              "stopped")
        check("well before ping would have finished",
              time.monotonic() - started < 10, True)
    finally:
        if outer.poll() is None:
            outer.kill()

print()
print("all checks passed" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
