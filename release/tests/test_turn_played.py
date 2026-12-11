"""
test_turn_played.py: a sent turn shows as played on the Galaxies page at once
    server\\.venv\\Scripts\\python.exe release\\tests\\test_turn_played.py

The turn loop's `submitted` event marks the followed galaxy's row "turn played"
without waiting for the next listing.

Headless: the Launcher is built without __init__, against a FakeView.
"""
import os
import queue
import sys
import types

import pathlib
REPO = str(pathlib.Path(__file__).resolve().parents[2])
sys.path.insert(0, os.path.join(REPO, "release"))
sys.path.insert(0, os.path.join(REPO, "server"))

import launcher as L                                            # noqa: E402
from fake_view import FakeView                                  # noqa: E402

fails = []


def check(label, got, want):
    ok = want(got) if callable(want) else got == want
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: {got!r}")
    if not ok:
        fails.append(label)


def row(gid="sandbox", turn=14):
    return types.SimpleNamespace(id=gid, turn=turn)


def bare(page="galaxies", rows=(), submitted=None):
    """A Launcher with no window, recording draws and listings."""
    app = object.__new__(L.Launcher)
    app.view = FakeView()
    app.msgs = queue.Queue()
    app.page = page
    app.games_rows = list(rows)
    app.games_extra = {} if submitted is None else {"submitted": submitted}
    app.mp_civ = "DemoPlayer"
    app.mp_playing = {"id": "sandbox", "name": "Sandbox", "store": "x"}
    app.mp_store = "x"
    app.mp_capture = None
    app.mp_sending = False
    app.mp_turn_open = True
    app.mp_reopening = False
    app.mp_closed = False
    app.mp_log_offered = True
    app.said = []
    app.say_threadsafe = app.said.append
    app.drawn = 0
    app.listed = 0
    app._draw_galaxies = lambda: setattr(app, "drawn", app.drawn + 1)
    app.refresh_games = lambda: setattr(app, "listed", app.listed + 1)
    return app


def queued(app):
    out = []
    while not app.msgs.empty():
        out.append(app.msgs.get_nowait())
    return out


print("\n1. the turn loop's submission reaches the UI thread")
app = bare()
app._mp_state("submitted", turn=14, civ="DemoPlayer", final=False)
check("a submission posts the followed galaxy and its turn",
      [m for m in queued(app) if m[0] == "__mp_played__"],
      [("__mp_played__", "sandbox", 14)])
app = bare()
app.mp_playing = None
app._mp_state("submitted", turn=14, civ="DemoPlayer", final=True)
check("with no galaxy followed nothing is posted",
      [m for m in queued(app) if m[0] == "__mp_played__"], [])

print("\n2. the row reads turn played without a listing")
app = bare(rows=[row(), row("crowded")],
           submitted={"sandbox": False, "crowded": False})
app._on_mp_played("sandbox", 14)
check("the followed galaxy is marked played",
      app.games_extra["submitted"], {"sandbox": True, "crowded": False})
check("and the page is repainted", app.drawn, 1)
check("and nothing is listed again", app.listed, 0)
check("so the cell reads turn played",
      L._you_text(types.SimpleNamespace(id="sandbox", joined=True,
                                        status="open"),
                  types.SimpleNamespace(submitted=app.games_extra["submitted"],
                                        recs={})),
      "turn played")
app._on_mp_played("sandbox", 14)
check("a second upload of the same turn repaints nothing", app.drawn, 1)

app = bare(rows=[row()])
app._on_mp_played("sandbox", 14)
check("a listing that never read the readout is given one",
      app.games_extra.get("submitted"), {"sandbox": True})

print("\n3. a listing from another turn is listed again")
app = bare(rows=[row(turn=13)], submitted={"sandbox": True})
app._on_mp_played("sandbox", 14)
check("the readout is not written against the wrong turn",
      app.games_extra["submitted"], {"sandbox": True})
check("the galaxies are listed again", app.listed, 1)
check("and nothing is drawn from the stale listing", app.drawn, 0)

print("\n4. off the Galaxies page the readout waits for the page")
app = bare(page="home", rows=[row()], submitted={"sandbox": False})
app._on_mp_played("sandbox", 14)
check("the readout is still updated", app.games_extra["submitted"],
      {"sandbox": True})
