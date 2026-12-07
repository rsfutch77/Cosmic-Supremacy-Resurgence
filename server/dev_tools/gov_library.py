"""
gov_library.py: put governors from Markdown into the launcher's governor library
================================================================================
    py -3.14 gov_library.py "<Governors folder>" "<launcher data folder>" [--design N] [--queue N] [--governor Name=id ...] [--dry-run]

The game's Governor window loads a governor from the library by number, and the
client numbers it on arrival. Each entry is `<id>.b64` holding the u32 length of
the GVDT section and the zlib of it, base64 encoded, and `index.json` lists
them with a name, a version of 2 and a saved date. Existing entries keep their
ids; new ones take the next free numbers, and a governor already listed by name
is overwritten in place.

Run Governor rules hold id 0 unless `--governor Name=id` gives the id the game
assigned that governor, read from a capture after loading it. Queue and design ids
belong to one empire: `--queue` and `--design` give that empire's.
"""
import base64
import datetime
import json
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import gov_encode as ge                                          # noqa: E402
import gov_md                                                    # noqa: E402
from gov_inject import SKIP                                      # noqa: E402

VERSION = 2
FLAT = ('Colonize', 'Conquer')       # governors that call others, also written with the calls folded in


class NamedRunGovernor(ge.RunGovernor):
    """A Run Governor as the library stores it: the governor's name, no id."""

    def __init__(self, name, conds=(), connector='and'):
        super().__init__(0, conds, connector)
        self.name = name

    def own(self):
        n = self.name.encode('latin-1')
        return ge.u32(len(n)) + n


def named_links(rules):
    out = []
    for r in rules:
        if isinstance(r, ge.Group):
            out.append(ge.Group(r.conds, named_links(r.rules), r.connector))
        elif isinstance(r, ge.RunGovernor):
            out.append(NamedRunGovernor(r.governor_id.name, r.conds, r.connector))
        else:
            out.append(r)
    return out


def flatten(rules, by_name, depth=0):
    """The rules with each Run Governor replaced by a group holding that
    governor's rules, under the rule's own conditions."""
    if depth > 8:
        raise ValueError('governors call each other too deep')
    out = []
    for r in rules:
        if isinstance(r, ge.Group):
            out.append(ge.Group(r.conds, flatten(r.rules, by_name, depth), r.connector))
        elif isinstance(r, ge.RunGovernor):
            out.append(ge.Group(r.conds, flatten(by_name[r.governor_id.name].rules,
                                                 by_name, depth + 1), r.connector))
        else:
            out.append(r)
    return out


def entry_bytes(governor):
    gvdt = governor.gvdt()
    return base64.b64encode(struct.pack('<I', len(gvdt)) + zlib.compress(gvdt)).decode('ascii')


def main(argv):
    opts = {}
    args = []
    it = iter(argv)
    for a in it:
        if a in ('--design', '--queue'):
            opts[a] = int(next(it))
        elif a == '--governor':
            k, _, v = next(it).partition('=')
            opts.setdefault('ids', {})[k] = int(v)
        elif a == '--dry-run':
            opts[a] = True
        else:
            args.append(a)
    folder, data = args
    names = sorted(f[:-3] for f in os.listdir(folder)
                   if f.endswith('.md') and f[:-3] not in SKIP)
    gs = [gov_md.read(os.path.join(folder, n + '.md')) for n in names]
    by_name = {g.name: g for g in gs}
    gs += [ge.Governor(g.name + ' flat', flatten(g.rules, by_name)) for g in list(gs) if g.name in FLAT]
    for g in gs:
        g.rules = named_links(g.rules)
    gov_md.bind(gs, {g.name: opts.get('ids', {}).get(g.name, 0) for g in gs}, {'Wealth': opts.get('--queue', 0)},
                {'Colony Ship': opts.get('--design', 0)})

    lib = os.path.join(data, 'governors')
    index_path = os.path.join(lib, 'index.json')
    try:
        with open(index_path, encoding='utf-8') as f:
            index = json.load(f)
    except OSError:
        index = {}
    by_name = {v['name']: k for k, v in index.items()}
    now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    for g in gs:
        gid = by_name.get(g.name)
        if gid is None:
            gid = str(max([int(k) for k in index] + [0]) + 1)
        text = entry_bytes(g)
        print(f'{gid:>3}  {g.name}  ({len(text)} chars)')
        index[gid] = {'name': g.name, 'saved': now, 'version': VERSION}
        if '--dry-run' in opts:
            continue
        os.makedirs(lib, exist_ok=True)
        with open(os.path.join(lib, gid + '.b64'), 'w', encoding='ascii') as f:
            f.write(text)
    if '--dry-run' not in opts:
        tmp = index_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(index, f, indent=2, sort_keys=True)
        os.replace(tmp, index_path)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
