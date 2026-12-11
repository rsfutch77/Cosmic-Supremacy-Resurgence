"""
test_fuzz_submissions.py: a malformed submission is refused, never raised
=========================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_fuzz_submissions.py [cases]

Mutates the submission a person played on turn 9 of `server/galaxy_demo`:
section sizes out of range, count fields overwritten, bytes flipped, sections
cut, repeated or swapped. Each mutant goes through the referee's screen and,
if it passes, the merge beside a good submission. Neither may raise, a merge
that refuses it leaves the blob as the good submission alone left it, and
every merged blob parses again and re-serialises to the same bytes.

The seed is fixed, so a failure names a case that repeats. `CS_FUZZ_SEED`
picks another seed; the case count is the first argument (default 300).
"""
import os
import random
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import save_parser as sp
import merge_orders as mo
import referee

GALAXY = os.path.join(ROOT, 'server', 'galaxy_demo')
TURN = 9
SEED = int(os.environ.get('CS_FUZZ_SEED', '20261209'))
SLOW = 10.0       # seconds one mutant may take through screen and merge

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    if not ok:
        print(f'  FAIL  {name}')
        print(f'          wanted {want!r}, got {got!r}')


def sections(blob):
    return list(sp.flatten(sp.parse_blob(blob)))


def set_size(blob, sec, size):
    out = bytearray(blob)
    struct.pack_into('<I', out, sec.start + 4,
                     (sec.version << sp.VERSION_SHIFT) | (size & sp.SIZE_MASK))
    return bytes(out)


def mutate(rng, blob, secs):
    """(label, mutant) for one random change."""
    sec = rng.choice(secs)
    kind = rng.randrange(8)
    if kind == 0:
        size = rng.choice([0, 1, sec.size - 1, sec.size + 1, sec.size * 2,
                           len(blob), sp.SIZE_MASK])
        return f'{sec!r} size {size}', set_size(blob, sec, max(size, 0))
    if kind == 1:
        # A count or length field: the payload's leading uint32s.
        at = sec.payload + 4 * rng.randrange(max(1, min(8, sec.size // 4)))
        if at + 4 > len(blob):
            at = sec.payload
        value = rng.choice([0, 1, 0xFFFF, 0x7FFFFFFF, 0xFFFFFFFF,
                            rng.getrandbits(32)])
        out = bytearray(blob)
        if at + 4 <= len(out):
            struct.pack_into('<I', out, at, value)
        return f'{sec!r} field @{at:#x} = {value:#x}', bytes(out)
    if kind == 2:
        out = bytearray(blob)
        for _ in range(rng.randint(1, 16)):
            out[rng.randrange(len(out))] = rng.getrandbits(8)
        return 'random bytes flipped', bytes(out)
    if kind == 3:
        return f'cut inside {sec!r}', blob[:rng.randrange(sec.start,
                                                          sec.end + 1)]
    if kind == 4:
        return (f'{sec!r} repeated',
                blob[:sec.end] + blob[sec.start:sec.end] + blob[sec.end:])
    if kind == 5:
        return f'{sec!r} removed', blob[:sec.start] + blob[sec.end:]
    if kind == 6:
        out = bytearray(blob)
        out[sec.start:sec.start + 4] = rng.choice(
            [b'\0\0\0\0', b'SAVE', b'GLOB', b'ZZZZ', bytes(rng.getrandbits(8)
                                                         for _ in range(4))])
        return f'{sec!r} tag replaced', bytes(out)
    other = rng.choice(secs)
    a, b = sorted((sec, other), key=lambda s: s.start)
    if a.end > b.start:
        return f'{sec!r} size {sp.SIZE_MASK}', set_size(blob, sec, sp.SIZE_MASK)
    return (f'{a!r} and {b!r} swapped',
            blob[:a.start] + blob[b.start:b.end] + blob[a.end:b.start]
            + blob[a.start:a.end] + blob[b.end:])


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    served = sp.load_any(os.path.join(GALAXY, 'turns', f'{TURN:04d}.b64'))
    good = sp.load_any(os.path.join(GALAXY, 'submissions', f'{TURN:04d}',
                                    'DemoPlayer.b64'))
    neighbor = mo.set_planet_name(served, 138, b'Border Post')
    served_id = referee.galaxy_id(served)
    alone = mo.merge(served, [('Neighbor', neighbor)], log=lambda *a: None)
    secs = sections(good)
    rng = random.Random(SEED)
    screened = refused = taken = 0
    slowest = 0.0
    print(f'{cases} mutants of DemoPlayer turn {TURN}, seed {SEED}')
    for n in range(cases):
        label, sub = mutate(rng, good, secs)
        name = f'case {n} ({label})'
        start = time.monotonic()
        try:
            ok, why = referee.screen_submission(served, 'DemoPlayer', sub,
                                                TURN, served_id=served_id)
        except BaseException as exc:                            # noqa: BLE001
            check(f'{name}: the screen answers', type(exc).__name__, None)
            continue
        check(f'{name}: the screen answers a reason with a refusal',
              ok or bool(why), True)
        if not ok:
            screened += 1
            continue
        notes = {}
        try:
            merged = mo.merge(served, [('Neighbor', neighbor),
                                       ('DemoPlayer', sub)],
                              log=lambda *a: None, notes=notes)
        except BaseException as exc:                            # noqa: BLE001
            check(f'{name}: the merge answers', f'{type(exc).__name__}: {exc}',
                  None)
            continue
        slowest = max(slowest, time.monotonic() - start)
        # A note may refuse one order; "could not be read" drops them all.
        if any('could not be read' in r for r in notes.get('DemoPlayer', [])):
            refused += 1
            check(f'{name}: a dropped submission leaves nothing behind',
                  merged == alone, True)
        else:
            taken += 1
        check(f'{name}: Neighbor is never refused', 'Neighbor' in notes,
              False)
        try:
            tree = sp.parse_blob(merged)
            again = sp.parse_blob(sp.decode_save(sp.encode_save(merged)))
        except BaseException as exc:                            # noqa: BLE001
            check(f'{name}: the merged blob parses', type(exc).__name__, None)
            continue
        check(f'{name}: the merged blob parses', tree != [], True)
        check(f'{name}: and reads back the same after encoding',
              [repr(s) for s in sp.flatten(again)],
              [repr(s) for s in sp.flatten(tree)])
    check('no mutant is slow', slowest < SLOW, True)
    print(f'  {screened} refused by the screen, {refused} by the merge as unreadable, '
          f'{taken} merged in whole or part; slowest {slowest:.2f}s')
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
