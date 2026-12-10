"""
test_end_vote.py: an end-galaxy vote reaches the referee and the operator page
==============================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_end_vote.py

The Overview Screen's "Vote to End the Galaxy" tick-box writes the last byte of
the civ's `USSE`, 1 cast (Memory report, "vote to end galaxy"). The merge
carries the submitter's own vote, the referee archives the votes standing in
the turn it publishes, and the operator page counts them against the voters.
A majority sends the operator one notice (`end_vote.check`), and nothing ends
the galaxy.

Merge checks use `fixtures/diplomacy/d0` (GoodGuy and BadGuy, turn 180). The
referee and page checks use turn 9 of `server/galaxy_demo` with the engine tick
stubbed, as `test_bad_submissions.py` does.
"""
import os
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import save_parser as sp                                        # noqa: E402
import merge_orders as mo                                       # noqa: E402
import operator_view as ov                                      # noqa: E402
import player_turn                                              # noqa: E402
import referee                                                  # noqa: E402
import end_vote                                                 # noqa: E402
import turn_store                                               # noqa: E402
from turn_store import TurnStore                                # noqa: E402

FIX = os.path.join(HERE, 'fixtures')
GALAXY = os.path.join(ROOT, 'server', 'galaxy_demo')
TURN = 9
ROSTER = ['DemoPlayer', 'Neighbor', 'BadGuy']
GOOD, BAD = 656, 660
PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def quiet(*_a, **_k):
    pass


def merged(blob, *subs):
    notes = {}
    out = mo.merge(blob, list(subs), log=quiet, notes=notes)
    return out, notes


def with_byte(blob, civ, value):
    """The blob with a civ's vote byte written raw, any value."""
    usse = mo._usse(blob, civ)
    out = bytearray(blob)
    out[usse.payload + mo.END_VOTE_AT] = value
    return bytes(out)


def test_merge():
    print('merge: the submitter\'s own vote is carried')
    served = sp.load_any(os.path.join(FIX, 'diplomacy', 'd0.b64'))
    check('the fixture is served with no votes',
          mo.end_votes(served), {'GoodGuy': False, 'BadGuy': False})

    out, notes = merged(served, ('GoodGuy', mo.set_end_vote(served, GOOD, 1)))
    check('a vote cast is carried', mo.end_votes(out),
          {'GoodGuy': True, 'BadGuy': False})
    check('and nothing is refused', notes, {})
    check('the size does not change', len(out), len(served))
    check('only the vote byte moves',
          [i for i in range(len(out)) if out[i] != served[i]],
          [mo._usse(served, GOOD).payload + mo.END_VOTE_AT])

    voted = mo.set_end_vote(served, GOOD, 1)
    out, _ = merged(voted, ('GoodGuy', served))
    check('a vote withdrawn is carried', mo.end_vote_of(out, GOOD), 0)

    out, notes = merged(served, ('GoodGuy', mo.set_end_vote(served, BAD, 1)))
    check('a vote written into another civ is not carried',
          mo.end_votes(out), {'GoodGuy': False, 'BadGuy': False})

    out, notes = merged(served, ('GoodGuy', with_byte(served, GOOD, 7)))
    check('a vote byte other than 0 or 1 is refused',
          mo.end_vote_of(out, GOOD), 0)
    check('and the sender is told',
          any('end-galaxy vote DROPPED' in n for n in notes.get('GoodGuy', [])))

    out, _ = merged(served, ('GoodGuy', mo.set_end_vote(served, GOOD, 1)),
                    ('BadGuy', mo.set_end_vote(served, BAD, 1)))
    check('two civs voting in one turn are both carried',
          mo.end_votes(out), {'GoodGuy': True, 'BadGuy': True})

    # Control: a submission with no change leaves the votes as served.
    out, _ = merged(voted, ('GoodGuy', voted))
    check('CONTROL: an unchanged vote stays cast', mo.end_vote_of(out, GOOD), 1)


def close_turn(store):
    """`resolve_turn` with the engine stubbed; the tick only moves the turn."""
    def fake_tick(blob, turns=1, secs=10, save_dir=None, log=print, **kw):
        return set_turn(blob, TURN + 1)

    real_tick, real_ready = referee.tick, player_turn.save_path_ready
    referee.tick = fake_tick
    player_turn.save_path_ready = lambda: (True, '')
    try:
        return referee.resolve_turn(store, log=quiet)
    finally:
        referee.tick, player_turn.save_path_ready = real_tick, real_ready


def set_turn(blob, turn):
    """The same blob carrying a different turn number."""
    tree = sp.parse_blob(blob)
    glob = next(tree[0].find('GLOB'))
    out = bytearray(blob)
    struct.pack_into('<I', out, glob.payload, turn)
    return bytes(out)


