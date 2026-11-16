"""
The client as oracle: score the simulator's tick against the engine's.

A pair is a blob before one engine tick and the blob after it. The scorer loads
both, runs the simulator's tick on the first, and compares the result with the
second field by field, grouped by the module whose rules decide the field.

    python -m sim.oracle score <corpus>             the simulator against the engine
    python -m sim.oracle score <corpus> --null      what a tick changes at all
    python -m sim.oracle segments <corpus> [--turns N] [--null]
    python -m sim.oracle archive <tick dir> <corpus>
    python -m sim.oracle capture <corpus> <blob>... --run-game

A corpus is a directory of `<name>.before.dat` and `<name>.after.dat`, with a
`<name>.json` saying where the pair came from.

`score` reports three views of the one-tick pairs: every field, the changed
fields alone (those the engine or the simulator moved), and whole pairs by
pair family and by the kind of turn the engine's tick was.

`segments` runs the simulator several turns on from one recorded start, against
the engine's chain of captures, so errors that compound across turns show.
A chain is the pairs of one capture whose before side is, byte for byte, the
after side of the pair one turn earlier; a pair that differs, such as one with
orders written in between, starts a new chain.

`archive` pairs consecutive referee inputs one turn apart. Players' merged
orders sit between the two, so the `orders` module and anything a trade or
reassignment moves are not the engine's alone in those pairs.

`capture` makes clean pairs: it stamps the released content version, ticks the
blob once through `referee.tick` and keeps both sides. It starts the shared
client, so it needs `--run-game`, `cs_server.py` on port 8888 and nobody else
using the game. A running packaged launcher also owns port 8888 and would take
the capture.
"""
import argparse
import collections
import glob
import hashlib
import json
import math
import os
import sys
import time

from . import load as sl
from . import tick as st_tick

MODULES = ('economy', 'score', 'growth', 'research', 'market', 'movement',
           'colonisation', 'combat', 'fog', 'orders')
FLOAT_TOLERANCE = 1e-3              # relative, for positions, progress, condition
MISSING = '<missing>'
SITUATIONS = ('conquest', 'colonised', 'battle', 'research done', 'ship built',
              'quiet')
SEGMENT_TURNS = 10                  # turns a segment runs from its recorded start
DEPTHS = (1, 2, 3, 5, 10, 20, 50)   # turns since the start that the drift table shows


def snapshot(g):
    """{(module, entity, field): value} for everything the tick may move."""
    out = {}

    def put(module, entity, field, value):
        out[(module, entity, field)] = value

    for i, held in enumerate(g.market or []):
        put('market', 'market', f'held {i}', held)
    for civ in g.civs.values():
        e = f'civ {civ.oid}'
        put('economy', e, 'credits', civ.credits)
        put('score', e, 'score', civ.score)
        put('score', e, 'reputation', round(civ.reputation, 3))
        for i, r in enumerate(civ.resources or []):
            put('economy', e, f'resource {i}', r)
        put('research', e, 'completed', tuple(civ.completed or ()))
        put('research', e, 'points', civ.research)
        put('research', e, 'topic', civ.topic)
        put('research', e, 'goal', civ.goal)
        for sid, (turn, planets) in civ.seen.items():
            put('fog', e, f'system {sid}', (turn, tuple(sorted(planets.items()))))
        for other, code in civ.stances.items():
            put('orders', e, f'stance {other}', code)
    for p in g.planets.values():
        e = f'planet {p.oid}'
        put('colonisation', e, 'owner', p.owner)
        if not p.owner and not p.citizens:
            continue
        put('growth', e, 'citizens', len(p.citizens))
        put('growth', e, 'military', len(p.military))
        put('growth', e, 'loyalty', round(p.loyalty, 2))
        put('growth', e, 'military food', p.military_food)
        put('growth', e, 'military xp', tuple(round(x, 1) for x in p.military_xp or ()))
        put('growth', e, 'history', tuple(p.pop_history or ()))
        put('orders', e, 'jobs', tuple(sorted(p.jobs().items())))
        put('orders', e, 'recruit', p.recruit)
        put('economy', e, 'food', p.food)
        put('economy', e, 'facilities', tuple(sorted(p.facilities.items())))
        put('economy', e, 'lost space', p.lost_space)
        if p.production:
            put('orders', e, 'builds', (p.production.kind, p.production.item))
            put('economy', e, 'progress', p.production.progress)
    for s in g.ships.values():
        e = f'ship {s.oid}'
        put('combat', e, 'exists', True)
        put('combat', e, 'condition', s.condition)
        put('combat', e, 'crew xp', tuple(round(x, 2) for x in s.crew_xp or ()))
        put('colonisation', e, 'owner', s.owner)
        put('growth', e, 'crew', len(s.crew))
        put('movement', e, 'pos', s.pos)
        put('movement', e, 'orbit', s.orbit)
        put('movement', e, 'order', s.order.kind if s.order else 0)
        put('movement', e, 'progress', s.order.progress if s.order else None)
        put('orders', e, 'fleet', s.fleet)
    for d in g.designs.values():
        put('orders', f'design {d.oid}', 'exists', True)
    return out


