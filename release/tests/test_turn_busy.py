"""
test_turn_busy.py: Play greys out while a turn is sent and processed

    python release/tests/test_turn_busy.py

While the followed galaxy's orders are going, every row's Play is drawn
disabled. Once they are sent, only the galaxies whose own turn is processing
grey out: the followed one by the loop's deadline, any other by its listed
deadline. Their "Next turn" cell reads "processing". Before the deadline a
player who closed the game early can still press Play to change their orders,
and a stopped or unreachable galaxy keeps Play, since the relay takes orders
until the turn changes. Headless, against a Launcher built without `__init__`.
"""
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "release"))
sys.path.insert(0, os.path.join(REPO, "server"))

import galaxy_directory                                         # noqa: E402
import launcher as L                                            # noqa: E402
from fake_view import FakeView                                  # noqa: E402

fails = []
dirs = []
FOUR_HOURS = 4 * 3600


def check(label, got, want):
    ok = want(got) if callable(want) else got == want
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: {got!r}")
    if not ok:
        fails.append(label)


def fresh_dir():
    d = tempfile.mkdtemp(prefix="busy_")
    dirs.append(d)
    return d


class Thread:
    def is_alive(self):
        return True


def row(gid, joined=True, status="open", deadline=None):
    return galaxy_directory.Galaxy(
        gid, gid.title(), status, 4,
        time.time() + 3600 if deadline is None else deadline, 3, joined,
        f"C:\\g\\{gid}", turn_seconds=FOUR_HOURS)


def app(**over):
    """Following "sandbox" with the game closed and the turn not yet due."""
    a = object.__new__(L.Launcher)
    a.mp_thread = Thread()
    a.mp_playing = {"name": "Sandbox", "store": "C:\\g\\sandbox"}
    a.mp_client_gone = True
    a.mp_sending = False
    a.mp_waiting = True
    a.mp_reopening = False
    a.mp_deadline = time.time() + 600
    a.mp_turn_seconds = FOUR_HOURS
    a.mp_unreachable = None
    a.data_dir = fresh_dir()
    a.view = FakeView()
    a.page = "galaxies"
    a.games_rows = [row("sandbox"), row("frontier"), row("draco", joined=False)]
    a.games_extra, a.games_err, a.games_dir = {}, None, "relay"
    a.games_listed, a.games_stale, a.games_busy = time.time(), False, False
    a.games_recs = {}
    a.own_store = None
    a.sort_key, a.sort_desc = "name", False
    a.said = []
    a.say = a.said.append
    for k, v in over.items():
        setattr(a, k, v)
    return a


def drawn(a):
    L.Launcher._draw_galaxies(a)
    return {r.cells[0][0]: r for r in a.view.rows}


LEFT = [c.key for c in L.GALAXY_COLUMNS].index("left")


def left(r):
    return r.cells[LEFT][0]


print("1. when the followed turn counts as busy")
check("following nothing is never busy",
      app(mp_thread=None).turn_busy(), None)
check("with the game open it is not",
      app(mp_client_gone=False, mp_sending=True).turn_busy(), None)
check("closed early, before the deadline, Play still changes the orders",
      app().turn_busy(), None)
check("while the orders are going it is sending",
      app(mp_sending=True, mp_waiting=False).turn_busy(), L.TURN_SENDING)
due = time.time() - 30
check("past the deadline, waiting for the referee, it is processing",
      app(mp_deadline=due).turn_busy(), L.TURN_PROCESSING)
check("not while the game is reopening",
      app(mp_deadline=due, mp_reopening=True).turn_busy(), None)
check("not once the galaxy has stopped, which the relay still takes orders for",
      app(mp_deadline=time.time() - 2 * 3600).turn_busy(), None)
check("nor while the galaxy cannot be reached",
      app(mp_deadline=due, mp_unreachable=time.time() - 5).turn_busy(), None)
check("nor once it has closed",
      app(mp_deadline=due, mp_closed=True).turn_busy(), None)

print("\n2. only the processing galaxy's Play greys out")
a = app(mp_deadline=due)
by_name = drawn(a)
check("the followed galaxy's Play is greyed out",
      (by_name["Sandbox"].action, by_name["Sandbox"].enabled,
       by_name["Sandbox"].on_action), ("Play", False, None))
check("another galaxy with time left keeps Play",
      (by_name["Frontier"].enabled, by_name["Frontier"].on_action is not None),
      (True, True))
check("a View is left live", (by_name["Draco"].action,
                              by_name["Draco"].enabled,
                              by_name["Draco"].on_action is not None),
      ("View", True, True))
check("the line under the table names the galaxy",
      a.view.hint, L.processing_hint(["Sandbox"]))
a = app(mp_sending=True, mp_waiting=False)
by_name = drawn(a)
check("while sending every Play is greyed out",
      [by_name[n].enabled for n in ("Sandbox", "Frontier")], [False, False])
check("and the line says the turn is being sent",
      a.view.hint, L.TURN_SENDING_HINT)
a = app()
L.Launcher._draw_galaxies(a)
check("before the deadline Play is live",
      [r.enabled for r in a.view.rows], [True, True, True])
check("and the line says nothing about processing",
      a.view.hint in (L.TURN_SENDING_HINT, L.processing_hint(["Sandbox"])),
      False)

