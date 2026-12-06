"""
gov_md.py: read a governor from its Markdown file
==================================================
    py -3.14 gov_md.py "G:\\My Drive\\Gaming\\Cosmic Supremacy\\Governors"

Reads the code block under `## Governor` and builds `gov_encode` objects.
Names that point at other objects (governors, queues, ship designs) stay
symbolic until `bind` swaps in the ids of the galaxy the governors go into.

Text rules:
    - a line indented under If/While belongs to it; every action under it gets its conditions
    - `Group:` holds the rules indented under it
    - a line starting `and` or `or` continues the condition above (one connector per block)
    - `//` starts a note

Ids that no hand-built governor has shown come from the game's own tables and
are unverified: facility indexes from `sim/tables.py` past Farm, Factory,
Military Camp and Light Turret, scan ids 1 to 7 from the scan table in the
memory report, minerals 1 to 3 from the resource order.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import gov_encode as ge                                          # noqa: E402

FACILITIES = ['Farm', 'Factory', 'Shipyard', 'Automated Factory', 'University',
              'Science Lab', 'Military Camp', 'Military Academy',
              'Central Defense Agency', 'Light Turret', 'Heavy Turret',
              'Shield Generator', 'Propaganda Office', 'Mine', 'Robo Mine',
              'Bunker', 'Banking Center', 'Planetary Fortress',
              'Hyperspace Transmitter', 'Hyperspace Receiver',
              'Command Center']
SCANS = ['Planetary', 'System', 'Route', 'Fleet', 'Military', 'Technology',
         'Energy-Grid', 'Leader-Name']
MINERALS = ['Metal', 'Deuterium', 'Radioactives', 'Crystal', 'Exotics']
JOB_NAMES = {'citizen': ge.CITIZEN, 'farmer': ge.FARMER, 'worker': ge.WORKER,
             'scientist': ge.SCIENTIST, 'miner': ge.MINER, 'banker': ge.BANKER,
             'stationed military': ge.MILITARY}


class ParseError(Exception):
    pass


def plural(name):
    if name.endswith('y'):
        return name[:-1] + 'ies'
    if name.endswith('ss'):
        return name + 'es'
    return name + 's'


FACILITY_PLURAL = {plural(n): i for i, n in enumerate(FACILITIES)}
FACILITY_NAME = {n: i for i, n in enumerate(FACILITIES)}
SCAN_PLURAL = {f'{n}-Scans': i for i, n in enumerate(SCANS)}


def job(word):
    w = word.lower()
    if w.endswith('s') and w[:-1] in JOB_NAMES:
        w = w[:-1]
    if w not in JOB_NAMES:
        raise ParseError(f'unknown job {word!r}')
    return JOB_NAMES[w]


def mineral(word):
    if word not in MINERALS:
        raise ParseError(f'unknown mineral {word!r}')
    return MINERALS.index(word)


def parse_cond(text):
    t = re.sub(r'^(?:and|or)\s+', '', text.strip(), flags=re.I)
    t = re.sub(r'^(?:If|While)\s+', '', t, flags=re.I)
    m = re.fullmatch(r'Current Turn is (higher|lower) than (\d+)', t)
    if m:
        return ge.Turn(m[1], int(m[2]))
    m = re.fullmatch(r'Planet Name contains (\S+)', t)
    if m:
        return ge.NameContains(m[1])
    m = re.fullmatch(r'Population Growth Progress is (higher|lower) than (\d+)%', t)
    if m:
        return ge.GrowthProgress(m[1], int(m[2]))
    m = re.fullmatch(r'Production Progress is (higher|lower) than (\d+)%', t)
    if m:
        return ge.ProductionProgress(int(m[2]), m[1])
    m = re.fullmatch(r'Total Planetary-Space is (higher|lower) than (\d+)', t)
    if m:
        return ge.PlanetSpace(m[1], int(m[2]))
    m = re.fullmatch(r'Recruitment-Rate is (higher|lower) than (\d+)%', t)
    if m:
        return ge.RecruitRate(m[1], int(m[2]))
    m = re.fullmatch(r'Empire-Wide Resources of (\w+) in Stock is (higher|lower) than (\d+)', t)
    if m:
        return ge.Resource(ge.STOCK, mineral(m[1]), m[2], int(m[3]))
    m = re.fullmatch(r'Base Resource-Output of (\w+) per Miner is (higher|lower) than (\d+)', t)
    if m:
        return ge.Resource(ge.BASE_PER_MINER, mineral(m[1]), m[2], int(m[3]))
    m = re.fullmatch(r'Empire-Wide Resource-Output of (\w+) per Turn is (higher|lower) than (\d+)', t)
    if m:
        return ge.Resource(ge.EMPIRE_PER_TURN, mineral(m[1]), m[2], int(m[3]))
    if re.fullmatch(r'insufficiently-manned ships of any ship-design are in orbit of this planet', t):
        return ge.Unmanned()
    if t == 'currently no production':
        return ge.NoProduction()
    if t == 'Empire is Low on Money':
        return ge.LowMoney()
    m = re.fullmatch(r'Current Production is any (facility|ship-design|scan)', t)
    if m:
        return {'facility': ge.CurrentFacility, 'ship-design': ge.CurrentDesign,
                'scan': ge.CurrentScan}[m[1]]()
    m = re.fullmatch(r'number of (.+?) is (higher|lower) than (\d+)(?:% of Population (Count|Limit))?', t)
    if m:
        what, op, n, of = m[1], m[2], int(m[3]), m[4]
        unit = ge.ABSOLUTE if of is None else (
            ge.PCT_COUNT if of == 'Count' else ge.PCT_LIMIT)
        if what in SCAN_PLURAL:
            if of:
                raise ParseError(f'scan count as a share: {text!r}')
            return ge.ScanCount(SCAN_PLURAL[what], op, n)
        if what in FACILITY_PLURAL:
            if of:
                raise ParseError(f'facility count as a share: {text!r}')
            return ge.FacilityCount(FACILITY_PLURAL[what], op, n)
        return ge.Count(job(what), op, n, unit)
    raise ParseError(f'condition not understood: {text!r}')


class Sym:
    """A name waiting for an id."""

    def __init__(self, kind, name):
        self.kind, self.name = kind, name


def parse_action(text):
    t = text.strip()
    if t == 'Automatically name Planet after System':
        return ge.NamePlanet()
    if t.startswith('Make sure enough Farmers'):
        return ge.EnoughFarmers()
    if t == 'Hurry Current Production':
        return ge.Hurry()
    m = re.fullmatch(r'Set Recruitment Rate to (\d+)%', t)
    if m:
        return ge.Recruit(int(m[1]))
    m = re.fullmatch(r'Run Governor (.+)', t)
    if m:
        return ge.RunGovernor(Sym('governor', m[1]))
    m = re.fullmatch(r'Switch Production-Queue of this Planet to Queue (.+)', t)
    if m:
        return ge.SwitchQueue(Sym('queue', m[1]))
    m = re.fullmatch(r'Convert (?:all|a) (\w+) to (?:a )?(\w+)', t)
    if m:
        return ge.Convert(job(m[1]), job(m[2]))
    m = re.fullmatch(r'Build (.+)', t)
    if m:
        what = m[1]
        if what in FACILITY_NAME:
            return ge.BuildFacility(FACILITY_NAME[what])
        m2 = re.fullmatch(r'(.+)-Scan', what)
        if m2 and m2[1] in SCANS:
            return ge.BuildScan(SCANS.index(m2[1]))
        return ge.BuildShip(Sym('design', what))
    raise ParseError(f'action not understood: {text!r}')


# lines and tree

def code_lines(md):
    """Lines of the code block(s) under `## Governor`, notes stripped."""
    out, in_section, in_code = [], False, False
    for raw in md.splitlines():
        if raw.startswith('## '):
            in_section = raw.strip() == '## Governor'
            in_code = False
            continue
        if not in_section:
            continue
        if raw.startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            line = raw.split('//')[0].rstrip()
            if line.strip():
                out.append(line)
    return out


class Node:
    def __init__(self, indent, text):
        self.indent, self.text, self.children = indent, text, []
        self.conds = []
        self.connector = 'and'


def is_cond_head(text):
    return re.match(r'(?:If|While)\s', text, re.I) is not None


def build_tree(lines):
    heads = []
    for line in lines:
        indent = len(line) - len(line.lstrip(' '))
        text = line.strip()
        if re.match(r'(?:and|or)\s+(?:If|While)\s', text, re.I) and heads:
            heads[-1].conds.append(text)
            continue
        heads.append(Node(indent, text))
    root = Node(-1, '')
    stack = [root]
    for n in heads:
        while stack[-1].indent >= n.indent:
            stack.pop()
        stack[-1].children.append(n)
        stack.append(n)
    return root


def terms_of(node):
    """The node's conditions as and-ed terms; an `or` line joins the term above."""
    first = node.text[len('Group:'):].strip() if node.text.startswith('Group:') else node.text
    terms = [[parse_cond(first)]]
    for t in node.conds:
        c = parse_cond(t)
        if re.match(r'or\s', t, re.I):
            terms[-1].append(c)
        else:
            terms.append([c])
    return terms