def _close(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=FLOAT_TOLERANCE, abs_tol=FLOAT_TOLERANCE)
    if isinstance(a, tuple) and isinstance(b, tuple) and len(a) == len(b):
        return all(_close(x, y) for x, y in zip(a, b))
    return a == b


def compare(got, want):
    """{module: {'fields': n, 'match': n, 'misses': Counter(field: n),
    'examples': {field: (entity, got, want)}}}."""
    out = {m: {'fields': 0, 'match': 0, 'misses': collections.Counter(),
               'examples': {}} for m in MODULES}
    for key in set(got) | set(want):
        module, entity, field = key
        a, b = got.get(key, MISSING), want.get(key, MISSING)
        row = out[module]
        row['fields'] += 1
        if _close(a, b):
            row['match'] += 1
        else:
            row['misses'][field] += 1
            row['examples'].setdefault(field, (entity, a, b))
    return out


def merge(total, part):
    for m, row in part.items():
        t = total.setdefault(m, {'fields': 0, 'match': 0,
                                 'misses': collections.Counter(), 'examples': {}})
        t['fields'] += row['fields']
        t['match'] += row['match']
        t['misses'].update(row['misses'])
        for f, ex in row['examples'].items():
            t['examples'].setdefault(f, ex)
    return total


def _empty_changes():
    return {'moved': 0, 'right': 0, 'false': 0, 'misses': collections.Counter()}


def changes(start, got, want):
    """The fields either side changed from `start`, by module: {module: {'moved':
    n the engine changed, 'right': n of those the simulator matched, 'false': n
    the engine kept and the simulator changed, 'misses': Counter(field: n)}}."""
    out = {m: _empty_changes() for m in MODULES}
    for key in set(start) | set(got) | set(want):
        s, a, w = (start.get(key, MISSING), got.get(key, MISSING),
                   want.get(key, MISSING))
        row = out[key[0]]
        ok = _close(a, w)
        if not _close(s, w):
            row['moved'] += 1
            row['right'] += ok
        elif ok:
            continue
        else:
            row['false'] += 1
        if not ok:
            row['misses'][key[2]] += 1
    return out


def merge_changes(total, part):
    for m, row in part.items():
        t = total.setdefault(m, _empty_changes())
        for k in ('moved', 'right', 'false'):
            t[k] += row[k]
        t['misses'].update(row['misses'])
    return total


def _sum_modules(rows):
    total = _empty_changes()
    for row in rows.values():
        for k in ('moved', 'right', 'false'):
            total[k] += row[k]
    return total


def changed_share(row):
    """Matched share of the fields either side changed, or None when neither did."""
    changed = row['moved'] + row['false']
    return row['right'] / changed if changed else None


def situations(start, want):
    """The kinds of turn the engine's tick was, from what it changed. A battle is
    a ship's condition falling or more ships lost than planets colonised, since
    a colony ship is spent on its planet."""
    found, lost, colonised = set(), 0, 0
    for key in set(start) | set(want):
        _module, entity, field = key
        s, w = start.get(key, MISSING), want.get(key, MISSING)
        if _close(s, w):
            continue
        if field == 'owner' and entity.startswith('planet '):
            if s in (0, None, MISSING):
                found.add('colonised')
                colonised += 1
            else:
                found.add('conquest')
        elif field == 'exists' and entity.startswith('ship '):
            if s == MISSING:
                found.add('ship built')
            else:
                lost += 1
        elif field == 'condition' and isinstance(s, float) and isinstance(w, float):
            if w < s:
                found.add('battle')
        elif field == 'completed':
            found.add('research done')
    if lost > colonised:
        found.add('battle')
    return found or {'quiet'}


def family(meta):
    return 'archive' if meta.get('orders_between') else 'capture'


def pairs(corpus):
    """[(name, before path, after path, meta)] in name order."""
    out = []
    for before in sorted(glob.glob(os.path.join(corpus, '*.before.dat'))):
        name = os.path.basename(before)[:-len('.before.dat')]
        after = os.path.join(corpus, f'{name}.after.dat')
        meta_path = os.path.join(corpus, f'{name}.json')
        if not os.path.exists(after):
            continue
        meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
        out.append((name, before, after, meta))
    return out