def test_referee_and_page():
    print('referee: the votes standing are archived and shown')
    served = TurnStore(GALAXY).turn_blob(TURN)
    neighbor = mo.civ_by_name(served, 'Neighbor')['oid']
    root = tempfile.mkdtemp(prefix='endvote_')
    try:
        store = TurnStore(root)
        store.start(served, ROSTER, turn_seconds=1800, turn=TURN)
        store.submit('Neighbor', TURN, mo.set_end_vote(served, neighbor, 1))
        new_turn = close_turn(store)
        rec = store.archive_record(TURN)
        check('the turn closes', new_turn, TURN + 1)
        check('the archive names the civ that voted', rec.get('end_votes'),
              ['Neighbor'])
        check('the published turn carries the vote',
              mo.end_votes(store.turn_blob(new_turn)).get('Neighbor'), True)

        r = ov.galaxy_report(store)
        check('the page counts it against the roster', r['end_votes'],
              {'turn': TURN + 1, 'of': 3, 'voted': ['Neighbor']})
        check('the text page says so',
              '1 of 3 civs (Neighbor), as of turn 10' in ov.render_text([r]))
        check('so does the html page',
              '1 of 3 civs (Neighbor), as of turn 10' in ov.render_html([r]))
        check('a vote is not a problem',
              any('vote' in p for p in r['problems']), False)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print('operator page: a galaxy whose records hold no votes')
    plain = ov.galaxy_report(TurnStore(GALAXY))
    check('CONTROL: an archive written before votes were recorded shows none',
          plain['end_votes'], None)
    check('CONTROL: and the text page has no vote line',
          'end vote' in ov.render_text([plain]), False)


class Sent:
    """A notice channel that records what it was given, or fails."""
    def __init__(self, fail=False):
        self.got, self.fail = [], fail

    def __call__(self, galaxy, notice):
        if self.fail:
            raise OSError('no route to the logging service')
        self.got.append((galaxy, notice))


def voted_by(served, *civs):
    out = served
    for civ in civs:
        out = mo.set_end_vote(out, mo.civ_by_name(served, civ)['oid'], 1)
    return out


def test_voters():
    print('notice: the voters')
    state = {'civs': ['A', 'B', 'C', 'Bot', 'Gone'],
             turn_store.BOTS_KEY: ['Bot'],
             turn_store.RECLAIMED_KEY: {'Gone': {'turn': 3}}}
    check('bots and reclaimed seats do not vote', end_vote.voters(state),
          ['A', 'B', 'C'])
    check('one of three is not a majority',
          end_vote.tally(state, ['A'])['majority'], False)
    check('two of three is', end_vote.tally(state, ['B', 'A']),
          {'voted': ['A', 'B'], 'of': 3, 'majority': True})
    check("a bot's or a reclaimed civ's vote is not counted",
          end_vote.tally(state, ['A', 'Bot', 'Gone'])['majority'], False)
    check('half is not a majority',
          end_vote.tally({'civs': ['A', 'B']}, ['A'])['majority'], False)
    check('no voters, no majority',
          end_vote.tally({'civs': []}, [])['majority'], False)


def test_idle():
    print('notice: idle seats do not vote')
    state = {'civs': ['A', 'B', 'C']}
    check('an idle seat is not a voter', end_vote.voters(state, ['C']),
          ['A', 'B'])
    check('two of two voters is a majority once C is idle',
          end_vote.tally(state, ['A', 'B'], ['C'])['majority'], True)
    check("an idle civ's vote is not counted",
          end_vote.tally(state, ['A', 'C'], ['C'])['majority'], False)

    class Archive:
        """A store whose archive says who missed which turns."""
        def __init__(self, missing):
            self.missing = missing

        def archive_record(self, turn):
            return {'submitted': [c for c in ('A', 'B', 'C')
                                  if c not in self.missing],
                    'missing': list(self.missing)}

        def has_submitted(self, civ, turn):
            return False

    st = dict(state, **{turn_store.RECLAIM_KEY: 5})
    check('a civ that missed the threshold is idle',
          end_vote.idle_civs(Archive(['C']), st, 20), ['C'])
    check('the threshold is per galaxy, so a longer one spares it',
          end_vote.idle_civs(Archive(['C']),
                             dict(st, **{turn_store.RECLAIM_KEY: 50}), 20), [])
    check('a threshold of 0 turns the rule off',
          end_vote.idle_civs(Archive(['C']),
                             dict(st, **{turn_store.RECLAIM_KEY: 0}), 20), [])
    check('a galaxy not yet 5 turns old has no idle seats',
          end_vote.idle_civs(Archive(['C']), st, 2), [])


