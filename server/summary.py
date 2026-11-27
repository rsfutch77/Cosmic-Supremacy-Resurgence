"""
summary.py: what the companion app shows of one civ's view of a turn

    import summary
    out = summary.summarize(wire)               # the view as `/turn` serves it
    out = summary.summarize(wire, civ='Pala')   # name the civ when unsure

    python summary.py <view.b64> [civ]          # print it as JSON

Runs on the phone under Pyodide and on a PC alike, so it imports only the
standard library and the project's own parsers, never anything installed.

Reads only the view it is given. A field the view does not hold is left out.
This is the Pyodide spike's cut: the turn, the Overview counts and the news.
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
from sim import load                                            # noqa: E402

# Bumped when a field changes meaning, so a cached summary is rebuilt.
VERSION = 1


def _text(raw: bytes) -> str:
    return raw.decode('latin-1')


def _news(blob, civ_oid):
    _next_id, strings = news.read_table(blob)
    out = []
    for item in news.items_of(blob, civ_oid):
        title = item['title'] or strings.get(item['title_id'], b'')
        body = item['body'] or strings.get(item['body_id'], b'')
        out.append({'type': item['type'], 'turn': item['turn'],
                    'title': _text(title), 'body': _text(body)})
    return out


def summarize(wire, civ: str = None) -> dict:
    """The summary of a view in the wire form (base64 of size and zlib)."""
    blob = turn_store.decode_capped(wire)
    galaxy = load.load(blob)
    if civ is None:
        own = galaxy.civs.get(galaxy.player)
    else:
        own = next((c for c in galaxy.civs.values() if c.name == civ), None)
    if own is None:
        raise ValueError(f'the view holds no civ {civ or galaxy.player!r}')
    planets = galaxy.civ_planets(own.oid)
    out = {
        'version': VERSION,
        'turn': galaxy.turn,
        'civ': own.name,
        'planets': len(planets),
        'citizens': sum(len(p.citizens) for p in planets),
        'ships': len(galaxy.civ_ships(own.oid)),
        'fleets': sum(1 for f in galaxy.fleets.values() if f.owner == own.oid),
        'news': _news(blob, own.oid),
    }
    if own.credits is not None:
        out['credits'] = own.credits
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip().split('\n\n')[1])
        return 2
    with open(argv[1], 'rb') as f:
        wire = f.read()
    print(json.dumps(summarize(wire, argv[2] if len(argv) > 2 else None),
                     indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
