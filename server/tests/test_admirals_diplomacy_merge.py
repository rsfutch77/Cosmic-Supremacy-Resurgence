"""
test_admirals_diplomacy_merge.py: admirals and diplomacy are carried
====================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_admirals_diplomacy_merge.py

The merge carries a civ's own admirals, their assignment to its ships, and
every diplomacy step the client was seen to take, applying what a step does
to both civs at once: an accepted treaty's lump sums, the treaties a
declaration of war or a stance treaty ends, and both stances.

The records built here follow the client's writers (ADML 0x5A51B0, ADDT
0x5A4F20, TRTY 0x55A4D0, TRDT 0x559890); the fixtures are the governor, tier4
and tier5 sessions. `fixtures/admirals` is a session in the client on
`clean.dat` (27 October 2026): a1 created and assigned to the colony ship (a2),
b1 assigned (a3), a rule added and one unticked (a4), renamed (a5), Scout
created (a6), b1 moved to Scout (a7), b1 given a manual move (a8), b1 set to
none (a9), Scout deleted (a10), one turn advanced (a13). Turn 111 ticked on its
own between a2 and a3. ar1 is a0 with an admiral of each type holding every
rule the editor offered it (24 November 2026); ar2 is diplomacy's cs0 with an
assault admiral holding the three that need an enemy in sight.

`fixtures/diplomacy` is a session in the client on `control_fork_played.dat`
with waronly off (27 and 28 October 2026). GoodGuy proposes an alliance (d1)
and withdraws it (d2), proposes a trade (d3); BadGuy declines it (d4); GoodGuy
proposes another (d5p); BadGuy accepts it (d5), deletes the declined one (d6),
declares war (d7); a turn passes (d8); BadGuy proposes a cease-fire (d9);
GoodGuy accepts it (d9a). d3b, d4g, d5b and d9g are the step before, reloaded
as the other civ.

cs0 to cs3 are a session on 22 November 2026: d0 with a third civ, Ceti (679),
at war with GoodGuy and GoodGuy's warships over Ceti's homeworld (cs0).
GoodGuy proposes an alliance sharing battle reports both ways and offering 7
credits as a lump sum (cs1, TestBed); BadGuy accepts it (cs2, TestBed); the
Resurgence client ticks turn 181 (cs3), where GoodGuy's battle at Ceti reaches
BadGuy's news.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import save_parser as sp                                        # noqa: E402
import inject_order as io                                       # noqa: E402
import merge_orders as mo                                       # noqa: E402
import canonical                                                # noqa: E402
import knpl                                                     # noqa: E402

FIX = os.path.join(HERE, 'fixtures')
PASS, FAIL = [], []

ME, THEM = 199, 203                     # governors: DemoPlayer, BadGuy
GOOD, BAD = 656, 660                    # tier5 q and the client sessions
GROUPS = {
    'governors': ['g_base', 'g_made', 'g_assigned', 'g_switched',
                  'g_reassigned', 'g_deleted'],
    'tier4': ['t4e', 't4f', 't4g', 't4i', 't4j', 't4k'],
    'tier5': ['f0c', 'f1', 'f2', 'f3', 'f4', 'f5', 'f6'],
}


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def quiet(_msg=''):
    pass


def load(name):
    folder = 'governors' if name.startswith('g_') else (
        'tier4' if name.startswith('t4') else 'tier5')
    return sp.load_any(os.path.join(FIX, folder, name + '.dat'))


def adm(name):
    return sp.load_any(os.path.join(FIX, 'admirals', name + '.b64'))


def dip(name):
    return sp.load_any(os.path.join(FIX, 'diplomacy', name + '.b64'))


def merged(served, *subs):
    notes = {}
    out = mo.merge(served, list(subs), log=quiet, notes=notes)
    return out, notes


def adml(oid, name, kind=2, ships=0, rules=((b'TSCQ', 0, b'\x05\0\0\0'),)):
    """A whole ADML section as the writer lays one out. Each rule is (tag,
    version, payload) and is preceded by its checked RULE."""
    body = struct.pack('<I', len(name)) + name + struct.pack('<I', kind)
    body += struct.pack('<I', len(rules))
    for tag, version, payload in rules:
        body += sp.build_section(b'RULE', 0, b'\x01')
        body += sp.build_section(tag, version, payload)
    return sp.build_section(b'ADML', 0, struct.pack('<II', oid, ships)
                            + b'\x00' + sp.build_section(b'ADDT', 0, body))


def glob_fixtures():
    import glob
    return sorted(glob.glob(os.path.join(FIX, '*', '*.b64')))


def rule_tags(record):
    """The rule tags a whole ADML section holds, in order."""
    _tag, at, end = mo._sections(record, 8 + mo.ADML_FIXED, len(record))[0]
    n = struct.unpack_from('<I', record, at)[0]
    secs = mo._sections(record, at + 4 + n + 8, end)
    return [tag for tag, _a, _e in secs[1::2]]


def with_admirals(blob, civ, records):
    """`blob` with the civ's ADMS holding these whole ADML sections."""
    return mo.set_admirals(blob, civ, records)


def made(blob, civ, records, high):
    return mo.set_high_water(with_admirals(blob, civ, records), high)


def trdt(record):
    """(proposer, recipient, kind, status, length, start turn, turn proposed,
    deleted by proposer, deleted by recipient) of a whole TRTY section."""
    at = 8 + mo.TRTY_PARTIES_AT
    return struct.unpack_from('<IIIIiiI', record, at) + tuple(
        record[at + 28:at + 30])


def trty(oid, first, second, turn, kind=3, mine=(), theirs=(), war=False):
    """A whole TRTY section as the writer lays out a proposal made on `turn`,
    or with `war` a declaration of war."""
    fixed = ((first, second, 1, 3, -1, turn, turn) if war
             else (first, second, kind, 0, -2, -1, turn))
    body = struct.pack('<IIIIiiI', *fixed) + b'\0\0'
    for items in (mine, theirs):
        body += struct.pack('<I', len(items)) + b''.join(items)
    return sp.build_section(b'TRTY', 2, struct.pack('<I', oid)
                            + sp.build_section(b'TRDT', 1, body))


def with_treaties(blob, records, count=None):
    """`blob` with the list after SAVE's last section holding these TRTYs."""
    tree = sp.parse_blob(blob)
    save = tree[0]
    head = bytes(blob[save.payload:save.children[-1].end])
    tail = struct.pack('<I', len(records) if count is None else count)
    return sp.replace_payload(blob, tree, save,
                              head + tail + b''.join(records))


def proposing(blob, record):
    """`blob` with this treaty added and SAVE+0 raised to its id."""
    oid = struct.unpack_from('<I', record, 8)[0]
    return mo.set_high_water(with_treaties(
        blob, list(mo.treaties(blob).values()) + [record]), oid)


