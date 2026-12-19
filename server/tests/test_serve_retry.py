"""
test_serve_retry.py: a turn whose game did not open can be asked for again
==========================================================================
    python server\\tests\\test_serve_retry.py

When `serve` fails, `follow` waits for the next turn. A reopen request (the
launcher's Play) made during that wait serves the turn again; one made before
the failure does not.

`launch` says what it saw when the client never comes up: a client that
exited, or the last check that did not pass. Its lines go to `LOG_SINK`.

Nothing here starts or stops a client: `serve`, `close`, the process list,
`Popen` and the state reader are replaced.
"""
import os
import sys
import tempfile
import threading
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'), os.path.join(ROOT, 'server', 'dev_tools'),
          os.path.join(ROOT, 'client', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import game_cycle as gc                                          # noqa: E402
import player_turn                                               # noqa: E402
from turn_store import TurnStore                                 # noqa: E402

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def fresh_store(turn=2):
    root = tempfile.mkdtemp(prefix='serve_retry_')
    s = TurnStore(root)
    s.start(b'BASE' * 64, ['DemoPlayer', 'Neighbor'], turn_seconds=1800,
            turn=turn)
    return s


def run_follow(on_serve, on_sleep, max_serves=3, max_sleeps=400, close=None):
    """Run `follow` with every serve failing. Returns (serves, kinds, lines).

    `on_serve(n)` runs inside the n-th serve, before it raises. `on_sleep(n)`
    runs on each of the loop's sleeps. The loop stops after `max_serves`
    serves or `max_sleeps` sleeps.
    """
    s = fresh_store()
    reopen = threading.Event()
    serves, kinds, lines = [], [], []
    now = [1_000_000.0]
    sleeps = [0]

    def serve(blob, civ, **kw):
        serves.append(blob)
        on_serve(len(serves), reopen)
        raise SystemExit('client did not become readable within 180s')

    def sleep(seconds):
        sleeps[0] += 1
        now[0] += max(seconds, 0.01)
        on_sleep(sleeps[0], reopen)

    def stop():
        return len(serves) >= max_serves or sleeps[0] >= max_sleeps

    kept = (player_turn.serve, player_turn.close)
    player_turn.serve = serve
    player_turn.close = close or (lambda force=False: None)
    try:
        player_turn.follow(s, 'Neighbor', poll=0.01, poll_max=5.0, stop=stop,
                           reopen=reopen,
                           on_state=lambda kind, **f: kinds.append(kind),
                           log=lines.append, clock=lambda: now[0],
                           sleep=sleep)
    finally:
        player_turn.serve, player_turn.close = kept
    return serves, kinds, lines


def test_retry():
    print('a reopen request after a failed serve')

    def ask_once(n, reopen):
        if n == 5:
            reopen.set()

    serves, kinds, lines = run_follow(lambda n, r: None, ask_once)
    check('the turn is served three times: first, auto retry, asked',
          len(serves), 3)
    check('the same turn each time', serves[0] == serves[1] == serves[2], True)
    check('the first failure is retried by the loop itself',
          any('trying the game once more' in x for x in lines), True)
    check('the loop says it is reopening',
          kinds, lambda _: 'reopening' in kinds
          and kinds.index('serve_failed') < kinds.index('reopening'))
    check('and logs that the player asked',
          any('opening the game again, you asked' in x for x in lines), True)

    print('a reopen request made while the game was loading')
    serves, kinds, _ = run_follow(lambda n, r: r.set(), lambda n, r: None,
                                  max_sleeps=200)
    check('is not taken as a request to retry: only the one auto retry',
          len(serves), 2)
    check('and the turn is not retried a second time on its own',
          kinds.count('reopening'), 1)

    print('a failed serve')
    shut = []
    _, _, lines = run_follow(lambda n, r: None, lambda n, r: None,
                             max_serves=1,
                             close=lambda force=False: shut.append(force))
    check('closes the client by force', shut[:1], [True])

    def refuses(force=False):
        raise SystemExit('the client is held by pid 1')

    _, _, lines = run_follow(lambda n, r: None, lambda n, r: None,
                             max_serves=1, close=refuses)
    check('logs a refusal to close instead of hiding it',
          any('could not close the client, the client is held by pid 1' in x
              for x in lines), True)


def test_hold():
    print('a game the launcher started holds the next serve')
    s = fresh_store()
    serves, kinds = [], []
    now = [1_000_000.0]
    sleeps = [0]

    def serve(blob, civ, **kw):
        serves.append(sleeps[0])
        raise SystemExit('stop here')

    def sleep(seconds):
        sleeps[0] += 1
        now[0] += max(seconds, 0.01)

    kept = (player_turn.serve, player_turn.close)
    player_turn.serve = serve
    player_turn.close = lambda force=False: None
    try:
        player_turn.follow(s, 'Neighbor', poll=0.01, stop=lambda: bool(serves),
                           hold=lambda: sleeps[0] < 10,
                           on_state=lambda kind, **f: kinds.append(kind),
                           log=lambda *a: None, clock=lambda: now[0],
                           sleep=sleep)
    finally:
        player_turn.serve, player_turn.close = kept
    check('the loop reports the hold first', kinds[:1], ['held'])
    check('and serves only once the game has closed',
          serves, lambda got: len(got) == 1 and got[0] >= 10)


def run_waiting(wait_for_play, plan, max_serves=3, max_sleeps=600):
    """`follow` on turn 2 with every serve failing; `plan` maps a sleep count
    to 'publish' (the next turn) or 'play' (Play). Returns
    ([(served turn, sleeps by then)], [(kind, turn)], lines)."""
    s = fresh_store()
    reopen = threading.Event()
    serves, kinds, lines = [], [], []
    now = [1_000_000.0]
    sleeps = [0]

    def serve(blob, civ, **kw):
        serves.append((s.current()[0], sleeps[0]))
        raise SystemExit('client did not become readable within 180s')

    def sleep(seconds):
        sleeps[0] += 1
        now[0] += max(seconds, 0.01)
        step = plan.get(sleeps[0])
        if step == 'publish':
            turn = s.current()[0] + 1
            s.publish(turn, b'T%d' % turn * 64)
        elif step == 'play':
            reopen.set()

    def stop():
        return len(serves) >= max_serves or sleeps[0] >= max_sleeps

    kept = (player_turn.serve, player_turn.close)
    player_turn.serve = serve
    player_turn.close = lambda force=False: None
    try:
        player_turn.follow(s, 'Neighbor', poll=0.01, poll_max=5.0, stop=stop,
                           reopen=reopen, wait_for_play=wait_for_play,
                           on_state=lambda kind, **f: kinds.append(
                               (kind, f.get('turn'))),
                           log=lines.append, clock=lambda: now[0],
                           sleep=sleep)
    finally:
        player_turn.serve, player_turn.close = kept
    return serves, kinds, lines


def test_wait_for_play():
    print('a launcher left running opens a new turn only on Play')
    serves, kinds, lines = run_waiting(
        True, {20: 'publish', 60: 'publish', 100: 'play'})
    check('the turn the loop started on is served at once, and retried once',
          [t for t, _ in serves[:2]], [2, 2])
    check('a published turn is not served until Play',
          serves[2:], lambda got: len(got) == 1 and got[0][1] >= 100)
    check('Play serves the newest turn, not the one first reported ready',
          serves[2][0] if len(serves) > 2 else None, 4)
    check('each new turn is reported ready once',
          [t for k, t in kinds if k == 'ready'], [3, 4])
    check('and the log says Play opens it',
          any('turn 3: ready, the game opens when you press Play' in x
              for x in lines), True)

    print('the same loop without wait_for_play, as the command line runs it')
    serves, kinds, _ = run_waiting(False, {20: 'publish'})
    check('serves the published turn by itself',
          [t for t, _ in serves], [2, 2, 3])
    check('and reports nothing ready', [k for k, _ in kinds if k == 'ready'],
          [])


class Proc:
    def __init__(self, code):
        self.pid, self.code = 4242, code

    def poll(self):
        return self.code


def run_launch(code, clients, snap, timeout=2):
    """`launch` against a fake client. Returns (refusal, logged lines)."""
    tmp = tempfile.mkdtemp(prefix='serve_retry_')
    dat = os.path.join(tmp, 'serve.dat')
    with open(dat, 'wb') as f:
        f.write(b'x')
    lines = []
    calls = {'n': 0}

    def pids():
        calls['n'] += 1
        # The first read is the "already running" check.
        return [] if calls['n'] == 1 else list(clients)

    fake_gs = types.ModuleType('gamestate')

    def snapshot():
        if isinstance(snap, Exception):
            raise snap
        return snap
    fake_gs.Snapshot = snapshot
    fake_gs.resolve_civ = lambda s, name, quiet=False: getattr(s, 'civ', None)

    kept = (gc.client_pids, gc.take_client_lock, gc.release_client_lock,
            gc.record_client, gc.resolve_exe, gc.subprocess.Popen,
            sys.modules.get('gamestate'), gc.LOG_SINK)
    gc.client_pids = pids
    gc.take_client_lock = lambda *a, **k: True
    gc.release_client_lock = lambda: None
    gc.record_client = lambda pid: None
    gc.resolve_exe = lambda exe: dat
    gc.subprocess.Popen = lambda *a, **k: Proc(code)
    sys.modules['gamestate'] = fake_gs
    gc.LOG_SINK = lines.append
    try:
        gc.launch(dat, timeout=timeout)
        return None, lines
    except SystemExit as exc:
        return str(exc), lines
    finally:
        (gc.client_pids, gc.take_client_lock, gc.release_client_lock,
         gc.record_client, gc.resolve_exe, gc.subprocess.Popen, gs,
         gc.LOG_SINK) = kept
        if gs is None:
            sys.modules.pop('gamestate', None)
        else:
            sys.modules['gamestate'] = gs


def test_launch():
    print('a client that exits before the process list sees it')
    why, lines = run_launch(code=3, clients=[], snap=None)
    check('is reported as exiting, not as a slow load',
          why or '', lambda _: 'exited (code 3)' in (why or ''))
    check('the launch line goes to the sink',
          any('launching' in x for x in lines), True)

    print('a client that runs but never loads the galaxy')
    civ = types.SimpleNamespace(civ_name='Neighbor')
    snap = types.SimpleNamespace(civ=civ, suns=[1] * 5, turn=2, designs=[],
                                 owned_planets=lambda c: [1])
    why, lines = run_launch(code=None, clients=[4242], snap=snap)
    check('times out with the last look',
          why or '', lambda _: 'last look: 5 sun(s) loaded, want 11'
          in (why or ''))
    check('and says the client was running',
          any('client running (pid 4242)' in x for x in lines), True)

    print('a client whose state cannot be read')
    why, _ = run_launch(code=None, clients=[4242], snap=OSError('denied'))
    check('names the read failure',
          why or '', lambda _: 'could not be read (OSError)' in (why or ''))

    print('a client that never appears')
    why, _ = run_launch(code=None, clients=[], snap=None)
    check('says so',
          why or '', lambda _: 'never appeared' in (why or ''))


def test_timeouts():
    print('a process list that stalls')
    import subprocess
    calls = []

    def run(cmd, **kw):
        calls.append((cmd[0], kw.get('timeout')))
        if cmd[0] == 'powershell':
            raise subprocess.TimeoutExpired(cmd, kw['timeout'])
        rows = ['"CosmicSupremacy_Player.exe","111","Console","1","1 K"',
                '"CosmicSupremacyLauncher.exe","222","Console","1","1 K"',
                '"explorer.exe","333","Console","1","1 K"']
        out = chr(10).join(rows)
        return types.SimpleNamespace(stdout=out)

    kept = (gc.subprocess.run, gc.LOG_SINK)
    gc.subprocess.run, gc.LOG_SINK = run, lambda m: None
    try:
        pids = gc.client_pids()
        gc.subprocess.run = lambda cmd, **kw: (
            calls.append((cmd[0], kw.get('timeout'))),
            (_ for _ in ()).throw(subprocess.TimeoutExpired(cmd, 1))
            if cmd[0] == 'powershell' else None)[1]
        calls.clear()
        gc._kill(111)
    finally:
        gc.subprocess.run, gc.LOG_SINK = kept
    check('is read from tasklist, without the launcher', pids, [111])
    check('every query carries a timeout',
          all(t for _, t in calls), True)
    check('a stalled kill falls back to taskkill',
          [c for c, _ in calls], ['powershell', 'taskkill'])


if __name__ == '__main__':
    test_timeouts()
    test_retry()
    test_hold()
    test_wait_for_play()
    test_launch()
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    if FAIL:
        for n in FAIL:
            print('  FAILED:', n)
    sys.exit(1 if FAIL else 0)
