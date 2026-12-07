"""
test_moderation.py: content an admin removed is gone at the next turn
=====================================================================
    python server\\tests\\test_moderation.py

`moderation.apply` replaces a queued message's subject and body in the string
table, so the sender's copy and the recipient's both read as removed, and
resets a queued civilization name to `Empire <oid>`. `moderation.commit`
tells a renamed civ in its note and clears what was applied, leaving anything
queued while the turn closed. `moderation_tool.py` writes the queue, and the
state key is never served (Multiplayer_Checklist M22). The messages are the
client captures in `fixtures/messages` (see `test_messages_merge.py`).
"""
import io
import os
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
import news                                                     # noqa: E402
import turn_store                                               # noqa: E402
import moderation                                               # noqa: E402
import moderation_tool                                          # noqa: E402

FIX = os.path.join(HERE, 'fixtures', 'messages')
GOOD, BAD = 656, 660
PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def load(name):
    return sp.load_any(os.path.join(FIX, name + '.b64'))


def texts(blob, civ):
    strings = news.read_table(blob)[1]
    return [(strings.get(i['title_id']), strings.get(i['body_id']))
            for i in news.items_of(blob, civ)
            if i['type'] in (news.RECEIVED, news.SENT)]


def main():
    m1, n2 = load('m1'), load('n2')
    logged = []
    log = logged.append

    print('\nfinding messages')
    found = moderation.messages(m1)
    check('both copies of "s1" are found',
          sorted((m['civ'], m['type']) for m in found),
          [('BadGuy', news.RECEIVED), ('GoodGuy', news.SENT)])
    check('and share one key', len({m['key'] for m in found}), 1)
    key = found[0]['key']
    check('the key is the subject and body',
          key, moderation.message_key(b's1', b'hello badguy'))

    print('\nremoving a message')
    out, done = moderation.apply({moderation.MESSAGES: [key]}, m1, log=log)
    check('it is reported done', done,
          {moderation.MESSAGES: [key], moderation.CIV_NAMES: []})
    check("BadGuy's copy reads as removed", texts(out, BAD),
          [(b'Message from GoodGuy - Subject: (removed by an admin)',
            moderation.REMOVED_BODY)])
    check("and GoodGuy's", texts(out, GOOD),
          [(b'Message to BadGuy - Subject: (removed by an admin)',
            moderation.REMOVED_BODY)])
    check('the original text is nowhere in the turn',
          (b'hello badguy' in out, b's1' in news.read_table(out)[1].values()),
          (False, False))
    check('the turn parses', sp.parse_blob(out)[0].tag, b'SAVE')
    check('every table string carries its hash',
          news.write_table(out, *news.read_table(out)), out)

    print('\nwhat is left alone')
    other = moderation.messages(n2)
    keep = [m['key'] for m in other if m['key'] != key]
    out2, done2 = moderation.apply({moderation.MESSAGES: [key]}, n2, log=log)
    after = [m['key'] for m in moderation.messages(out2)]
    check('in a later turn "s1" is removed and the reply is untouched',
          (key in after, all(k in after for k in keep)), (False, True))
    got, done3 = moderation.apply({moderation.MESSAGES: ['000000000000']},
                                  m1, log=log)
    check('a key not in the turn changes nothing', (got, done3[moderation.MESSAGES]),
          (m1, []))
    check('and is logged', any('000000000000 is not in this turn' in s
                               for s in logged), True)

    print('\nresetting a civilization name')
    _n, reveal, arms = mo.civ_identity(m1, GOOD) or (b'', 0, 0)
    named = mo.set_civ_identity(m1, GOOD, b'Rude Words', reveal, arms)
    check('the fixture now has a chosen name',
          mo.civ_identity(named, GOOD)[0], b'Rude Words')
    out, done = moderation.apply({moderation.CIV_NAMES: ['GoodGuy', 'BadGuy']},
                                 named, log=log)
    got = mo.civ_identity(out, GOOD)
    check('GoodGuy is now Empire 656, the rest kept',
          (got[0], got[1:]), (b'Empire 656', (reveal, arms)))
    check('BadGuy, with no chosen name, is skipped',
          done[moderation.CIV_NAMES], ['GoodGuy'])
    check('the turn parses', sp.parse_blob(out)[0].tag, b'SAVE')

    print('\ncommitting, and the tool')
    with tempfile.TemporaryDirectory() as root:
        store = turn_store.open_store(root)
        store.update_state({'civs': ['GoodGuy', 'BadGuy'], 'turn': 4,
                            'turn_seconds': 60,
                            'deadline': 0})
        store.publish(5, named)
        quiet = io.StringIO()
        check('the tool refuses an unknown key',
              moderation_tool.main([root, 'drop', 'ffffffffffff'], out=quiet), 2)
        check('the tool refuses a civ with no chosen name',
              moderation_tool.main([root, 'rename', 'BadGuy'], out=quiet), 2)
        check('the tool queues a key',
              moderation_tool.main([root, 'drop', key], out=quiet), 0)
        check('and a name', moderation_tool.main([root, 'rename', 'GoodGuy'],
                                                 out=quiet), 0)
        check('not twice', moderation_tool.main([root, 'rename', 'GoodGuy'],
                                                out=quiet), 2)
        listed = io.StringIO()
        moderation_tool.main([root, 'messages', 'BadGuy'], out=listed)
        check("`messages` lists BadGuy's copy with its key",
              key in listed.getvalue() and 'hello badguy' in listed.getvalue(),
              True)
        waiting = moderation.pending(store.state())
        check('the queue holds both', waiting,
              {moderation.MESSAGES: [key], moderation.CIV_NAMES: ['GoodGuy']})
        check('the queue is a referee-only key',
              moderation.KEY in turn_store.REFEREE_ONLY_KEYS, True)

        nxt, done = moderation.apply(waiting, named, log=log)
        store.update_state({moderation.KEY: {
            moderation.MESSAGES: [key, 'abcdefabcdef'],
            moderation.CIV_NAMES: ['GoodGuy']}})
        store.publish(6, nxt)
        store.put_note('GoodGuy', 6, ['An earlier line.'])
        moderation.commit(store, waiting, done, 6, blob=nxt, log=log)
        check('GoodGuy is told, after what its note held',
              store.note('GoodGuy', 6),
              ['An earlier line.'] + [
                  line.format(name='Empire 656')
                  for line in moderation.RENAMED_NOTE])
        check('BadGuy is not', store.note('BadGuy', 6), [])
        check('what was applied is cleared, what came later stays',
              moderation.pending(store.state()),
              {moderation.MESSAGES: ['abcdefabcdef'],
               moderation.CIV_NAMES: []})
        check('cancel takes it off',
              (moderation_tool.main([root, 'cancel', 'abcdefabcdef'],
                                    out=quiet),
               moderation.pending(store.state())),
              (0, {moderation.MESSAGES: [], moderation.CIV_NAMES: []}))

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