def layers(terms):
    """Split terms into (conds, connector) layers the game can hold.

    The editor takes one condition of each type per block and one connector,
    so a repeated type or an or-term goes into a layer of its own, nested
    inside the one before.
    """
    out = []
    for t in terms:
        if len(t) == 1:
            c = t[0]
            for conds, conn in out:
                if conn == 'and' and all(type(x) is not type(c) for x in conds):
                    conds.append(c)
                    break
            else:
                out.append(([c], 'and'))
        else:
            if len({type(x) for x in t}) != len(t):
                raise ParseError('an or of two conditions of one type')
            out.append((list(t), 'or'))
    out.sort(key=lambda lc: lc[1] == 'or')
    return out or [([], 'and')]


def wrapped(terms, inner):
    """Nest `inner` (a rule, or a Group when `inner` is a list) in layers."""
    ls = layers(terms)
    if isinstance(inner, list):
        node = ge.Group(ls[-1][0], inner, ls[-1][1])
    else:
        inner.conds, inner.connector = ls[-1]
        node = inner
    for conds, conn in reversed(ls[:-1]):
        node = ge.Group(conds, [node], conn)
    return node


def rules_of(nodes, inherited=()):
    out = []
    for n in nodes:
        if n.text.startswith('Group:'):
            out.append(wrapped(list(terms_of(n)), rules_of(n.children)))
        elif is_cond_head(n.text):
            if not n.children:
                raise ParseError(f'condition with no rule: {n.text!r}')
            out.extend(rules_of(n.children, list(inherited) + terms_of(n)))
        else:
            out.append(wrapped(list(inherited), parse_action(n.text)))
    return out

