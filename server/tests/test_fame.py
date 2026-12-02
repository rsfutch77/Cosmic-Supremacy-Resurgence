"""
test_fame.py: Galaxy Fame, the galaxy types, and who keeps a seat
=================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_fame.py

The manual's rule (`server/fame.py`): a galaxy holds players * 20 *
(1 + rank * 0.25) points, shared by score and paid when it ends. Bots count
and are not paid. Only a Ranked galaxy pays; no type sets one yet, so the
payment is checked on a galaxy whose state is written Ranked by hand. A
Sandbox is the only galaxy that takes back an abandoned seat.
`galaxy_tool.py close` pays the Fame, `cs_server` answers
`getplayerfame` from the store.

Uses `fixtures/diplomacy/cs2` (GoodGuy 19022, BadGuy 3654, Ceti 3654) as a
folder galaxy. The relay's `/fame` route is checked in
`test_relay_function.py`.
"""
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools'),
          os.path.join(ROOT, 'client', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import save_parser as sp                                        # noqa: E402
import abandonment                                              # noqa: E402
import fame                                                     # noqa: E402
import galaxy_tool                                              # noqa: E402
import turn_store                                               # noqa: E402
from galaxy_directory import open_directory                     # noqa: E402

CS2 = os.path.join(HERE, 'fixtures', 'diplomacy', 'cs2.b64')
CIVS = ['GoodGuy', 'BadGuy', 'Ceti']
PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def tool(*argv):
    out = io.StringIO()
    try:
        code = galaxy_tool.main([str(a) for a in argv], out=out)
    except SystemExit as exc:
        code = exc.code
    return code, out.getvalue()


def start(root, gid, *extra):
    return tool(root, 'start', gid, '--blob', CS2,
                *sum([['--player', c] for c in CIVS], []), *extra)


def test_rule():
    print('the rule')
    check('three players hold 60 points', fame.pool(3), 60)
    check('a Rank 1 floor adds a quarter', fame.pool(4, rank=1), 100)
    check('a Rank 2 floor adds a half', fame.pool(4, rank=2), 120)

    blob = sp.load_any(CS2)
    check('scores come from the score list', fame.scores(blob),
          {'GoodGuy': 19022, 'BadGuy': 3654, 'Ceti': 3654})
    got = fame.shares(blob, {'civs': CIVS})
    check('they share the pool by score, rounded',
          got['points'], {'GoodGuy': 43, 'BadGuy': 8, 'Ceti': 8})
    got = fame.shares(blob, {'civs': CIVS, turn_store.BOTS_KEY: ['BadGuy']})
    check('a bot counts toward the pool and the total',
          (got['pool'], got['total']), (60, 26330))
    check('and is not paid',
          got['points'], {'GoodGuy': 43, 'Ceti': 8})
    got = fame.shares(blob, {'civs': ['GoodGuy', 'Ceti', 'Nobody']})
    check('a roster civ with no score row scores 0 and earns 0',
          got['points']['Nobody'], 0)
    check('a galaxy where nobody scored pays nothing',
          fame.shares(blob, {'civs': ['Nobody']})['points'], {'Nobody': 0})


def test_types(tmp):
    print('\nthe galaxy types')
    check('absent is Unranked', turn_store.galaxy_type({}), turn_store.UNRANKED)
    check('anything unknown is Unranked',
          turn_store.galaxy_type({turn_store.TYPE_KEY: 'ranked'}),
          turn_store.UNRANKED)
    check('a Sandbox reads as one',
          turn_store.galaxy_type({turn_store.TYPE_KEY: 'sandbox'}),
          turn_store.SANDBOX)

    root = os.path.join(tmp, 'types')
    os.makedirs(root)
    code, text = start(root, 'plain')
    store = open_directory(root).store('plain')
    check('a galaxy starts Unranked', (code, turn_store.galaxy_type(
        store.state())), (0, turn_store.UNRANKED))
    code, _ = start(root, 'box', '--type', 'sandbox')
    check('or a Sandbox when asked', turn_store.galaxy_type(
        open_directory(root).store('box').state()), turn_store.SANDBOX)
    code, text = tool(root, 'type', 'plain', 'sandbox', '--dry-run')
    check('a dry run of a type change writes nothing',
          (code, turn_store.galaxy_type(store.state())),
          (0, turn_store.UNRANKED))
    code, text = tool(root, 'type', 'plain', 'sandbox')
    check('the type is written and read back',
          (code, turn_store.galaxy_type(store.state()), 'now sandbox' in text),
          (0, turn_store.SANDBOX, True))
    code, _ = tool(root, 'type', 'plain', 'ranked')
    check('a type that does not exist is refused', code != 0)


def test_seats(tmp):
    print('\nwho keeps a seat')
    root = os.path.join(tmp, 'seats')
    os.makedirs(root)
    start(root, 'g', '--warn', 1, '--reclaim', 2)
    store = open_directory(root).store('g')
    turn = store.current()[0]
    blob = store.turn_blob(turn)
    calls = []
    real = abandonment.missed_streak
    abandonment.missed_streak = lambda *a, **k: 50
    real_reclaim = abandonment.reclaim
    abandonment.reclaim = lambda store, civ, blob, *a, **k: (
        calls.append(civ) or (blob, {'civ': civ}))
    lines = []
    try:
        abandonment.enforce(store, turn, blob, log=lines.append)
        check('an Unranked galaxy takes back no seat, however long missed',
              (calls, lines), ([], []))
        store.update_state({turn_store.TYPE_KEY: turn_store.SANDBOX})
        abandonment.enforce(store, turn, blob, log=lines.append)
        check('a Sandbox takes them back', sorted(calls), sorted(CIVS))
    finally:
        abandonment.missed_streak, abandonment.reclaim = real, real_reclaim


def test_award(tmp):
    print('\npaying Fame when a galaxy ends')
    root = os.path.join(tmp, 'award')
    os.makedirs(root)
    start(root, 'plain')
    plain = open_directory(root).store('plain')
    code, text = tool(root, 'close', 'plain', '--reason', 'Over.')
    check('an Unranked galaxy closes', (code, plain.is_closed()), (0, True))
    check('and pays nothing', (os.path.exists(os.path.join(root, fame.FAME_FILE)),
                               'Fame awarded' in text), (False, False))

    start(root, 'one')
    store = open_directory(root).store('one')
    store.update_state({turn_store.BOTS_KEY: ['BadGuy'],
                        turn_store.TYPE_KEY: fame.RANKED})
    before = os.listdir(root)
    code, text = tool(root, 'close', 'one', '--reason', 'Over.', '--dry-run')
    check('a dry run of a close shows the Fame',
          (code, 'GoodGuy' in text and 'fame   43' in text), (0, True))
    check('and pays none', os.listdir(root), before)

    code, text = tool(root, 'close', 'one', '--reason', 'Over.')
    check('the close pays it', (code, 'Fame awarded' in text), (0, True))
    check('to each player', (fame.fame_of(store, 'GoodGuy'),
                             fame.fame_of(store, 'Ceti')), (43, 8))
    check('and not the bot', fame.fame_of(store, 'BadGuy'), 0)
    check('the bot is named as not paid', 'a bot, not paid' in text)

    fame.award(store)
    check('awarding the same galaxy again changes nothing',
          fame.fame_of(store, 'GoodGuy'), 43)

    start(root, 'two')
    open_directory(root).store('two').update_state(
        {turn_store.TYPE_KEY: fame.RANKED})
    tool(root, 'close', 'two', '--reason', 'Over.')
    check('a second galaxy adds to the total',
          fame.fame_of(store, 'GoodGuy'), 86)
    check('and a player new to Fame starts from it',
          fame.fame_of(store, 'BadGuy'), 8)

    start(root, 'box', '--type', 'sandbox')
    box = open_directory(root).store('box')
    code, text = tool(root, 'close', 'box', '--reason', 'Over.')
    check('a Sandbox closes', (code, box.is_closed()), (0, True))
    check('and pays nothing', (fame.fame_of(store, 'GoodGuy'),
                               'Fame awarded' in text), (86, False))
    try:
        fame.plan(box)
        refused = False
    except fame.NoFame:
        refused = True
    check('fame.py refuses a Sandbox', refused)
    try:
        fame.plan(plain)
        refused = False
    except fame.NoFame:
        refused = True
    check('and an Unranked galaxy', refused)


def test_served():
    print('\ngetplayerfame')
    import cs_server

    class Store:
        def __init__(self, value):
            self.value = value

        def fame(self):
            if isinstance(self.value, Exception):
                raise self.value
            return self.value

    def ask():
        return cs_server.handle_action('getplayerfame', {}, b'')[2]

    real = cs_server.MP_STORE
    try:
        cs_server.MP_STORE = None
        check('single player answers 0', ask(), '0')
        cs_server.MP_STORE = lambda: Store(86)
        check('a galaxy answers the sign-in\'s Fame', ask(), '86')
        cs_server.MP_STORE = lambda: Store(OSError('offline'))
        check('a relay that cannot answer gives 0', ask(), '0')
        cs_server.MP_STORE = lambda: object()
        check('a store that keeps none gives 0', ask(), '0')
    finally:
        cs_server.MP_STORE = real


def main():
    tmp = tempfile.mkdtemp(prefix='fame_')
    try:
        test_rule()
        test_types(tmp)
        test_seats(tmp)
        test_award(tmp)
        test_served()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
