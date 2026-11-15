"""
How fast the simulator runs a training game, against the speed target in
docs/Fast_Sim_Plan.md.

    py -3.14 -m sim.bench [turns]

Times the tick alone and the scripted roles alone, per turn, on the Single
Player galaxy and on drawn galaxies of 2 to 4 civs, every civ playing a war
strategy.
"""
import statistics
import sys
import time

from . import galaxies
from . import sweep
from .env import Env

TURNS = 300
PLAN = 'expand/hulls > war@120'
TICK_TARGET_MS = 5.0                # a tick in place, on a galaxy of up to 250 planets
GAME_TARGET_S = 2.0                 # a whole training game on one core, roles included


def game(g0, turns):
    """(seconds in the tick per turn, seconds in the roles per turn, planets)."""
    plans = sweep.strategies()
    env = Env(g0, horizon=turns, observe=False, reward=False)
    env.reset()
    sides = {c: sweep.make(PLAN, c, plans) for c in sorted(g0.civs)}
    tick = roles = 0.0
    for _t in range(turns):
        t0 = time.perf_counter()
        orders = {c: s.act(env.g) for c, s in sides.items()}
        t1 = time.perf_counter()
        env.step(orders)
        t2 = time.perf_counter()
        roles += t1 - t0
        tick += t2 - t1
    return tick / turns, roles / turns, len(g0.planets)


def main():
    turns = int(sys.argv[1]) if len(sys.argv) > 1 else TURNS
    rows = [('Single Player', game(galaxies.source(), turns))]
    for seed in range(8):
        g0 = galaxies.draw(seed)
        rows.append((galaxies.describe(g0), game(g0, turns)))
    for label, (tick, roles, planets) in rows:
        print(f'{label}: tick {1000 * tick:.2f} ms, roles {1000 * roles:.2f} ms a turn, '
              f'{turns * (tick + roles):.1f} s a game')
    per_game = [turns * (t + r) for _l, (t, r, _p) in rows]
    worst_tick = max(1000 * t for _l, (t, _r, p) in rows if p <= 250)
    print(f'median game {statistics.median(per_game):.1f} s (target {GAME_TARGET_S} s), '
          f'slowest tick on up to 250 planets {worst_tick:.2f} ms (target {TICK_TARGET_MS} ms)')


if __name__ == '__main__':
    main()