def score_pair(before, after, null=False):
    """(compare result, gaps, detail): detail is None for a skipped pair, else
    {'changes': changes result, 'situations': set, 'clean': every field matched}."""
    g0, g1 = sl.load_path(before), sl.load_path(after)
    if g1.turn != g0.turn + 1:
        # The referee once advanced two turns in one capture; such a pair is
        # not one tick and is left out.
        return {}, [f'turn {g0.turn} became {g1.turn}, not one tick; skipped'], None
    start = snapshot(g0)
    got = start if null else snapshot(st_tick.tick(g0))
    want = snapshot(g1)
    part = compare(got, want)
    detail = {'changes': changes(start, got, want),
              'situations': situations(start, want),
              'clean': all(r['match'] == r['fields'] for r in part.values())}
    return part, g0.gaps + g1.gaps, detail


def _pct(x):
    return f'{x:>8.1%}' if x is not None else f'{"-":>8}'


def score(corpus, null=False, log=print):
    total, gaps, n = {}, [], 0
    moved = {}
    groups = collections.defaultdict(lambda: {'pairs': 0, 'clean': 0, 'changes': {}})
    for name, before, after, meta in pairs(corpus):
        part, g, detail = score_pair(before, after, null)
        merge(total, part)
        gaps += [f'{name}: {x}' for x in g]
        n += 1
        if detail is None:
            continue
        merge_changes(moved, detail['changes'])
        for label in ('all', family(meta), *sorted(detail['situations'])):
            row = groups[label]
            row['pairs'] += 1
            row['clean'] += detail['clean']
            merge_changes(row['changes'], detail['changes'])
    log(f'{n} pairs, {"null tick" if null else "simulator tick"}')
    log(f'{"module":<14}{"fields":>8}{"match":>8}{"share":>8}  most missed')
    for m in MODULES:
        row = total.get(m)
        if not row or not row['fields']:
            continue
        share = row['match'] / row['fields']
        worst = ', '.join(f'{f} {c}' for f, c in row['misses'].most_common(4))
        log(f'{m:<14}{row["fields"]:>8}{row["match"]:>8}{share:>8.1%}  {worst}')
    log('')
    log('changed fields: moved by the engine, matched, and moved by the simulator alone')
    log(f'{"module":<14}{"moved":>8}{"match":>8}{"false":>8}{"share":>8}  most missed')
    for m in MODULES:
        row = moved.get(m)
        if not row or not (row['moved'] or row['false']):
            continue
        worst = ', '.join(f'{f} {c}' for f, c in row['misses'].most_common(4))
        log(f'{m:<14}{row["moved"]:>8}{row["right"]:>8}{row["false"]:>8}'
            f'{_pct(changed_share(row))}  {worst}')
    log('')
    log('pairs by family and by kind of turn (a turn can be several kinds)')
    log(f'{"group":<14}{"pairs":>8}{"clean":>8}{"share":>8}{"changed":>9}  worst modules')
    for label in ('all', 'capture', 'archive', *SITUATIONS):
        row = groups.get(label)
        if not row:
            continue
        flat = _sum_modules(row['changes'])
        worst = sorted(((changed_share(r), m) for m, r in row['changes'].items()
                        if changed_share(r) is not None))[:3]
        worst = ', '.join(f'{m} {s:.0%}' for s, m in worst if s < 1)
        log(f'{label:<14}{row["pairs"]:>8}{row["clean"]:>8}'
            f'{row["clean"] / row["pairs"]:>8.1%}{_pct(changed_share(flat))} '
            f' {worst}')
    for g in gaps[:10]:
        log(f'  gap: {g}')
    return total


def _digest(path):
    with open(path, 'rb') as f:
        return hashlib.sha1(f.read()).digest()


def chains(corpus):
    """(chains, breaks): chains are runs of capture pairs, each one engine tick
    from the last, in turn order; breaks counts why a capture's run was cut."""
    runs, breaks = collections.defaultdict(list), collections.Counter()
    for p in pairs(corpus):
        if p[3].get('orders_between'):
            continue
        stem, _, turn = p[0].rpartition('_t')
        if stem and turn.isdigit():
            runs[stem].append((int(turn), p))
    out = []
    for stem in sorted(runs):
        run, last_turn, last_after = [], None, None
        for turn, p in sorted(runs[stem]):
            if run and turn != last_turn + 1:
                breaks['turns missing between captures'] += 1
                out.append(run)
                run = []
            elif run and _digest(p[1]) != last_after:
                breaks['state written between ticks'] += 1
                out.append(run)
                run = []
            run.append(p)
            last_turn, last_after = turn, _digest(p[2])
        out.append(run)
    return out, breaks


