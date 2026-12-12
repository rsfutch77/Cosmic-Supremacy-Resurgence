"""
test_bot_planetless.py: a bot civ that holds no planet is not played
====================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_bot_planetless.py

A civ that has lost every planet is dead, and the client never shows it a
planet, so serving it only times out. The round passes over it and plays the
civs after it.

The store, the galaxy and play are stand-ins, so no client is needed.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'dev_tools'))

import bot_seats                                                # noqa: E402
import inject_civ as icv                                        # noqa: E402
import player_turn                                              # noqa: E402

PASS, FAIL = [], []

OWNERS = {'Beta': 1, 'Sir Blorpington': 2, 'Alpha': 3}
PLANETS = [2, 2, 3]                 # Beta holds none


def check(name, got, want):
    (PASS if got == want else FAIL).append(name)
    print(f'  {"ok  " if got == want else "FAIL"}  {name}')
    if got != want:
        print(f'          wanted {want!r}, got {got!r}')


class Store:
    prefix = 'galaxies/test'

    def __init__(self):
        self.reads = 0

    def current(self):
        return 7, 0

    def civs(self):
        return list(OWNERS)

    def submission(self, _civ, _turn):
        return None

    def turn_blob(self, _turn):
        self.reads += 1
        return b'blob'


def main() -> int:
    played, closed = [], []
    icv.owner_records = lambda _b: [{'name': n, 'oid': o}
                                    for n, o in OWNERS.items()]
    icv.planet_records = lambda _b: [{'owner': o} for o in PLANETS]
    player_turn.served_blob = lambda _s, civ, _t: civ.encode()
    player_turn.close = lambda: closed.append(True)
    bot_seats.play = lambda _s, civ, *_a, **_k: played.append(civ)

    store = Store()
    check('the planetless civs', bot_seats.planetless(store, 7), {'Beta'})
    bot_seats.round_once(store, ['Beta', 'Sir Blorpington', 'Alpha'],
                         log=lambda *_: None)
    check('Beta is passed over and the others are played', played,
          ['Sir Blorpington', 'Alpha'])
    check('the client is closed after the round', closed, [True])
    check('the turn is read once for both calls', store.reads, 1)

    played.clear()
    closed.clear()
    bot_seats.round_once(store, ['Beta'], log=lambda *_: None)
    check('a round of only dead civs plays nothing', played, [])
    check('and leaves the client alone', closed, [])

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
