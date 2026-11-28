"""
summary.py: what the companion app shows of one civ's view of a turn

    import summary
    out = summary.summarize(wire, 'Pala')       # the view `/turn` serves Pala

    python summary.py <view.b64> <civ>          # print it as JSON

Runs on the phone under Pyodide and on a PC alike, so it imports only the
standard library and the project's own parsers, never anything installed.

Reads only the view it is given. A field the view does not hold is left out.
The civ is always named: a view keeps the whole turn's player field, so it
does not say whose view it is. The app knows its civ from `/_me`.
Holds the Overview and the News; Planets, Ships and Recon come next.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _d in (HERE, os.path.join(HERE, 'dev_tools'), ROOT):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import turn_store                                               # noqa: E402
import news                                                     # noqa: E402
import inject_civ                                               # noqa: E402
from sim import load                                            # noqa: E402
from sim import state                                           # noqa: E402

# Bumped when a field changes meaning, so a cached summary is rebuilt.
VERSION = 2

# The client's text markup, as news and messages carry it.
TOOLTIP = '\x07'    # \x07 shown \x07<tooltip>; <|clickable> marks a link
ICON = '\x0c'       # \x0c<Name> or \x0c<Name|flag>
COLOUR = '\r'       # \r<rrggbb>, \r<rrggbb|n> or \r<default>
TAB = '\t'          # \t<width> or \t<auto> after the tab itself
RULE = '\x0b'


def _tag_end(text: str, at: int) -> int:
    """Index past the `<...>` that opens at `at`, nested tags included."""
    depth = 0
    for i in range(at, len(text)):
        if text[i] == '<':
            depth += 1
        elif text[i] == '>':
            depth -= 1
            if depth == 0:
                return i + 1
    return len(text)


def plain(text: str) -> str:
    """The text the client draws, without its tooltips, icons and colours."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        tagged = i + 1 < n and text[i + 1] == '<'
        if c in (TOOLTIP, ICON, COLOUR):
            i = _tag_end(text, i + 1) if tagged else i + 1
        elif c == TAB:
            out.append(TAB)
            i = _tag_end(text, i + 1) if tagged else i + 1
        elif c == RULE:
            i += 1
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def _text(raw: bytes) -> str:
    return plain(raw.decode('latin-1'))


def _news(blob, civ_oid):
    """Each news item the civ holds, oldest first, or None when the list does
    not read."""
    items = news.items_of(blob, civ_oid)
    if items is None:
        return None
    _next_id, strings = news.read_table(blob)
    out = []
    for item in items:
        title = item['title'] or strings.get(item['title_id'], b'')
        body = item['body'] or strings.get(item['body_id'], b'')
        out.append({'type': item['type'], 'turn': item['turn'],
                    'title': _text(title), 'text': _text(body),
                    'ids': item['ids']})
    return out


def _population(galaxy, own):
    """Citizens by job on the civ's planets, plus soldiers on them and crew on
    its ships, as the Overview's population panel splits them."""
    jobs = {}
    stationed = 0
    for p in galaxy.civ_planets(own.oid):
        for job, count in p.jobs().items():
            name = state.JOBS.get(job, str(job))
            jobs[name] = jobs.get(name, 0) + count
        stationed += len(p.military)
    crew = sum(len(s.crew) for s in galaxy.civ_ships(own.oid))
    return {'jobs': jobs, 'stationed': stationed, 'crew': crew}


def _scores(blob, own):
    """The highscore list as saved, highest first, or None when it does not
    read. Each row is a civ name, its score and its reputation."""
    rows = inject_civ.score_table(blob)
    if rows is None:
        return None
    out = [{'civ': name.decode('latin-1').rstrip('\0'), 'score': score,
            'reputation': round(rep, 2), 'me': uid == own.uid}
           for uid, name, score, rep in rows]
    return sorted(out, key=lambda r: -r['score'])


def summarize(wire, civ: str) -> dict:
    """`civ`'s summary of a view in the wire form (base64 of size and zlib)."""
    blob = turn_store.decode_capped(wire)
    galaxy = load.load(blob)
    own = next((c for c in galaxy.civs.values() if c.name == civ), None)
    if own is None:
        raise ValueError(f'the view holds no civ {civ!r}')
    planets = galaxy.civ_planets(own.oid)
    out = {
        'version': VERSION,
        'turn': galaxy.turn,
        'civ': own.name,
        'reputation': round(own.reputation, 2),
        'planets': len(planets),
        'ships': len(galaxy.civ_ships(own.oid)),
        'fleets': sum(1 for f in galaxy.fleets.values() if f.owner == own.oid),
        'population': _population(galaxy, own),
    }
    if own.credits is not None:
        out['credits'] = own.credits
    scores = _scores(blob, own)
    if scores is not None:
        out['scores'] = scores
    items = _news(blob, own.oid)
    if items is not None:
        out['news'] = items
    return out


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip().split('\n\n')[1])
        return 2
    with open(argv[1], 'rb') as f:
        wire = f.read()
    print(json.dumps(summarize(wire, argv[2]), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
