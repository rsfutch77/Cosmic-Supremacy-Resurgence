"""
gov_inject.py: put governors from Markdown into a galaxy save
=============================================================
    py -3.14 gov_inject.py <in.dat> <out.dat> "<Governors folder>" [owner index [Name=planetid,planetid ...]]

Adds every governor in the folder, plus a production queue named Wealth, to one
owner's GOVS and SPQS sections, with object ids counted up from the save's
last used id (the u32 at byte 8 of the decoded save). Rules that name a ship
design resolve to that owner's design of the same name.

    GOVS  u32 count, GVNR sections
    SPQS  u32 count, SPRQ sections
    SPRQ  u32 id, u32 1, u8 0, PRQU
    PRQU  v1: u8 0, u8 0, u32 name length, name, u32 0   (an empty queue)
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import gov_md                                                    # noqa: E402
import save_parser as sp                                         # noqa: E402

SKIP = {'README', 'Human Governor', 'Game Notes', 'Probe checklist',
        'Probe checklist 2'}


# GOV_ONLY=Check Build,Growth injects just those, to find what the engine refuses
ONLY = [n for n in os.environ.get('GOV_ONLY', '').split(',') if n]


def owner_designs(blob, owner_index):
    """Ship design name to object id for one owner."""
    out, seen = {}, -1
    for s in sp.flatten(sp.parse_blob(blob)):
        if s.tag == b'OWNR':
            seen += 1
        elif s.tag == b'DSGN' and seen == owner_index:
            did = struct.unpack_from('<I', blob, s.payload)[0]
            m = re.search(rb'SDPRC?[\x00-\xff]*?([A-Z][A-Za-z ]{3,})', blob[s.payload:s.end])
            if m:
                out.setdefault(m[1].decode('latin-1'), did)
    return out


def queue_section(qid, name):
    n = name.encode('latin-1')
    prqu = sp.build_section(b'PRQU', 1, b'\x00\x00' + struct.pack('<I', len(n))
                            + n + struct.pack('<I', 0))
    return sp.build_section(b'SPRQ', 0, struct.pack('<I', qid)
                            + struct.pack('<I', 1) + b'\x00' + prqu)


def nth(blob, tag, n):
    found = [s for s in sp.flatten(sp.parse_blob(blob)) if s.tag == tag]
    return found[n]


def inject(blob, folder, owner_index=0, queue='Wealth'):
    gs = [gov_md.read(os.path.join(folder, f))
          for f in sorted(os.listdir(folder))
          if f.endswith('.md') and f[:-3] not in SKIP
          and (not ONLY or f[:-3] in ONLY)]
    last = struct.unpack_from('<I', blob, 8)[0]
    qid = last + 1
    gids = {g.name: last + 2 + i for i, g in enumerate(gs)}
    designs = owner_designs(blob, owner_index)
    gov_md.bind(gs, gids, {queue: qid}, designs)

    spqs = struct.pack('<I', 1) + queue_section(qid, queue)
    govs = struct.pack('<I', len(gs)) + b''.join(
        g.gvnr(gids[g.name]) for g in gs)

    # SPQS sits after GOVS, so replace it first and the offsets before it hold
    tree = sp.parse_blob(blob)
    blob = sp.replace_payload(blob, tree, nth(blob, b'SPQS', owner_index), spqs)
    tree = sp.parse_blob(blob)
    blob = sp.replace_payload(blob, tree, nth(blob, b'GOVS', owner_index), govs)
    blob = blob[:8] + struct.pack('<I', last + 1 + len(gs)) + blob[12:]
    return blob, gids, qid


def assign(blob, gid, planet_ids):
    """Point planets at a governor.

    A planet's PLNT payload ends in the u32 id of its governor (0 for none),
    and the governor's GVNR counts its planets in the u32 after its own id.
    Both edits keep every size.
    """
    out = bytearray(blob)
    done = 0
    for s in sp.flatten(sp.parse_blob(blob)):
        if s.tag == b'PLNT' and struct.unpack_from('<I', blob, s.payload)[0] in planet_ids:
            struct.pack_into('<I', out, s.end - 4, gid)
            done += 1
        elif s.tag == b'GVNR' and struct.unpack_from('<I', blob, s.payload)[0] == gid:
            struct.pack_into('<I', out, s.payload + 4, len(planet_ids))
    if done != len(planet_ids):
        raise ValueError(f'found {done} of {len(planet_ids)} planets')
    return bytes(out)


def main(src, dst, folder, owner_index=0, assignments=()):
    blob = sp.load_any(src)
    out, gids, qid = inject(blob, folder, owner_index)
    for a in assignments:
        name, planets = a.split('=')
        out = assign(out, gids[name], {int(p) for p in planets.split(',')})
    open(dst, 'wb').write(out)
    print(f'{len(gids)} governors, queue Wealth id {qid}, ids {min(gids.values(), default=0)} to {max(gids.values(), default=0)}')
    for n, i in sorted(gids.items(), key=lambda kv: kv[1]):
        print(f'  {i}  {n}')


if __name__ == '__main__':
    a = sys.argv
    sys.exit(main(a[1], a[2], a[3], int(a[4]) if len(a) > 4 else 0, a[5:]))