def test_notice():
    print('notice: once per majority')
    served = TurnStore(GALAXY).turn_blob(TURN)
    root = tempfile.mkdtemp(prefix='endnotice_')
    try:
        store = TurnStore(root)
        store.start(served, ROSTER, turn_seconds=1800, turn=TURN)
        sent, lines = Sent(), []
        got = end_vote.check(store, 10, ['Neighbor'], send=sent, log=quiet)
        check('one of three sends nothing', (got, sent.got), ('', []))
        got = end_vote.check(store, 11, ['Neighbor', 'BadGuy'], send=sent,
                             log=lines.append)
        check('two of three send a notice', got, 'sent')
        check('naming the voters', sent.got and sent.got[0][1]['voted'],
              ['Neighbor', 'BadGuy'])
        check('the state holds it',
              store.state()[turn_store.END_NOTICE_KEY]['turn'], 11)
        check('the referee log says so',
              any('operator was sent notice' in ln for ln in lines))
        got = end_vote.check(store, 12, ['Neighbor', 'BadGuy'], send=sent,
                             log=quiet)
        check('the same majority next turn sends nothing more',
              (got, len(sent.got)), ('held', 1))
        got = end_vote.check(store, 13, ['Neighbor', 'BadGuy', 'DemoPlayer'],
                             send=sent, log=quiet)
        check('a third vote joining it sends nothing more',
              (got, len(sent.got)), ('held', 1))
        got = end_vote.check(store, 14, ['BadGuy'], send=sent, log=quiet)
        check('falling below a majority clears the mark',
              (got, store.state()[turn_store.END_NOTICE_KEY]), ('cleared', None))
        got = end_vote.check(store, 15, ['BadGuy', 'DemoPlayer'], send=sent,
                             log=quiet)
        check('a new majority sends a new notice', (got, len(sent.got)),
              ('sent', 2))
        check('the galaxy is still open after every majority', store.status(),
              turn_store.OPEN)

        store.update_state({turn_store.END_NOTICE_KEY: None})
        lines = []
        got = end_vote.check(store, 16, ['BadGuy', 'DemoPlayer'],
                             send=Sent(fail=True), log=lines.append)
        check('a notice that fails is not marked sent',
              (got, store.state()[turn_store.END_NOTICE_KEY]), ('failed', None))
        check('and the log warns of it',
              any('WARNING' in ln and 'not sent' in ln for ln in lines))
        retry = Sent()
        got = end_vote.check(store, 17, ['BadGuy', 'DemoPlayer'], send=retry,
                             log=quiet)
        check('it is sent at the next turn', (got, len(retry.got)), ('sent', 1))

        store.update_state({turn_store.END_NOTICE_KEY: None})
        lines = []
        got = end_vote.check(store, 18, ['BadGuy', 'DemoPlayer'], send=None,
                             log=lines.append)
        check('a folder store has no channel and says so in the log',
              got == 'sent' and any('no notice channel' in ln for ln in lines))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print('notice: from the referee')
    root = tempfile.mkdtemp(prefix='endnotice_ref_')
    real_sender, real_check = end_vote.sender_for, end_vote.check
    sent = Sent()
    end_vote.sender_for = lambda store: sent
    try:
        store = TurnStore(root)
        store.start(served, ROSTER, turn_seconds=1800, turn=TURN)
        store.submit('Neighbor', TURN, voted_by(served, 'Neighbor'))
        store.submit('BadGuy', TURN, voted_by(served, 'BadGuy'))
        close_turn(store)
        check('a majority closing a turn sends one notice', len(sent.got), 1)
        check('for the turn published', sent.got and sent.got[0][1]['turn'],
              TURN + 1)
        check('and the referee leaves the galaxy open', store.status(),
              turn_store.OPEN)

        end_vote.check = lambda *a, **k: 1 / 0
        store2 = TurnStore(root + '_2')
        store2.start(served, ROSTER, turn_seconds=1800, turn=TURN)
        check('a check that raises does not stop the turn',
              close_turn(store2), TURN + 1)
    finally:
        end_vote.sender_for, end_vote.check = real_sender, real_check
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(root + '_2', ignore_errors=True)

    print('notice: kept from players')
    check('the folder turn server strips it',
          turn_store.END_NOTICE_KEY in turn_store.REFEREE_ONLY_KEYS)
    functions = os.path.join(ROOT, 'functions')
    if functions not in sys.path:
        sys.path.insert(0, functions)
    os.environ.setdefault('CS_RELAY_PROJECT', 'demo-cs-resurgence')
    import relay
    check('the relay never serves it',
          turn_store.END_NOTICE_KEY in relay.PRIVATE_FIELDS)
    check('but the store reads it',
          turn_store.END_NOTICE_KEY in relay.firebase_store.STATE_FIELDS)


def main():
    test_merge()
    test_voters()
    test_idle()
    if os.path.isdir(GALAXY):
        test_referee_and_page()
        test_notice()
    else:
        print(f'  SKIPPED referee and page checks, no {GALAXY}')
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
