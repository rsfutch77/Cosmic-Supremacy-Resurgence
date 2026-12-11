"""
test_arms_notice.py: the operator hears once a day of coats of arms waiting
===========================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_arms_notice.py

`arms_notice.check` sends one summary when uploads are pending and none went
out in the last day; `ArmsSummary` looks at most once an hour, only through a
Firebase store, and a failed read or send is tried again later. Nothing here
reaches Firestore or Cloud Logging.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import arms_notice                                              # noqa: E402

PASS, FAIL = [], []
DAY = arms_notice.SUMMARY_EVERY
T0 = 1_764_000_000.0


def check(what, ok):
    (PASS if ok else FAIL).append(what)
    print(f'  {"ok  " if ok else "FAIL"} {what}')


class Meta:
    """The summary doc, and the summaries sent."""

    def __init__(self, rows, last=None, fail=False):
        self.rows, self.last, self.fail, self.sent = rows, last, fail, []

    def pending(self):
        return list(self.rows)

    def last_sent(self):
        return self.last

    def mark_sent(self, at, ids):
        self.last = at

    def send(self, s):
        if self.fail:
            raise OSError('no network')
        self.sent.append(s)

    def run(self, now, send=True):
        return arms_notice.check(self.pending, self.last_sent,
                                 self.mark_sent,
                                 send=self.send if send else None,
                                 now=now, log=lambda line: None)


ROWS = [{'id': 5, 'galaxy': 'galaxy-one', 'civ': 'tmog66',
         'uploaded_at': T0 - 3 * DAY},
        {'id': 2, 'galaxy': 'sandbox', 'civ': 'Elder Race',
         'uploaded_at': T0 - 20 * DAY},
        {'id': 3, 'uploaded_at': T0 - 10 * DAY}]


def test_check():
    print('check: one summary a day while uploads wait')
    m = Meta([])
    check('nothing waiting sends nothing', m.run(T0) == '' and not m.sent)

    m = Meta(ROWS)
    check('uploads waiting send a summary', m.run(T0) == 'sent')
    s = m.sent[0]
    check('it names every id, oldest first', s['ids'] == [2, 3, 5])
    check('it dates the oldest upload', s['oldest_at'] == T0 - 20 * DAY
          and arms_notice.when(T0 - 20 * DAY) in s['message'])
    check('it names each by id, galaxy and empire',
          '2 sandbox/Elder Race since ' in s['message']
          and '5 galaxy-one/tmog66 since ' in s['message'])
    check('    and a missing galaxy or empire as ?', '3 ?/? since ' in s['message'])
    check('it says where to paste them', 'Claude Code' in s['message'])
    check('within the day it holds', m.run(T0 + DAY - 1) == 'held'
          and len(m.sent) == 1)
    check('a day later it sends again', m.run(T0 + DAY) == 'sent'
          and len(m.sent) == 2)

    m = Meta(ROWS, fail=True)
    check('a failed send is reported', m.run(T0) == 'failed')
    check('and not marked, so it is tried again', m.last is None)

    m = Meta(ROWS)
    check('with no channel it only logs, and marks the day',
          m.run(T0, send=False) == 'sent' and not m.sent and m.last == T0)

    one = arms_notice.summary([{'id': 7, 'uploaded_at': T0}])
    check('one upload reads singular',
          one['message'].startswith('1 coat of arms waits for approval: 7 '))


class Store:
    def __init__(self, project=None):
        self.project = project


class G:
    def __init__(self, store):
        self.store = store


def test_summary():
    print('ArmsSummary: at most once an hour, through a Firebase store')
    looked = []

    def look(store, now, log):
        looked.append((store, now))
        return 'sent'

    a = arms_notice.ArmsSummary(look=look, log=lambda line: None)
    folder, fb = G(Store()), G(Store('cs-resurgence'))
    check('a folder store alone is never looked at',
          a([folder], T0) == '' and not looked)
    check('a Firebase store is', a([folder, fb], T0) == 'sent'
          and looked[-1][0] is fb.store)
    check('not again within the hour',
          a([fb], T0 + arms_notice.LOOK_EVERY - 1) == '' and len(looked) == 1)
    check('again after it', a([fb], T0 + arms_notice.LOOK_EVERY) == 'sent'
          and len(looked) == 2)

    def broken(store, now, log):
        raise RuntimeError('Firestore down')

    b = arms_notice.ArmsSummary(look=broken, log=lambda line: None)
    check('a failed read is reported, not raised', b([fb], T0) == 'failed')


def test_worker_hook():
    print('referee_worker: the chore runs once a pass')
    import referee_worker as rw
    calls = []

    class Idle:
        spec, deadline, retry_in = 'g', 0.0, 0.0
        store = Store('cs-resurgence')

    def tend(g, **kw):
        return 0.0, rw.WAITING

    passes = []

    def stop():
        passes.append(1)
        return len(passes) > 2

    real = rw.tend
    rw.tend = tend
    try:
        rw.run_many(lambda: [Idle()], stop=stop, log=lambda line: None,
                    sleeper=lambda s: None,
                    chores=lambda gs, now: calls.append(len(gs)))
    finally:
        rw.tend = real
    check('run_many calls it once a pass with the pass\'s galaxies',
          calls == [1, 1])


def main():
    test_check()
    test_summary()
    test_worker_hook()
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