def segment(links, null=False):
    """[compare result, changes result] by turns since the start: the simulator
    ticks on from the first pair's before side against each pair's after side.
    The segment ends early at a pair that is not one tick."""
    g = sl.load_path(links[0][1])
    start, turn, out = snapshot(g), g.turn, []
    for _name, _before, after, _meta in links:
        want = sl.load_path(after)
        if want.turn != turn + 1:
            break
        turn += 1
        if not null:
            g = st_tick.tick(g, copy_first=False)
        got, w = snapshot(g), snapshot(want)
        out.append((compare(got, w), changes(start, got, w)))
    return out


def segments(corpus, turns=SEGMENT_TURNS, null=False, log=print):
    """Score segments of up to `turns` turns cut from every chain in turn order.
    {depth: {'fields': {module: compare row}, 'changes': {module: changes row}}}."""
    runs, breaks = chains(corpus)
    cut = [run[i:i + turns] for run in runs for i in range(0, len(run), turns)]
    by_depth = collections.defaultdict(lambda: {'fields': {}, 'changes': {}})
    clean = collections.Counter()
    first = {m: collections.Counter() for m in MODULES}
    reached = collections.Counter()
    for links in cut:
        missed = set()
        for depth, (part, moved) in enumerate(segment(links, null), 1):
            merge(by_depth[depth]['fields'], part)
            merge_changes(by_depth[depth]['changes'], moved)
            reached[depth] += 1
            for m, row in part.items():
                if row['misses'] and m not in missed:
                    missed.add(m)
                    first[m][depth] += 1
        clean.update(m for m in MODULES if m not in missed)
    lengths = collections.Counter(len(r) for r in runs)
    log(f'{len(runs)} chains of {sum(lengths.elements())} pairs, '
        f'{len(cut)} segments of up to {turns} turns, '
        f'{"null tick" if null else "simulator tick"}')
    log('  chain lengths: ' + ', '.join(f'{n} x{c}' for n, c in sorted(lengths.items())))
    for why, c in breaks.most_common():
        log(f'  chain cut {c} times: {why}')
    depths = [d for d in DEPTHS if d <= turns and reached[d]]
    log('')
    log('changed fields matched, by turns since the recorded start '
        '(segments reaching each depth in the last row)')
    log(f'{"module":<14}' + ''.join(f'{d:>8}' for d in depths)
        + f'{"clean":>8}  first miss at turn')
    for m in MODULES:
        cells = [changed_share(by_depth[d]['changes'].get(m, _empty_changes()))
                 for d in depths]
        if all(c is None for c in cells):
            continue
        firsts = ', '.join(f'{d}: {c}' for d, c in sorted(first[m].items())[:6])
        log(f'{m:<14}' + ''.join(_pct(c) for c in cells)
            + f'{clean[m] / len(cut) if cut else 0:>8.0%}  {firsts}')
    log(f'{"segments":<14}' + ''.join(f'{reached[d]:>8}' for d in depths))
    log('')
    log('every field matched, by turns since the recorded start')
    for m in MODULES:
        cells = []
        for d in depths:
            row = by_depth[d]['fields'].get(m)
            cells.append(row['match'] / row['fields'] if row and row['fields'] else None)
        if all(c is None for c in cells):
            continue
        last = by_depth[depths[-1]]['fields'].get(m) if depths else None
        worst = ', '.join(f'{f} {c}' for f, c in last['misses'].most_common(3)) if last else ''
        log(f'{m:<14}' + ''.join(_pct(c) for c in cells) + f'  {worst}')
    return dict(by_depth)


def archive(tick_dir, corpus, log=print):
    """Pair consecutive referee inputs one turn apart from one galaxy."""
    import inject_civ as icv
    os.makedirs(corpus, exist_ok=True)
    rows = []
    for path in sorted(glob.glob(os.path.join(tick_dir, 'tick_*.dat'))):
        blob = sl.sp.load_any(path)
        civs = tuple(sorted(o['oid'] for o in icv.owner_records(blob)))
        rows.append((path, icv.turn_of(blob), civs, blob))
    made = 0
    for (p0, t0, c0, b0), (p1, t1, c1, b1) in zip(rows, rows[1:]):
        if t1 != t0 + 1 or c0 != c1:
            continue
        name = f'archive_t{t0:04d}_{os.path.basename(p0)[5:-4]}'
        open(os.path.join(corpus, f'{name}.before.dat'), 'wb').write(b0)
        open(os.path.join(corpus, f'{name}.after.dat'), 'wb').write(b1)
        json.dump({'source': 'referee archive', 'before': p0, 'after': p1,
                   'orders_between': True},
                  open(os.path.join(corpus, f'{name}.json'), 'w'), indent=1)
        made += 1
    log(f'{made} pairs from {len(rows)} referee inputs')
    return made