def without(blob, oid):
    return with_treaties(blob, [r for t, r in mo.treaties(blob).items()
                                if t != oid])


def section(blob, civ, tag):
    """The payload of a civ's section."""
    s = mo._civ_section(blob, civ, tag)[1]
    return blob[s.payload:s.end]


def with_section(blob, civ, tag, payload):
    tree, s = mo._civ_section(blob, civ, tag)
    return sp.replace_payload(blob, tree, s, payload)


def known(blob, civ):
    """{system: row} of a civ's EXSY."""
    return {s['system']: s for s in mo.exsy.parse(section(blob, civ, 'EXSY'))}


def both_stances(blob, a, b, code):
    return mo.set_stance(mo.set_stance(blob, a, b, code), b, a, code)


def with_ship_admiral(blob, ship, admiral):
    dyno = mo.ship_index(blob)[ship][1]
    return mo.replace_dyno(blob, ship, mo.with_dyno_admiral(dyno, admiral))


def with_fleet_admiral(blob, fleet, admiral):
    f = mo.fleet_index(blob)[fleet]
    out = bytearray(blob)
    at = f['sec'].payload + mo.OBJECT_HEADER + mo.dyno_admiral_at(f['dyno'])
    struct.pack_into('<I', out, at, admiral)
    return bytes(out)


def ship_admiral(blob, ship):
    return mo.dyno_admiral(mo.ship_index(blob)[ship][1])


def ships_of(blob, civ):
    """{admiral id: ships-commanded count} in a civ's ADMS."""
    return {oid: struct.unpack_from('<I', r, 8 + mo.ADML_SHIPS_AT)[0]
            for oid, r in mo.admirals_of(blob, civ)}


def ordered(blob, ship):
    """`blob` with the ship given a move order, as inject_order writes one."""
    tree = sp.parse_blob(blob)
    for oid, _owner, _pos, _sh, dyno in io.ship_sections(blob, tree):
        if oid != ship:
            continue
        d = io.parse_dyno(blob, dyno)
        d['shco'][0], d['has_orders'] = 1, 1
        d['rout'] = (0, struct.pack('<I', 1) + struct.pack('<3f', 1, 2, 3)
                     + struct.pack('<3f', 4, 5, 6) + struct.pack('<f', 7))
        d['tail_u32'] = 0
        return mo.replace_dyno(blob, ship, sp.build_section(
            b'DYNO', dyno.version, io.build_dyno(d)))
    raise SystemExit(f'ship {ship} not found')


def battle_news(blob):
    """[(civ name, turn, category, rounded position)] of every 44-byte NEWS
    record, as two_sided_war.news reads them."""
    owners = mo.icv.owner_records(blob)
    out, at = [], blob.find(b'NEWS')
    while at != -1:
        if struct.unpack_from('<I', blob, at + 4)[0] & sp.SIZE_MASK == 44:
            f = struct.unpack_from('<8I', blob, at + 8)
            pos = struct.unpack_from('<3f', blob, at + 40)
            who = next((o['name'] for o in owners
                        if o['off'] < at < o['end']), '-')
            out.append((who, f[2], f[5], tuple(round(p) for p in pos)))
        at = blob.find(b'NEWS', at + 1)
    return out


def said(notes, civ, *words):
    return [n for n in notes.get(civ, []) if all(w in n for w in words)]


def fixtures():
    print('what the fixtures hold')
    for group, names in GROUPS.items():
        blobs = [load(n) for n in names]
        check(f'{group}: no civ holds an admiral and no DYNO names one',
              all([mo.admirals_of(b, o['oid']) for o in mo.icv.owner_records(b)]
                  == [[], []] and
                  {mo.dyno_admiral(d) for _o, d in mo.ship_index(b).values()}
                  | {mo.dyno_admiral(f['dyno'])
                     for f in mo.fleet_index(b).values()} == {0}
                  for b in blobs))
        check(f'{group}: the treaty list reads, and is empty',
              {repr(mo.treaties(b)) for b in blobs}, {'{}'})
        check(f'{group}: no step the client took reads as admirals or '
              f'diplomacy',
              [(n, step) for n, b in zip(names[1:], blobs[1:])
               for civ in (o['oid'] for o in mo.icv.owner_records(b))
               for step in list(mo.admiral_orders(blobs[0], b, civ))
               + list(mo.diplomacy_orders(blobs[0], b, civ, {}))
               if step], [])
    base = load('g_base')
    check('an admiral built here reads back',
          (mo.admirals_of(with_admirals(base, ME, [adml(230, b'a1')]), ME),
           mo.read_admiral(adml(230, b'a1'))),
          ([(230, adml(230, b'a1'))], (b'a1', '')))
    check('a treaty built here reads back',
          (list(mo.treaties(with_treaties(base, [trty(231, ME, THEM, 5)]))),
           mo.treaty_parties(trty(231, ME, THEM, 5, kind=1))),
          ([231], (ME, THEM, 1)))
    check("a DYNO's admiral id sits after its has-orders byte",
          [mo.dyno_admiral_at(d) for _o, d in mo.ship_index(base).values()],
          [8 + 4 + 17 + 5] * 4)


def ids(*oids):
    return struct.pack(f'<I{len(oids)}I', len(oids), *oids)


def i32(*values):
    return struct.pack(f'<{len(values)}i', *values)


def place(point=(0.0, 0.0, 0.0), on=(), arbitrary=0):
    """RLYP's, RZPT's and SCRG's place: a point, its reference, the object."""
    return (struct.pack('<6f', *point, 0.0, 0.0, 0.0) + ids(*on)
            + bytes([arbitrary]))