print("\n3. a galaxy nobody is following greys out by its listed deadline")
rows = [row("sandbox"), row("frontier", deadline=due),
        row("draco", joined=False, deadline=due),
        row("lapsed", deadline=time.time() - 2 * 3600)]
a = app(mp_thread=None, games_rows=rows)
by_name = drawn(a)
check("its Play is greyed out", (by_name["Frontier"].enabled,
                                 by_name["Frontier"].on_action), (False, None))
check("and its next turn reads processing", left(by_name["Frontier"]),
      "processing")
check("a galaxy the player is not in reads processing too",
      left(by_name["Draco"]), "processing")
check("and keeps its View", by_name["Draco"].enabled, True)
check("a stopped galaxy keeps Play", by_name["Lapsed"].enabled, True)
check("and reads time is up", left(by_name["Lapsed"]), "time is up")
check("a galaxy with time left keeps Play", by_name["Sandbox"].enabled, True)
check("the line names the processing galaxy",
      a.view.hint, L.processing_hint(["Frontier"]))
a = app(mp_thread=None, games_rows=rows, games_stale=True)
check("a failed listing cannot say it is processing",
      drawn(a)["Frontier"].enabled, True)
a = app(mp_thread=None, games_rows=rows,
        games_listed=time.time() - L.STALL_FLOOR - 60)
check("nor can an old one", drawn(a)["Frontier"].enabled, True)

print("\n4. Play comes back without a new listing")
a = app()
L.Launcher._draw_galaxies(a)
a.mp_deadline = due
L.Launcher._tick_clocks(a)
check("the followed deadline passing greys its own row on the next tick",
      {r.cells[0][0]: r.enabled for r in a.view.rows},
      {"Draco": True, "Frontier": True, "Sandbox": False})
a.mp_waiting = False
a.mp_client_gone = False
L.Launcher._tick_clocks(a)
check("and the next turn opening brings it back",
      [r.enabled for r in a.view.rows], [True, True, True])
a = app(mp_thread=None)
L.Launcher._draw_galaxies(a)
a.games_rows = [row("sandbox"), row("frontier", deadline=due),
                row("draco", joined=False)]
L.Launcher._tick_clocks(a)
check("a listed deadline passing greys that row on the next tick",
      {r.cells[0][0]: r.enabled for r in a.view.rows},
      {"Draco": True, "Frontier": False, "Sandbox": True})

print("\n5. a processing galaxy is listed again sooner")
listed = []
a = app(mp_thread=None, games_rows=rows,
        games_listed=time.time() - L.PROCESSING_POLL_S - 5)
a.refresh_games = lambda: listed.append(1)
L.Launcher._draw_galaxies(a)
L.Launcher._tick_clocks(a)
check("a listing older than the poll is asked again", len(listed), 1)
listed.clear()
a = app(mp_thread=None, games_listed=time.time() - L.PROCESSING_POLL_S - 5)
a.refresh_games = lambda: listed.append(1)
L.Launcher._draw_galaxies(a)
L.Launcher._tick_clocks(a)
check("with nothing processing it waits for the slow poll", listed, [])

print("\n6. a press that raced the greying out does nothing")
a = app(mp_deadline=due)
played = []
a.play_galaxy = played.append
L.Launcher.on_row(a, a.games_rows[0], L.PLAY)
check("Play is not acted on", played, [])
check("and the log says why", a.said, lambda s: any("processing" in x
                                                    for x in s))
L.Launcher.on_row(a, a.games_rows[1], L.PLAY)
check("another galaxy plays meanwhile", len(played), 1)
a = app()
a.play_galaxy = played.append
L.Launcher.on_row(a, a.games_rows[0], L.PLAY)
check("before the deadline it plays", len(played), 2)

print("\n7. the clock ticks before the first listing")
a = app(games_rows=None)
L.Launcher._draw_galaxies(a)
try:
    L.Launcher._tick_clocks(a)
    raised = None
except Exception as exc:                                        # noqa: BLE001
    raised = repr(exc)
check("the Galaxies page open with nothing listed yet raises nothing",
      raised, None)
a = app()


def broken():
    raise RuntimeError("one pass fails")


a._watch_game_once = broken
try:
    L.Launcher._watch_game(a)
except RuntimeError:
    pass
check("a watcher pass that fails still sets up the next",
      a.view.timers, [(1000, a._watch_game)])

print("\n8. an open game holds every other galaxy's Play")
a = app(mp_client_gone=False, mp_client_seen=True)
by_name = drawn(a)
check("the followed galaxy keeps its Play", by_name["Sandbox"].enabled, True)
check("another galaxy's Play is greyed out",
      (by_name["Frontier"].enabled, by_name["Frontier"].on_action),
      (False, None))
check("a View is left live", by_name["Draco"].enabled, True)
check("the line under the table says to close the game",
      a.view.hint, L.game_open_hint("Sandbox"))
played = []
a.play_galaxy = played.append
L.Launcher.on_row(a, a.games_rows[1], L.PLAY)
check("a press that raced it plays nothing", played, [])
a = app(mp_client_gone=False, mp_client_seen=False)
check("a loop whose game is not up yet holds nothing",
      drawn(a)["Frontier"].enabled, True)
check("once the game is closed Play on another galaxy is back",
      drawn(app())["Frontier"].enabled, True)

for d in dirs:
    shutil.rmtree(d, ignore_errors=True)
print("\n" + ("ALL PASSED" if not fails else f"FAILURES: {fails}"))
sys.exit(1 if fails else 0)
