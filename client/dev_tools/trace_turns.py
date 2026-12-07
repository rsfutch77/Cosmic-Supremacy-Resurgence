"""
trace_turns.py: record the real client's state every turn
==========================================================
    python trace_turns.py 100 --out trace.jsonl [--secs 4] [--settle 1.5]
                          [--owner DemoPlayer] [--meta "galaxy=gov_assigned.dat"]

Runs the game for N turns at a short turn length. When the turn counter moves
it waits `settle` seconds, so the governors have run, then snapshots every
colonised planet of `--owner` and appends one JSON line:

    {"turn": 7, "planets": [{"id", "name", "jobs", "pop", "max_pop", "food",
     "food_rate", "production", "building", "progress", "selected", "recruit",
     "facilities", "military", "space"}]}

Shortening the turn length ends turn 1 at once, so a trace usually runs 0, 2, 3 and\nso on: the step from 0 to 2 is two ticks. The first line is the header, {"meta": {...}}. The traces are the reference a
simulated governor has to reproduce. Turn length must stay longer than the
snapshot, so the default is 4 s.
"""
import contextlib
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'ai_player'))

import advance_turns as at                                       # noqa: E402
from client_proc import find_pid                                 # noqa: E402


def option(args, name, cast, default):
    v = at.option(args, name, cast)
    return default if v is None else v


def snapshot(owner):
    import gamestate as gs
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        s = gs.Snapshot()
    rows = []
    for p in s.planets:
        if not p.colonised or not str(p.owner).split("'")[1:2] == [owner]:
            continue
        rows.append(dict(
            id=p.id, name=p.planet_name, jobs={str(k): v for k, v in sorted(p.jobs.items())},
            pop=sum(p.jobs.values()), max_pop=p.max_pop, food=p.food,
            food_rate=p.food_rate, production=p.production,
            building=bool(p.building_now), progress=p.build_progress,
            selected=p.selected_building, recruit=p.recruitment,
            facilities={str(k): v for k, v in sorted(p.facilities.items())},
            military=p.military, space=p.space))
    civ = next((c for c in s.civs if c.civ_name == owner), None)
    ships = [dict(design=sh.design.design_name if sh.design else None,
                  orbit=sh.orbiting.id if sh.orbiting else None,
                  crew=len(sh.crew))
             for sh in s.ships if civ is not None and sh.owner is civ]
    if rows:
        rows[0]['civ'] = dict(cash=civ.cash if civ else None,
                              stocks={str(k): v for k, v in sorted(civ.stocks.items())} if civ else None,
                              ships=ships)
    return s.turn, rows


def main():
    args = sys.argv[1:]
    out = option(args, '--out', str, 'trace.jsonl')
    secs = option(args, '--secs', int, 4)
    settle = option(args, '--settle', float, 1.5)
    owner = option(args, '--owner', str, 'DemoPlayer')
    meta = {}
    while '--meta' in args:
        k, _, v = at.option(args, '--meta', str).partition('=')
        meta[k] = v
    want = int(args[0]) if args else 50

    pid, name = find_pid()
    if not pid:
        sys.exit('ERROR: CosmicSupremacy not found. Launch the game first.')
    h = at.kernel32.OpenProcess(at.PROCESS_VM_READ | at.PROCESS_VM_WRITE
                                | at.PROCESS_VM_OPERATION
                                | at.PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        sys.exit(f'ERROR: could not open PID {pid}')
    original = at.rd32(h, at.TURNLENGTH_ADDR)
    hold = original if original not in (secs, None) else at.DEFAULT_LENGTH
    start = at.rd32(h, at.TURN_COUNTER)
    target = start + want
    meta.update(owner=owner, start_turn=start, turns=want, secs=secs)
    print(f'attached to {name} (pid {pid}); turn {start}, recording {want} turns to {out}')

    got = 0
    with open(out, 'w', encoding='utf-8') as f:
        f.write(json.dumps({'meta': meta}) + '\n')
        t0, rows = snapshot(owner)
        f.write(json.dumps({'turn': t0, 'planets': rows}) + '\n')
        f.flush()
        last = start
        try:
            at.wr32(h, at.TURNLENGTH_ADDR, secs)
            quiet = time.time()
            while True:
                time.sleep(at.POLL)
                now = at.rd32(h, at.TURN_COUNTER)
                if now is None:
                    print('lost the process')
                    break
                if now != last:
                    if now - last > 1:
                        print(f'  missed turns {last + 1} to {now - 1}')
                    last, quiet = now, time.time()
                    if at.rd32(h, at.TURNLENGTH_ADDR) != secs:
                        at.wr32(h, at.TURNLENGTH_ADDR, secs)
                    time.sleep(settle)
                    t, rows = snapshot(owner)
                    f.write(json.dumps({'turn': t, 'planets': rows}) + '\n')
                    f.flush()
                    got += 1
                    if got % 10 == 0:
                        print(f'  turn {t} ({got}/{want})')
                    if now >= target:
                        break
                if time.time() - quiet > max(secs * 6, 60):
                    print(f'STALLED at turn {now}')
                    break
        except KeyboardInterrupt:
            print('interrupted')
        finally:
            print(f'turn length left at {at.lengthen(h, hold)}s')
            at.kernel32.CloseHandle(h)
    print(f'recorded {got} turns')


if __name__ == '__main__':
    main()