def rule_values():
    print("a rule's values are ones its editor saves")
    tsm = (b'TRSM', 2, ids(262) + ids(265))
    lead = (b'STLS', 0, ids(672) + i32(672) + b'\0' * 12)
    for label, rule, why in (
            ('MASH rank 10', (b'MASH', 2, i32(0) + ids() + i32(10, 0)
                              + b'\1\1'), 'rank is not between 0 and 9'),
            ('MASH Sufficiently at specific planets naming none',
             (b'MASH', 2, i32(0) + ids() + i32(3, 0) + b'\0\1'),
             'names no planet'),
            ('ATPL with no target', (b'ATPL', 0, ids()), 'names no target'),
            ('ASFL adding to no fleet', (b'ASFL', 1, i32(0, 0) + i32(0)
                                         + b'\0'), 'names no fleet'),
            ('ASFL a new fleet with no name', (b'ASFL', 1, i32(0, 0) + i32(0)
                                               + b'\1'), 'has no name'),
            ('ICSH with no range', (b'ICSH', 2, i32(-1, 1, 0)), 'no range'),
            ('ICSH a seventh ship class', (b'ICSH', 2, i32(100, 2, 6)),
             'not one the editor offers'),
            ('RLYP at an unpicked point', (b'RLYP', 0, place(arbitrary=1)),
             'no point picked'),
            ('RZPT waiting for 101%', (b'RZPT', 0, place(on=(265,))
                                       + i32(2, 101)), 'not between 0 and 100'),
            ('RZPT waiting for an unset count', (b'RZPT', 0, place(on=(265,))
                                                 + i32(1, -1)), 'no number'),
            ('SCRG with no range', (b'SCRG', 0, place(on=(263,)) + i32(-1)),
             'no range'),
            ('RTCN with no condition', (b'RTCN', 2, ids(261) + b'\0'
                                        + i32(0, 0, -1)), 'no condition'),
            ('RTCN single ships on bombing-firepower',
             (b'RTCN', 2, ids(261) + b'\0' + i32(0, 5, 10)),
             'not one for individual ships'),
            ('STPF choice 7', (b'STPF', 0, i32(7)), 'not one the editor'),
            ('TMMR rank -1', (b'TMMR', 1, i32(-1, 0)), 'not between 0 and 9'),
            ('TRSM with a planet as source and destination',
             (b'TRSM', 2, ids(262) + ids(262)), 'both its source'),
            ('WLSL choice 1', (b'WLSL', 0, i32(1)), 'not one the editor')):
        rules = (rule, tsm) if rule[0] in mo.RULE_NEEDS else (rule,)
        check(f'{label} is refused',
              why in mo.read_admiral(adml(230, b'a1', rules=rules))[1])
    for label, rules, why in (
            ('RECQ without Attack Planets', ((b'RECQ', 0, b''),),
             "'Attack Planets' rule"),
            ('WUFL without Transport Stationed Military', ((b'WUFL', 0, b''),),
             "'Transport Stationed Military' rule"),
            ('LSSL without Set Lead-Ship', ((b'LSSL', 0, b''),),
             "'Set Lead-Ship' rule"),
            ('RTCN retreating the lead-ship cluster without one',
             ((b'RTCN', 2, ids() + b'\1' + i32(1, 1, -1)),),
             "'Set Lead-Ship' rule")):
        check(f'{label} is refused',
              why in mo.read_admiral(adml(230, b'a1', rules=rules))[1])
    unticked = adml(230, b'a1', rules=((b'LSSL', 0, b''),)).replace(
        sp.build_section(b'RULE', 0, b'\1'), sp.build_section(b'RULE', 0, b'\0'))
    check('    unticked, an optional rule needs nothing',
          mo.read_admiral(unticked), (b'a1', ''))
    for label, rules in (
            ('LSSL and WLSL with Set Lead-Ship', ((b'LSSL', 0, b''),
                                                  (b'WLSL', 0, i32(0)), lead)),
            ('RTCN retreating the cluster with one',
             ((b'RTCN', 2, ids() + b'\1' + i32(1, 4, 50)), lead)),
            ('RZPT at an absolute count of 5', ((b'RZPT', 0, place(
                on=(265,)) + i32(1, 5)),)),
            ('ICSH single Battleships within 1000', ((b'ICSH', 2,
                                                      i32(1000, 2, 5)),)),
            ('MASH Fully manning one design at all of my planets',
             ((b'MASH', 2, i32(685) + ids() + i32(0, 0) + b'\1\0'),)),
            ('MASH Fully manning at planet 265, at most rank 4',
             ((b'MASH', 2, i32(0) + ids(265) + i32(4, 1) + b'\0\0'),))):
        check(f'{label} is read',
              mo.read_admiral(adml(230, b'a1', rules=rules)), (b'a1', ''))