check("but nothing is drawn", app.drawn, 0)
app = bare(page="home", rows=[row(turn=13)])
app._on_mp_played("sandbox", 14)
check("and nothing is listed", app.listed, 0)

print("\n5. nothing to mark")
app = bare(rows=[row("crowded")], submitted={})
app._on_mp_played("sandbox", 14)
check("a galaxy not in the listing changes nothing",
      (app.games_extra, app.drawn, app.listed), ({"submitted": {}}, 0, 0))
app = bare(rows=[row()], submitted={})
app._on_mp_played("sandbox", None)
check("a submission without a turn changes nothing",
      (app.games_extra, app.drawn, app.listed), ({"submitted": {}}, 0, 0))

print("\n5. the row follows the turn the game is playing (M8)")
import galaxy_directory                                         # noqa: E402
G = galaxy_directory.Galaxy
old = G("sandbox", "Sandbox", "open", 13, 1000.0, 3, True, "x")
other = G("other", "Other", "open", 13, 1000.0, 3, True, "y")
app = bare(rows=[old, other], submitted={"sandbox": True, "other": True})
app._on_mp_serving("sandbox", 14, 5000.0)
check("the followed row moves to the new turn and its deadline",
      (app.games_rows[0].turn, app.games_rows[0].deadline), (14, 5000.0))
check("and reads not played yet", app.games_extra["submitted"],
      {"sandbox": False, "other": True})
check("another galaxy's row is left alone", app.games_rows[1], other)
check("the list is drawn and asked for again", (app.drawn, app.listed),
      (1, 1))
app._on_mp_serving("sandbox", 14, 5000.0)
check("the same turn again changes nothing", (app.drawn, app.listed), (1, 1))
app._on_mp_serving("sandbox", 12, 5000.0)
check("and an older one never sets the row back", app.games_rows[0].turn, 14)

app = bare(page="home", rows=[old], submitted={})
app._on_mp_serving("sandbox", 14, None)
check("off the page the row still moves, keeping its deadline",
      (app.games_rows[0].turn, app.games_rows[0].deadline, app.drawn,
       app.listed), (14, 1000.0, 0, 0))

app = bare(rows=[], submitted={})
app.mp_turn, app.mp_deadline = 14, 5000.0
app.games_busy, app.games_again = True, False
app.data_dir = "."
L.record_join_answers = lambda *a: None
L.record_reclaims = lambda *a: None
app._on_games([old], {"submitted": {"sandbox": True}}, None)
check("a listing still on the old turn is brought to the game's",
      (app.games_rows[0].turn, app.games_extra["submitted"]), (14, {}))
newer = old._replace(turn=15)
app._on_games([newer], {"submitted": {"sandbox": False}}, None)
check("and one ahead of it is taken as listed",
      (app.games_rows[0].turn, app.games_extra["submitted"]),
      (15, {"sandbox": False}))
app.mp_playing = None
app._on_games([old], {}, None)
check("with no game followed, the listing is taken whole",
      app.games_rows[0].turn, 13)

print("\n6. a galaxy that now needs a newer build stops the loop (M12)")


class State:
    def __init__(self, state=None, fails=False):
        self.got, self.fails = state, fails

    def state(self):
        if self.fails:
            raise OSError("offline")
        return self.got


L.build_id = lambda: "0.9.1"
app = bare()
app.stopped = 0
app._stop_loop = lambda: setattr(app, "stopped", app.stopped + 1)
raised = State({"turn": 14, L.MIN_BUILD_KEY: "1.0.0"})
check("a minimum above this build stops the loop", app._mp_check_build(raised),
      True)
check("once", app.stopped, 1)
tag, store, problem, minimum = app.msgs.get_nowait()
check("and tells the window which galaxy and minimum",
      (tag, store is raised, minimum), ("__mp_too_old__", True, "1.0.0"))
check("in the words Join and Play already use", problem,
      L.version_problem("0.9.1", raised.got))
check("a galaxy this build plays is left alone",
      app._mp_check_build(State({"turn": 14, L.MIN_BUILD_KEY: "0.9.0"})),
      False)
check("a state that cannot be read changes nothing",
      app._mp_check_build(State(fails=True)), False)
check("and nothing more was stopped or said", (app.stopped, app.msgs.empty()),
      (1, True))

print()
print("turn played checks failed: " + ", ".join(fails) if fails
      else "turn played checks passed")
sys.exit(1 if fails else 0)