def distinct(paths):
    """The paths whose blobs differ once canonical, first of each kept."""
    sys.path.insert(0, os.path.join(sl.ROOT, 'server'))
    import canonical
    seen, out = set(), []
    for path in paths:
        h = canonical.canonical_hash(sl.sp.load_any(path))
        if h not in seen:
            seen.add(h)
            out.append(path)
    return out


def capture(corpus, paths, chain=1, log=print, progress=print):
    """Tick each blob `chain` times on the client, one restart per tick, and
    keep every tick as a pair. A pair already in the corpus is skipped, so an
    interrupted batch resumes. A failed tick ends that blob's chain only."""
    sys.path.insert(0, os.path.join(sl.ROOT, 'server'))
    import referee
    import set_blob_player as sbp
    os.makedirs(corpus, exist_ok=True)
    quiet = lambda *_a: None                                    # noqa: E731
    done = failed = 0
    for path in paths:
        stem = os.path.splitext(os.path.basename(path))[0].replace(' ', '_')
        blob = sbp.set_content_version(sl.sp.load_any(path), log=quiet)
        for step in range(chain):
            turn = sl.icv.turn_of(blob)
            name = f'capture_{stem}_t{turn:04d}'
            out_after = os.path.join(corpus, f'{name}.after.dat')
            if os.path.exists(out_after):
                blob = open(out_after, 'rb').read()
                continue
            started = time.time()
            try:
                after = referee.tick(blob, turns=1, log=log)
            except (Exception, SystemExit) as exc:              # noqa: BLE001
                failed += 1
                progress(f'FAILED {name}: {exc}')
                break
            open(os.path.join(corpus, f'{name}.before.dat'), 'wb').write(blob)
            open(out_after, 'wb').write(after)
            json.dump({'source': 'capture', 'from': path, 'step': step,
                       'orders_between': False},
                      open(os.path.join(corpus, f'{name}.json'), 'w'), indent=1)
            done += 1
            progress(f'captured {name}: turn {turn} -> '
                     f'{sl.icv.turn_of(after)} in {time.time() - started:.0f}s')
            blob = after
    progress(f'DONE {done} captured, {failed} failed')
    return done, failed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('score')
    s.add_argument('corpus')
    s.add_argument('--null', action='store_true',
                   help='compare the before side unchanged')
    g = sub.add_parser('segments')
    g.add_argument('corpus')
    g.add_argument('--turns', type=int, default=SEGMENT_TURNS,
                   help='turns a segment runs before it restarts from the record')
    g.add_argument('--null', action='store_true',
                   help='compare the recorded start unchanged')
    a = sub.add_parser('archive')
    a.add_argument('tick_dir')
    a.add_argument('corpus')
    c = sub.add_parser('capture')
    c.add_argument('corpus')
    c.add_argument('blobs', nargs='+')
    c.add_argument('--chain', type=int, default=1,
                   help='ticks per blob, each from the one before')
    c.add_argument('--distinct', action='store_true',
                   help='skip blobs identical to an earlier one')
    c.add_argument('--log', help='append the referee log here, not to stdout')
    c.add_argument('--run-game', action='store_true',
                   help='required: this starts the shared client')
    args = ap.parse_args(argv)
    if args.cmd == 'score':
        score(args.corpus, args.null)
    elif args.cmd == 'segments':
        segments(args.corpus, args.turns, args.null)
    elif args.cmd == 'archive':
        archive(args.tick_dir, args.corpus)
    elif not args.run_game:
        raise SystemExit('capture starts the shared client; pass --run-game '
                         'once nobody else is using the game')
    else:
        paths = distinct(args.blobs) if args.distinct else args.blobs
        if args.log:
            sink = open(args.log, 'a', encoding='utf-8')
            log = lambda *a: print(*a, file=sink, flush=True)  # noqa: E731
        else:
            log = print
        print(f'{len(paths)} blobs, {args.chain} tick(s) each', flush=True)
        capture(args.corpus, paths, args.chain, log=log,
                progress=lambda m: print(m, flush=True))


if __name__ == '__main__':
    main()