def admirals():
    base = load('g_base')
    ship = min(s for s, (o, _d) in mo.ship_index(base).items() if o == ME)
    their_ship = min(s for s, (o, _d) in mo.ship_index(base).items()
                     if o == THEM)

    print("a civ's own admirals are carried")
    out, notes = merged(base, ('DemoPlayer', made(base, ME, [adml(230, b'a1')],
                                                 230)))
    check('creating one is taken, unnamed',
          (mo.admirals_of(out, ME), notes.get('DemoPlayer')),
          ([(230, adml(230, b'a1'))], None))
    out, notes = merged(base,
                        ('DemoPlayer', made(base, ME, [adml(230, b'a1')], 230)),
                        ('BadGuy', made(base, THEM, [adml(230, b'b1')], 230)))
    check('two civs creating one under the same id: the second is renumbered',
          ([oid for oid, _r in mo.admirals_of(out, ME)],
           [(oid, mo.admiral_name(r)) for oid, r in mo.admirals_of(out, THEM)]),
          ([230], [(231, b'b1')]))
    high = struct.unpack_from('<I', base, mo.idg.HIGH_WATER_ID)[0]
    out, notes = merged(base, ('DemoPlayer', with_admirals(
        base, ME, [adml(high, b'a1')])))
    check('an id that is not new is refused',
          (mo.admirals_of(out, ME), notes.get('DemoPlayer')),
          ([], [f"admiral {high} ('a1') DROPPED, it is new and {high} is not "
                f"a new object id"]))

    held = with_admirals(base, ME, [adml(230, b'a1'), adml(232, b'a2')])
    for label, records, want in (
            ('renaming', [adml(230, b'a9'), adml(232, b'a2')], None),
            ('a new rule', [adml(230, b'a1', rules=(
                (b'TSCQ', 0, b'\5\0\0\0'), (b'FSHP', 0, b''))),
                adml(232, b'a2')], None),
            ('deleting', [adml(232, b'a2')], None),
            ('a ships-assigned count alone', [adml(230, b'a1', ships=3),
                                              adml(232, b'a2')], None)):
        out, notes = merged(held, ('DemoPlayer', with_admirals(
            held, ME, records)))
        check(f'{label}: taken, unnamed',
              (mo.admirals_of(out, ME), notes.get('DemoPlayer')),
              ([(oid, mo._with_ships(r, 0)) for oid, r in
                mo.admirals_of(with_admirals(held, ME, records), ME)], want))
    for label, record, why in (
            ('a rule the client does not know', adml(230, b'a1', rules=(
                (b'XXXX', 0, b''),)), "rule b'XXXX' is not one the client knows"),
            ('a fifth type', adml(230, b'a1', kind=4),
             'its type 4 is not one the client offers'),
            ('a rule at another version', adml(230, b'a1', rules=(
                (b'TSCQ', 1, b'\5\0\0\0'),)), 'rule TSCQ is version 1, not 0'),
            ('a rule cut short', adml(230, b'a1', rules=(
                (b'MASH', 2, b'\0' * 8 + struct.pack('<I', 3)),)),
             'rule MASH is cut short'),
            ('a rule with bytes past its fields', adml(230, b'a1', rules=(
                (b'FSHP', 0, b'\0'),)), 'rule FSHP holds 1 byte(s) past'),
            ('a rank its editor refuses', adml(230, b'a1', rules=(
                (b'MASH', 2, i32(0) + ids() + i32(10, 0) + b'\1\1'),)),
             'rule MASH: its rank is not between 0 and 9'),
            ('an empty name', adml(230, b''), 'the name is empty')):
        sub = with_admirals(held, ME, [record, adml(232, b'a2')])
        out, notes = merged(held, ('DemoPlayer', sub))
        check(f'{label} is refused, the admiral as served',
              (mo.admirals_of(out, ME), said(notes, 'DemoPlayer', why) != []),
              (mo.admirals_of(held, ME), True))
    every = tuple((tag, version, b''.join(
        {'u8': b'\1', 'u32': b'\5\0\0\0', 'ids': struct.pack('<II', 1, 265),
         'u32s': struct.pack('<II', 1, 7), 'str': struct.pack('<I', 2) + b'ab'}[f]
        for f in fields)) for tag, (version, fields) in sorted(
            mo.RULE_LAYOUTS.items()))
    check('every one of the 24 rules laid out as its writer writes it fits',
          [mo.rule_layout_refusal(t, v, p) for t, v, p in every], [''] * 24)
    records = [r for p in glob_fixtures() for b in [sp.load_any(p)]
               for o in mo.icv.owner_records(b)
               for _oid, r in mo.admirals_of(b, o['oid']) or []]
    check('    and the client wrote all 24 in the captures, each read with '
          'values its editor saves (ar1, ar2)',
          (sorted({t for r in records for t in rule_tags(r)}),
           {mo.read_admiral(r)[1] for r in records}),
          (sorted(mo.RULE_LAYOUTS), {''}))
    rule_values()
    out, notes = merged(base, ('DemoPlayer', with_admirals(
        base, THEM, [adml(230, b'x')])))
    check("another civ's admirals are refused as theirs",
          notes.get('DemoPlayer'), ['admirals DROPPED, they belong to BadGuy'])
    tree, adms = mo._civ_section(base, ME, 'ADMS')
    broken = sp.replace_payload(base, tree, adms, struct.pack('<I', 1))
    out, notes = merged(base, ('DemoPlayer', broken))
    check('an ADMS that does not hold its count is refused whole',
          (notes.get('DemoPlayer'), out),
          (['admirals DROPPED, ADMS does not hold its count of admirals'],
           base))

    print('a ship names an admiral its civ holds')
    out, notes = merged(held, ('DemoPlayer', with_ship_admiral(held, ship, 230)))
    check('assigning one to an idle ship is taken and counted',
          (ship_admiral(out, ship), ships_of(out, ME), notes.get('DemoPlayer')),
          (230, {230: 1, 232: 0}, None))
    sub = with_ship_admiral(made(base, ME, [adml(230, b'a1')], 230), ship, 230)
    out, notes = merged(base, ('DemoPlayer', sub))
    check('an admiral created and assigned in one submission',
          (ship_admiral(out, ship), ships_of(out, ME), notes.get('DemoPlayer')),
          (230, {230: 1}, None))
    out, notes = merged(base,
                        ('BadGuy', made(base, THEM, [adml(230, b'b1')], 230)),
                        ('DemoPlayer', sub))
    check('and renumbered, the ship follows its new id',
          (ship_admiral(out, ship), ships_of(out, ME)), (231, {231: 1}))
    moved = ordered(held, ship)
    out, notes = merged(held, ('DemoPlayer', with_ship_admiral(moved, ship,
                                                               232)))
    check('a move order and an admiral together are both taken',
          mo.ship_index(out)[ship],
          mo.ship_index(with_ship_admiral(moved, ship, 232))[ship])
    out, notes = merged(held, ('DemoPlayer', with_ship_admiral(held, ship, 999)))
    check('an admiral the civ does not hold is refused',
          (ship_admiral(out, ship), notes.get('DemoPlayer')),
          (0, [f'ship {ship}: admiral 999 assignment DROPPED, 999 is not an '
               f'admiral this civ holds']))
    theirs = with_admirals(held, THEM, [adml(240, b'b1')])
    out, notes = merged(theirs, ('DemoPlayer', with_ship_admiral(theirs, ship,
                                                                 240)))
    check("nor another civ's admiral",
          (ship_admiral(out, ship), len(said(notes, 'DemoPlayer',
                                             'admiral 240'))), (0, 1))
    out, notes = merged(held, ('DemoPlayer', with_ship_admiral(
        held, their_ship, 230)))
    check("another civ's ship is refused as theirs, as before",
          notes.get('DemoPlayer'),
          [f'ship {their_ship}: DROPPED, owned by BadGuy'])
    assigned = with_ship_admiral(held, ship, 230)
    out, notes = merged(assigned, ('DemoPlayer', with_ship_admiral(
        assigned, ship, 0)))
    check('unassigning one is taken and the count falls',
          (ship_admiral(out, ship), ships_of(out, ME), notes.get('DemoPlayer')),
          (0, {230: 0, 232: 0}, None))
    out, notes = merged(assigned, ('DemoPlayer', with_admirals(
        assigned, ME, [adml(232, b'a2')])))
    check('deleting one that still commands a ship is refused',
          (ships_of(out, ME), notes.get('DemoPlayer')),
          ({230: 1, 232: 0}, ["admiral 230 ('a1') deletion DROPPED, it still "
                              "commands 1 ship(s) or fleet(s)"]))
    out, notes = merged(assigned, ('DemoPlayer', with_ship_admiral(
        with_admirals(assigned, ME, [adml(232, b'a2')]), ship, 0)))
    check('and taken once the same submission unassigns it',
          (ships_of(out, ME), ship_admiral(out, ship), notes.get('DemoPlayer')),
          ({232: 0}, 0, None))

    print('a fleet names an admiral its civ holds')
    f0c, f1, f4 = load('f0c'), load('f1'), load('f4')
    demo = mo.civ_by_name(f1, 'DemoPlayer')['oid']

    def fleet_admiral(blob):
        fleet, = mo.fleet_index(blob).values()
        return mo.dyno_admiral(fleet['dyno'])

    out, notes = merged(f1, ('DemoPlayer', with_fleet_admiral(f1, 202, 230)))
    check('one the civ does not hold is named', notes.get('DemoPlayer'),
          ['fleet 202: admiral 230 assignment DROPPED, 230 is not an admiral '
           'this civ holds'])
    check('and the fleet is as served', out, f1)
    f1h = made(f1, demo, [adml(230, b'a1')], 230)
    out, notes = merged(f1h, ('DemoPlayer', with_fleet_admiral(f1h, 202, 230)))
    check('one it holds is taken and counts the fleet',
          (fleet_admiral(out), mo.admiral_commands(out, demo)[230],
           notes.get('DemoPlayer')), (230, 1, None))
    sub = with_fleet_admiral(made(f1, demo, [adml(230, b'a1')], 230), 202, 230)
    out, notes = merged(f0c, ('DemoPlayer', sub))
    check('a new fleet and a new admiral in one submission',
          (len(mo.fleet_index(out)), fleet_admiral(out),
           mo.admiral_commands(out, demo)[230], notes.get('DemoPlayer')),
          (1, 230, 1, None))
    af0, af1 = adm('af0'), adm('af1')
    out, notes = merged(af0, ('DemoPlayer', af1))
    check("the client's own fleet assignment merges to what it wrote",
          (mo.fleet_index(out)[202]['dyno'], mo.admirals_of(out, demo),
           notes.get('DemoPlayer')),
          (mo.fleet_index(af1)[202]['dyno'], mo.admirals_of(af1, demo), None))
    left = next(s for s in (193, 194)
                if s not in [m for m, *_ in mo.fleet_index(f4)[202]['members']])
    out, notes = merged(f1, ('DemoPlayer', with_ship_admiral(f4, left, 230)))
    check('a ship leaving a fleet with a new admiral leaves without it',
          (left in mo.ship_index(out), ship_admiral(out, left),
           notes.get('DemoPlayer')),
          (True, 0, [f'ship {left}: admiral 230 assignment DROPPED, a ship '
                     f'leaving a fleet keeps its admiral or has none']))

    print('the admiral session in the client, each step merged')
    s = {n: adm(n) for n in ('a0', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7', 'a8',
                             'a9', 'a10', 'a13')}
    for prev, cur, what in (('a0', 'a2', 'created and assigned'),
                            ('a2', 'a3', 'b1 assigned, across a tick'),
                            ('a3', 'a4', 'a rule added and one unticked'),
                            ('a4', 'a5', 'renamed'),
                            ('a5', 'a6', 'Scout created'),
                            ('a6', 'a7', 'b1 moved to Scout'),
                            ('a7', 'a8', 'b1 given a manual move'),
                            ('a8', 'a9', 'b1 set to none'),
                            ('a9', 'a10', 'Scout deleted')):
        if prev == 'a2':
            continue
        out, notes = merged(s[prev], ('GoodGuy', s[cur]))
        check(f'{cur} over {prev} ({what}): ADMS and both ships as the client '
              f'left them, unnamed',
              (mo.admirals_of(out, GOOD),
               [ship_admiral(out, sh) for sh in (669, 672)],
               notes.get('GoodGuy')),
              (mo.admirals_of(s[cur], GOOD),
               [ship_admiral(s[cur], sh) for sh in (669, 672)], None))
    check('a turn leaves the admirals as they were',
          mo.admirals_of(s['a13'], GOOD), mo.admirals_of(s['a10'], GOOD))