def read(path):
    name = os.path.splitext(os.path.basename(path))[0]
    md = open(path, encoding='utf-8').read()
    lines = code_lines(md)
    if not lines:
        raise ParseError(f'{name}: no governor block')
    return ge.Governor(name, rules_of(build_tree(lines).children))


def walk(rules):
    for r in rules:
        yield r
        if isinstance(r, ge.Group):
            yield from walk(r.rules)


def bind(governors, governor_ids, queue_ids=None, design_ids=None):
    """Swap each Sym for its id; the dicts map name to object id."""
    maps = {'governor': governor_ids, 'queue': queue_ids or {},
            'design': design_ids or {}}
    attr = {ge.RunGovernor: 'governor_id', ge.SwitchQueue: 'queue_id',
            ge.BuildShip: 'design_id'}
    for g in governors:
        for r in walk(g.rules):
            a = attr.get(type(r))
            v = getattr(r, a, None) if a else None
            if isinstance(v, Sym):
                if v.name not in maps[v.kind]:
                    raise ParseError(f'{g.name}: no {v.kind} named {v.name!r}')
                setattr(r, a, maps[v.kind][v.name])


def main(folder):
    skip = {'README', 'Human Governor', 'Game Notes', 'Probe checklist', 'Probe checklist 2'}
    names = sorted(f[:-3] for f in os.listdir(folder)
                   if f.endswith('.md') and f[:-3] not in skip)
    bad = 0
    for n in names:
        try:
            g = read(os.path.join(folder, n + '.md'))
        except ParseError as e:
            bad += 1
            print(f'{n}: {e}')
            continue
        top = len(g.rules)
        total = sum(1 for _ in walk(g.rules))
        syms = sorted({f'{r_.kind}:{r_.name}' for r in walk(g.rules)
                       for r_ in vars(r).values() if isinstance(r_, Sym)})
        print(f'{n}: {top} top-level, {total} rules; needs {", ".join(syms) or "nothing"}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))