def diplomacy():
    names = {GOOD: 'GoodGuy', BAD: 'BadGuy'}
    civ = {GOOD: 'GoodGuy', BAD: 'BadGuy'}
    steps = ['d0', 'd1', 'd2', 'd3', 'd4', 'd5', 'd6', 'd7', 'd8', 'd9', 'd9a']
    d = {n: dip(n) for n in steps + ['d3b', 'd4g', 'd5p', 'd5b', 'd9g']}

    print('the diplomacy session in the client')
    declined = (GOOD, BAD, 0, 2, -2, -1, 180, 0, 0)
    gone = declined[:-1] + (1,)
    war = (BAD, GOOD, 1, 3, -1, 180, 180, 0, 0)
    check('each step reads its treaties',
          [{t: trdt(r) for t, r in mo.treaties(d[n]).items()} for n in steps],
          [{}, {679: (GOOD, BAD, 4, 0, -2, -1, 180, 0, 0)}, {},
           {680: (GOOD, BAD, 0, 0, -2, -1, 180, 0, 0)}, {680: declined},
           {680: declined, 681: (GOOD, BAD, 0, 1, 10, 180, 180, 0, 0)},
           {680: gone, 681: (GOOD, BAD, 0, 1, 10, 180, 180, 0, 0)},
           {680: gone, 682: war}, {680: gone, 682: war},
           {680: gone, 682: war, 683: (BAD, GOOD, 2, 0, -2, -1, 181, 0, 0)},
           {680: gone, 683: (BAD, GOOD, 2, 1, 20, 181, 181, 0, 0)}])
    check('and each step its stances, the same both ways',
          [(mo.stances(d[n])[(GOOD, BAD)], mo.stances(d[n])[(BAD, GOOD)])
           for n in steps],
          [(3, 3)] * 7 + [(1, 1)] * 3 + [(2, 2)])
    check('and both civs read their resources, metal first',
          [mo.resources_of(d['d5b'], c) for c in (GOOD, BAD)],
          [[630, 350, 260, 0, 0]] * 2)
    check('a turn leaves the treaties as they were',
          mo.treaties(d['d8']), mo.treaties(d['d7']))

    for prev, cur, who, what in (
            ('d0', 'd1', GOOD, 'an alliance proposed'),
            ('d1', 'd2', GOOD, 'withdrawn'),
            ('d2', 'd3', GOOD, 'a trade proposed'),
            ('d3b', 'd4', BAD, 'declined'),
            ('d4g', 'd5p', GOOD, 'another trade proposed'),
            ('d5b', 'd5', BAD, 'accepted, 5 metal moving'),
            ('d5', 'd6', BAD, 'the declined one deleted'),
            ('d6', 'd7', BAD, 'war declared'),
            ('d8', 'd9', BAD, 'a cease-fire proposed'),
            ('d9g', 'd9a', GOOD, 'the cease-fire accepted')):
        out, notes = merged(d[prev], (civ[who], d[cur]))
        check(f'{cur} over {prev} ({what}): treaties, stances and resources '
              f'as the client left them, unnamed',
              (mo.treaties(out), mo.stances(out),
               [mo.resources_of(out, c) for c in (GOOD, BAD)],
               notes.get(civ[who])),
              (mo.treaties(d[cur]), mo.stances(d[cur]),
               [mo.resources_of(d[cur], c) for c in (GOOD, BAD)], None))
    out, _notes = merged(d['d5b'], ('GoodGuy', d['d5b']), ('BadGuy', d['d5']))
    check('the lump sum moves once with both civs submitting',
          [mo.resources_of(out, c)[0] for c in (GOOD, BAD)], [625, 635])

    print('a credit lump sum, laid out as the client writes it (0x0055C740)')
    turn = mo.icv.turn_of(d['d5b'])

    def crls(amount, paid=0):
        return sp.build_section(b'CRLS', 1, struct.pack('<IB', amount, paid))
    length = sp.build_section(b'TRLE', 0, struct.pack('<I', 10))
    offer = trty(681, GOOD, BAD, turn, kind=0, theirs=(crls(7), length))
    served = with_treaties(d['d5b'], [r for t, r in mo.treaties(d['d5b']).items()
                                      if t != 681] + [offer])
    taken = mo.with_trdt(offer, 1, 10, turn)
    before = [mo.credits_of(served, c) for c in (GOOD, BAD)]
    for label, record in (('paid by the client', mo.with_sums_paid(taken)),
                          ('left unpaid', taken)):
        sub = with_treaties(served, [r for t, r in mo.treaties(served).items()
                                     if t != 681] + [record])
        out, notes = merged(served, ('BadGuy', sub))
        check(f'accepted with the lump sum {label}: 7 credits move once and '
              f'the treaty reads paid',
              ([mo.credits_of(out, c) for c in (GOOD, BAD)],
               mo.treaties(out)[681], notes.get('BadGuy')),
              ([before[0] - 7, before[1] + 7], mo.with_sums_paid(taken), None))
    out, notes = merged(d['d0'], ('GoodGuy', proposing(d['d0'], trty(
        700, GOOD, BAD, mo.icv.turn_of(d['d0']), kind=0, mine=(crls(7),)))))
    check('proposing one is kept', (sorted(mo.treaties(out)),
                                    notes.get('GoodGuy')), ([700], None))

    print('the length an acceptance gives (0x00559CE0, 0x005592B0)')
    bare = trty(681, GOOD, BAD, turn, kind=0, theirs=(crls(7),))
    served = with_treaties(d['d5b'], [r for t, r in mo.treaties(d['d5b']).items()
                                      if t != 681] + [bare])
    for length, refused in ((0, 0), (10, 1)):
        sub = with_treaties(served, [r for t, r in mo.treaties(served).items()
                                     if t != 681] + [mo.with_sums_paid(
                                         mo.with_trdt(bare, 1, length, turn))])
        out, notes = merged(served, ('BadGuy', sub))
        check(f'a trade with items and no TRLE accepted at length {length}: '
              f'{"refused" if refused else "kept, as the client gives it"}',
              len(said(notes, 'BadGuy', 'answer changes more')), refused)
    speedy = {n: sp.set_gset(d[n], {'speed': 1}) for n in ('d9g', 'd9a')}
    for length, refused in ((10, 0), (20, 1)):
        ceased = mo.treaties(speedy['d9a'])
        ceased[683] = mo.with_trdt(ceased[683], length=length)
        out, notes = merged(speedy['d9g'], ('GoodGuy', with_treaties(
            speedy['d9a'], list(ceased.values()))))
        check(f'in a speed galaxy a cease-fire accepted for {length} turns is '
              f'{"refused" if refused else "kept: 0x0080B578 gives 10"}',
              (trdt(mo.treaties(out)[683])[3:5],
               len(said(notes, 'GoodGuy', 'answer changes more'))),
              ((0, -2), 1) if refused else ((1, 10), 0))
    check('the minimums by kind, and a wormhole connection\'s',
          [mo.treaty_length({'kind': k, 'demands': [], 'offers': items}, s)
           for s in (False, True)
           for k, items in ((0, []), (2, []), (3, []), (4, []),
                            (0, [(b'SHWH', b'\0' * 8)]),
                            (0, [(b'TRLE', struct.pack('<I', 7))]))],
          [-1, 20, 50, 100, 50, 7, -1, 10, 20, 30, 25, 7])

    print('the credit lump sum and shared battle reports in the client')
    cs = {n: dip(n) for n in ('cs0', 'cs1', 'cs2', 'cs3')}
    offered = mo.read_trdt(mo.treaties(cs['cs1'])[684])
    check('the proposal holds the lump sum as 7 credits, unpaid',
          (offered['kind'], offered['demands'], offered['offers']),
          (4, [(b'SHBR', b'')],
           [(b'SHBR', b''), (b'CRLS', struct.pack('<IB', 7, 0))]))
    accepted = mo.read_trdt(mo.treaties(cs['cs2'])[684])
    check('the acceptance leaves it paid, 7 credits moved once',
          (accepted['offers'][1],
           [mo.credits_of(cs[n], c) for n in ('cs1', 'cs2') for c in (GOOD, BAD)]),
          ((b'CRLS', struct.pack('<IB', 7, 1)), [10793, 5935, 10786, 5942]))
    for base, cur, who in (('cs0', 'cs1', 'GoodGuy'), ('cs1', 'cs2', 'BadGuy')):
        out, notes = merged(cs[base], (who, cs[cur]))
        check(f'{cur} over {base}: treaties, stances and credits as the client '
              f'left them, unnamed',
              (mo.treaties(out), mo.stances(out),
               [mo.credits_of(out, c) for c in (GOOD, BAD)], notes.get(who)),
              (mo.treaties(cs[cur]), mo.stances(cs[cur]),
               [mo.credits_of(cs[cur], c) for c in (GOOD, BAD)], None))
    import fog

    def news_181(blob, civ):
        return [n[1:] for n in battle_news(blob) if n[0] == civ and n[1] == 181]
    battle = news_181(cs['cs3'], 'GoodGuy')
    check("GoodGuy's battle at Ceti reaches BadGuy's news on the tick",
          (battle, news_181(cs['cs3'], 'BadGuy')),
          ([(181, 11, (1150, 540, 1089))],) * 2)
    check("and BadGuy's served view keeps it",
          news_181(fog.project(cs['cs3'], 'BadGuy', log=lambda *a: None),
                   'BadGuy'), battle)

    out, _notes = merged(d['d6'], (civ[BAD], d['d7']))
    check('a war declared writes both records as the client does: declared '
          'on the declarer, and each the other\'s Inactivity (0x0055BD40)',
          [mo.knpl_records(out, c) for c in (GOOD, BAD)],
          [mo.knpl_records(d['d7'], c) for c in (GOOD, BAD)])
    unruled = os.path.join(FIX, 'unruled')
    tw0, tw1 = (sp.load_any(os.path.join(unruled, n + '.b64'))
                for n in ('tw0', 'tw1'))
    out, notes = merged(tw0, ('GoodGuy', tw1))
    check("    and Robert's declaration on unruled reproduces his save",
          (canonical.canonical_hash(out), notes.get('GoodGuy')),
          (canonical.canonical_hash(tw1), None))

    def field(blob, a, b, key):
        rec = mo.knpl_records(blob, a)[b][1]
        return knpl.parse(struct.pack('<I', 1) + rec)[0][key]
    check('    with GoodGuy marked the declarer and 100 recorded both ways',
          [field(out, a, b, k) for a, b in ((GOOD, BAD), (BAD, GOOD))
           for k in ('declared', 'inactivity')], [1, 100, 0, 100])

    def war_fields(blob):
        return [{k: mo.known(blob, a, b)[k]
                 for k in ('stance', 'declared', 'w17', 'battled',
                           'inactivity')}
                for a, b in ((BAD, GOOD), (GOOD, BAD))]

    out, _notes = merged(d['d6'], ('BadGuy', d['d7']))
    check('war declared: each side\'s record as the client wrote it, the '
          'declarer\'s alone saying it declared',
          war_fields(out), war_fields(d['d7']))
    check('  which is declared on BadGuy\'s side and not GoodGuy\'s',
          [r['declared'] for r in war_fields(out)], [1, 0])

    undeclared = mo.set_known(d['d8'], BAD, GOOD, declared=0)
    check('a war in force that neither side declared is given back to its '
          'proposer', mo.repair_wars(undeclared, log=lambda *_: None), d['d8'])
    check('  and a war already declared is left alone',
          mo.repair_wars(d['d8'], log=lambda *_: None), d['d8'])
    check('  as is a galaxy whose war a cease-fire ended',
          mo.repair_wars(d['d9a'], log=lambda *_: None), d['d9a'])

    def battled(blob):
        for a, b in ((BAD, GOOD), (GOOD, BAD)):
            blob = mo.set_known(blob, a, b, battled=1)
        return blob

    out, _notes = merged(battled(d['d5b']), ('BadGuy', battled(d['d5'])))
    check('accepting a trade clears battled on both sides',
          [mo.known(out, a, b)['battled'] for a, b in ((BAD, GOOD), (GOOD, BAD))],
          [0, 0])
    out, _notes = merged(battled(d['d9g']), ('GoodGuy', battled(d['d9a'])))
    check('accepting a cease-fire leaves it',
          [mo.known(out, a, b)['battled'] for a, b in ((BAD, GOOD), (GOOD, BAD))],
          [1, 1])

    print('a war-only galaxy (waronly = 1), as the client greys Propose New '
          'Treaty (0x442510)')

    def war_only(blob):
        return sp.set_gset(blob, {'waronly': 1})

    for prev, cur, who, what in (
            ('d0', 'd1', GOOD, 'an alliance'),
            ('d2', 'd3', GOOD, 'a trade'),
            ('d8', 'd9', BAD, 'a cease-fire')):
        out, notes = merged(war_only(d[prev]), (civ[who], war_only(d[cur])))
        check(f'{what} proposed is refused and named',
              (mo.treaties(out), notes.get(civ[who])),
              (mo.treaties(d[prev]),
               [f"treaty {next(iter(set(mo.treaties(d[cur])) - set(mo.treaties(d[prev]))))} "
                f"({what.split()[-1]}, {civ[who]} to {civ[GOOD + BAD - who]}) "
                f"DROPPED, the galaxy is war-only, where the client proposes "
                f"no treaty"]))
    for prev, cur, who, what in (
            ('d6', 'd7', BAD, 'war declared'),
            ('d5b', 'd5', BAD, 'a proposal already made, accepted'),
            ('d1', 'd2', GOOD, 'a proposal already made, withdrawn')):
        out, notes = merged(war_only(d[prev]), (civ[who], war_only(d[cur])))
        check(f'{what}: taken as without waronly',
              (mo.treaties(out), mo.stances(out), notes.get(civ[who])),
              (mo.treaties(d[cur]), mo.stances(d[cur]), None))

    print('a submission cannot change the galaxy settings')
    for served, sub in ((d['d1'], war_only(d['d1'])),
                        (war_only(d['d1']), d['d1'])):
        out, notes = merged(served, ('GoodGuy', sub))
        check(f"waronly {sp.gset_of(sub)['waronly']['value']} submitted over "
              f"{sp.gset_of(served)['waronly']['value']}: the served GSET is "
              f"kept", sp.gset_of(out), sp.gset_of(served))

    print('both parties in one turn')
    goodbye = without(d['d5b'], 681)
    out, notes = merged(d['d5b'], ('GoodGuy', goodbye), ('BadGuy', d['d5']))
    check('withdrawn before it is accepted: the acceptance is refused',
          (681 in mo.treaties(out), notes.get('BadGuy'),
           [mo.resources_of(out, c)[0] for c in (GOOD, BAD)]),
          (False, ['treaty 681 DROPPED, the other party changed it this turn'],
           [630, 630]))
    out, notes = merged(d['d5b'], ('BadGuy', d['d5']), ('GoodGuy', goodbye))
    check('accepted before it is withdrawn: the withdrawal is refused',
          (trdt(mo.treaties(out)[681])[3], notes.get('GoodGuy')),
          (1, ['treaty 681 DROPPED, the other party changed it this turn']))
    broke = mo.set_resources(d['d5b'], GOOD, [2, 350, 260, 0, 0])
    out, notes = merged(broke, ('BadGuy', d['d5']))
    check('a proposer who cannot pay: the acceptance is refused',
          (trdt(mo.treaties(out)[681])[3], notes.get('BadGuy')),
          (0, ['treaty 681 DROPPED, GoodGuy cannot pay 5 of resource 0']))

    print('what the client does not do')
    turn = mo.icv.turn_of(d['d0'])
    for label, record, why in (
            ('a treaty claimed for the other civ',
             trty(700, BAD, GOOD, turn), 'it is proposed by BadGuy'),
            ('a treaty with itself', trty(700, GOOD, GOOD, turn),
             'this civ has not met GoodGuy'),
            ('a proposal dated another turn', trty(700, GOOD, BAD, turn - 1),
             'not laid out as a proposal made this turn'),
            ('an item the client does not offer',
             trty(700, GOOD, BAD, turn, kind=0,
                  mine=(sp.build_section(b'XXXX', 0, b''),)),
             "item b'XXXX' is not one the client offers"),
            ('a metal lump sum naming a sixth resource',
             trty(700, GOOD, BAD, turn, kind=0,
                  mine=(sp.build_section(b'RSLS', 0, struct.pack('<II', 5, 5)),)),
             'not an amount and a resource'),
            ('a credit lump sum of one u32',
             trty(700, GOOD, BAD, turn, kind=0,
                  mine=(sp.build_section(b'CRLS', 0, struct.pack('<I', 7)),)),
             'not an unpaid amount'),
            ('a credit lump sum already paid',
             trty(700, GOOD, BAD, turn, kind=0,
                  mine=(sp.build_section(b'CRLS', 1, struct.pack('<IB', 7, 1)),)),
             'not an unpaid amount')):
        out, notes = merged(d['d0'], ('GoodGuy', proposing(d['d0'], record)))
        check(f'{label} is refused', (mo.treaties(out),
                                      len(said(notes, 'GoodGuy', why))),
              ({}, 1))
    out, notes = merged(d['d0'], ('GoodGuy', with_treaties(
        d['d0'], [trty(600, GOOD, BAD, turn)])))
    check('a new treaty under an id that is not new is refused',
          len(said(notes, 'GoodGuy', 'not a new object id')), 1)
    longer = mo.treaties(d['d5'])
    longer[681] = mo.with_trdt(longer[681], length=11)
    out, notes = merged(d['d5b'], ('BadGuy', with_treaties(
        d['d5'], list(longer.values()))))
    check('an acceptance with its own length is refused',
          (trdt(mo.treaties(out)[681])[3],
           len(said(notes, 'BadGuy', 'answer changes more'))), (0, 1))
    out, notes = merged(d['d3'], ('GoodGuy', with_treaties(
        d['d3'], [mo.with_trdt(mo.treaties(d['d3'])[680], status=1)])))
    check('the proposer accepting its own treaty is refused',
          (trdt(mo.treaties(out)[680])[3],
           len(said(notes, 'GoodGuy', 'not something the client offers'))),
          (0, 1))
    out, notes = merged(d['d5'], ('GoodGuy', without(d['d5'], 681)))
    check('ending a treaty in force without war is refused',
          (681 in mo.treaties(out),
           len(said(notes, 'GoodGuy', 'ending a treaty'))), (True, 1))
    out, notes = merged(d['d0'], ('GoodGuy', both_stances(d['d0'], GOOD, BAD,
                                                          4)))
    check('a stance moved without a treaty is named once',
          (mo.stances(out), notes.get('GoodGuy')),
          (mo.stances(d['d0']),
           ['stance of GoodGuy toward BadGuy DROPPED, Peace -> Alliance, a '
            'stance moves only with a treaty or a declaration of war']))
    turn8 = mo.icv.turn_of(d['d8'])
    out, notes = merged(d['d8'], ('GoodGuy', proposing(
        d['d8'], trty(700, GOOD, BAD, turn8, war=True))))
    check('declaring war on a civ already at war is refused',
          (sorted(mo.treaties(out)), notes.get('GoodGuy')),
          ([680, 682], ['treaty 700 DROPPED, GoodGuy is already at war with '
                        'BadGuy']))
    turn9 = mo.icv.turn_of(d['d9a'])
    out, notes = merged(d['d9a'], ('BadGuy', proposing(
        d['d9a'], trty(700, BAD, GOOD, turn9, war=True))))
    check('declaring war during a cease-fire is refused',
          (sorted(mo.treaties(out)), notes.get('BadGuy')),
          ([680, 683], [f'treaty 700 DROPPED, the cease-fire with GoodGuy '
                        f'binds until turn {181 + 20}']))
    out, notes = merged(d['d0'], ('GoodGuy', with_treaties(d['d0'], [],
                                                           count=1)))
    check('a treaty list that does not hold its count is refused',
          (notes.get('GoodGuy'), out),
          (['diplomacy DROPPED, the treaty list does not hold its count of '
            'treaties'], d['d0']))

    print('stance treaties not yet seen accepted, by the same rule')
    q = with_treaties(d['d0'], [trty(700, GOOD, BAD, turn, kind=4)])
    q = mo.set_high_water(q, 700)
    yes = with_treaties(q, [mo.with_trdt(mo.treaties(q)[700], 1, 100, turn)])
    out, notes = merged(q, ('BadGuy', yes))
    check('an alliance accepted sets both stances to Alliance for 100 turns',
          (trdt(mo.treaties(out)[700])[3:6],
           (mo.stances(out)[(GOOD, BAD)], mo.stances(out)[(BAD, GOOD)]),
           notes.get('BadGuy')),
          ((1, 100, turn), (4, 4), None))

    print('a shared galaxy map is copied on acceptance (0x55D090, 0x529290)')
    d1 = d['d1']
    turn1 = mo.icv.turn_of(d1)
    alliance = mo.treaties(d1)[679]
    share = sp.build_section(mo.MAP_SHARE, 0, b'')
    g0, b0 = known(d1, GOOD), known(d1, BAD)
    newest = {k: max((m[k] for m in (g0, b0) if k in m),
                     key=lambda s: s['turn']) for k in set(g0) | set(b0)}
    check('d1: BadGuy holds systems GoodGuy lacks, and GoodGuy looked later '
          'at some both hold',
          (len(set(b0) - set(g0)),
           len([k for k in set(g0) & set(b0)
                if g0[k]['turn'] > b0[k]['turn']])), (10, 3))
    lines = []
    out = mo.merge(d1, [('BadGuy', with_treaties(d1, [mo.with_trdt(
        alliance, 1, 100, turn1)]))], log=lines.append, notes=(notes := {}))
    check('an alliance sharing both maps leaves each civ the newest row of '
          'every system either held',
          (known(out, GOOD), known(out, BAD), notes.get('BadGuy')),
          (newest, newest, None))
    check('and says so',
          any("BadGuy's galaxy map shared with GoodGuy; GoodGuy's galaxy map "
              "shared with BadGuy" in line for line in lines))
    one = with_treaties(d['d0'], [trty(700, GOOD, BAD, turn, kind=0,
                                       theirs=(share,))])
    one = mo.set_high_water(one, 700)
    out, notes = merged(one, ('BadGuy', with_treaties(one, [mo.with_trdt(
        mo.treaties(one)[700], 1, 0, turn)])))
    g1, b1 = known(one, GOOD), known(one, BAD)
    check('one offered by the proposer reaches only the recipient',
          (known(out, GOOD) == g1, set(known(out, BAD)) == set(g1) | set(b1),
           notes.get('BadGuy')), (True, True, None))
    unmet = with_section(d1, BAD, 'KNPL', struct.pack('<I', 0))
    shared, met = mo.share_map(unmet, GOOD, BAD, turn1)
    check('the receiver meets each civ the map names as an owner, as first '
          'contact makes the record (0x534F90)',
          (met, mo.knpl.parse(section(shared, BAD, 'KNPL'))),
          ([GOOD], [dict(mo.FIRST_CONTACT, civ=GOOD, handle=GOOD, met=turn1)]))
    shared, _met = mo.share_map(sp.set_gset(unmet, {'waronly': 1}), GOOD,
                                BAD, turn1)
    check('at war under waronly',
          mo.knpl.parse(section(shared, BAD, 'KNPL'))[0]['stance'], 1)
    broken = with_section(d1, GOOD, 'EXSY', b'\1')
    out, notes = merged(broken, ('BadGuy', with_treaties(broken, [
        mo.with_trdt(alliance, 1, 100, turn1)])))
    check('an acceptance whose map does not read is refused, and nothing '
          'moves', (out, notes.get('BadGuy')),
          (broken, ['treaty 679 DROPPED, the galaxy map of BadGuy cannot be '
                    'shared: a known-systems or known-civs table does not '
                    'read']))

    print('one submission with admirals and diplomacy keeps the rest')
    sub = made(d['d0'], GOOD, [adml(700, b'a1')], 700)
    sub = proposing(sub, trty(701, GOOD, BAD, turn, kind=4))
    out, notes = merged(d['d0'], ('GoodGuy', sub))
    check('the admiral and the proposal are both taken',
          ([oid for oid, _r in mo.admirals_of(out, GOOD)],
           sorted(mo.treaties(out)), notes.get('GoodGuy')),
          ([700], [701], None))
    check('the merged galaxy parses', sp.parse_blob(out)[0].tag, b'SAVE')


def main():
    fixtures()
    admirals()
    diplomacy()
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
