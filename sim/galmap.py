"""
A map of the galaxy for the learned strategist: planes of what one civ knows,
on a grid of cells around the galaxy's centre, read by two 3 by 3 by 3
convolutions of CHANNELS each with tanh. The second layer, averaged over the
grid, joins the hidden layer of the strategist's net, and its cells at an
option's targets join that option's row. docs/RL_Training_Plan.md, "A map of
the galaxy".

The client's radar lists every sun, explored or not (the manual's FAQ, on the
tutorial page "Exploring Our Neighboring Systems"), so the grid's frame and the
sun planes tell the civ nothing it could not see. Rivals' planets come from
the civ's own rows (`Player.seen_planets`), fading with the age of the
sighting, and rivals' ships from what its admiral last saw in each orbit.

The grid is anchored to the galaxy, not to the civ's home: convolutions and
the average read the same wherever the galaxy sits in the grid, and a grid
round home would need four times the cells to hold every galaxy from every
home. The civ's own planes say where home is. Cells are 90 units, so
neighbouring suns, 115 to 200 apart, mostly sit in neighbouring cells and
the first layer reads them together.
"""
import math

import numpy as np

from . import strategy as sg

CELL = 90.0                 # two suns share a cell only when under 156 apart
GRID = (10, 4, 10)          # 900 by 360 by 900; the widest galaxy measured spans 823 by 339 by 858
CELLS = GRID[0] * GRID[1] * GRID[2]
PLANES = ('own_citizens', 'own_soldiers', 'own_fleet', 'own_colony', 'rival_citizens',
          'rival_ships', 'targets', 'explored', 'unexplored')
CHANNELS = 8
FADE = 50                   # turns for a sighting's weight to halve
MAP_KEYS = ('K1', 'k1', 'K2', 'k2', 'M', 'T')
TARGET_HEADS = ('war', 'mission')
DTYPE = np.float32          # the grids' numbers; single precision halves the memory the update reads

OFFSETS = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]
NEG = np.array([OFFSETS.index((-a, -b, -c)) for a, b, c in OFFSETS])


def _neighbours():
    """[cell, offset] -> the cell at that offset, or CELLS, a zero row, off the grid."""
    out = np.full((CELLS, len(OFFSETS)), CELLS, dtype=np.int64)
    for i in range(GRID[0]):
        for j in range(GRID[1]):
            for k in range(GRID[2]):
                for d, (a, b, c) in enumerate(OFFSETS):
                    x, y, z = i + a, j + b, k + c
                    if 0 <= x < GRID[0] and 0 <= y < GRID[1] and 0 <= z < GRID[2]:
                        out[(i * GRID[1] + j) * GRID[2] + k, d] = (x * GRID[1] + y) * GRID[2] + z
    return out


NB = _neighbours()
NB_BACK = NB[:, NEG]        # [cell, offset] -> the cell that reads this one at that offset
PADDED = tuple(n + 2 for n in GRID)
SHIFTS = [(slice(1 + a, 1 + a + GRID[0]), slice(1 + b, 1 + b + GRID[1]), slice(1 + c, 1 + c + GRID[2]))
          for a, b, c in OFFSETS]   # per offset, the padded grid's cells read at that offset


# -- what the civ knows, as planes -------------------------------------------------

def frame(g):
    """The corner of the grid, set so the galaxy's suns and planets sit at its centre."""
    pts = np.array(list(g.suns.values()) + [p.pos for p in g.planets.values()])
    centre = (pts.min(0) + pts.max(0)) / 2
    return centre - np.array(GRID) * CELL / 2


def cell_of(corner, pos):
    i, j, k = (min(n - 1, max(0, int((v - o) // CELL))) for v, o, n in zip(pos, corner, GRID))
    return (i * GRID[1] + j) * GRID[2] + k


def encode(g, pl, corner):
    """{'cells': occupied cells, 'x': their planes, 'targets': {}} for the civ
    `pl` plays; `targets` is filled per head as options are scored."""
    civ = pl.civ
    rows = {}

    def add(pos, plane, v):
        c = cell_of(corner, pos)
        if c not in rows:
            rows[c] = np.zeros(len(PLANES))
        rows[c][plane] += v

    for p in g.planets.values():
        if p.owner == civ:
            add(p.pos, 0, math.log1p(len(p.citizens)) / 4)
            add(p.pos, 1, len(p.military) / 20)
    for s in g.ships.values():
        if s.owner == civ and s.design in g.designs:
            kind = sg.kind_of(g.designs[s.design])
            if kind in ('warship', 'bomber'):
                add(s.pos, 2, 1 / 10)
            elif kind == 'colony':
                add(s.pos, 3, 1 / 3)
    for oid, (owner, pop, turn) in pl.seen_planets(g).items():
        q = g.planets.get(oid)
        if q is None:
            continue
        if owner:
            w = 0.5 ** ((g.turn - turn) / FADE)
            add(q.pos, 4, (1 + pop) / 30 * w)
            n = pl.last_seen.get(oid, 0)
            if n:
                add(q.pos, 5, n / 10 * w)
        elif q.rates:
            add(q.pos, 6, sum(q.rates) / 100)
    explored = g.civs[civ].explored
    for sid, pos in g.suns.items():
        add(pos, 7 if sid in explored else 8, 1.0)
    cells = np.array(sorted(rows), dtype=np.int64)
    return {'cells': cells, 'x': np.array([rows[c] for c in cells]).reshape(len(cells), len(PLANES)),
            'targets': {}}


def option_cells(g, pl, head, opts, corner):
    """Per option of a target head, the cells of what it aims at: a rival's
    planets the civ has seen, or the mission's planet. None for other heads."""
    if head not in TARGET_HEADS:
        return None
    seen = pl.seen_planets(g)
    out = []
    for o in opts:
        v = o['value']
        if v is None:
            out.append(np.zeros(0, dtype=np.int64))
        elif head == 'war':
            out.append(np.array(sorted({cell_of(corner, g.planets[oid].pos) for oid, (owner, _p, _t) in seen.items()
                                        if owner == v and oid in g.planets}), dtype=np.int64))
        else:
            out.append(np.array([cell_of(corner, g.planets[v].pos)], dtype=np.int64))
    return out


# -- the network --------------------------------------------------------------------

def new_map(rng, hidden):
    """The map's weights: random convolutions, and zero weights into the
    hidden layer, so a net given a map plays as it did without one."""
    c = len(PLANES)
    return {'K1': rng.normal(0, 1 / math.sqrt(27 * c), (CHANNELS, 27 * c)), 'k1': np.zeros(CHANNELS),
            'K2': rng.normal(0, 1 / math.sqrt(27 * CHANNELS), (CHANNELS, 27 * CHANNELS)),
            'k2': np.zeros(CHANNELS),
            'M': np.zeros((hidden, CHANNELS)), 'T': np.zeros((hidden, CHANNELS))}


def has_map(net):
    return 'K1' in net


def _rows(mps):
    """Each map's occupied cells as rows of all the maps' grids, one after another, and their planes."""
    cells = np.concatenate([b * (CELLS + 1) + m['cells'] for b, m in enumerate(mps)])
    return cells, np.vstack([m['x'] for m in mps])


def forward(net, mps):
    """The two layers over a list of maps at once. Layer one adds each
    occupied cell's planes into its 27 neighbours; layer two reads each
    cell's neighbours from the padded grid, one offset at a time. Returns a
    cache, and per map its layer two and its average, in `a2` and `pooled`."""
    n = len(mps)
    z1 = np.zeros((n * (CELLS + 1), CHANNELS), DTYPE)
    rows, x = _rows(mps)
    if len(rows):
        k1 = net['K1'].reshape(CHANNELS, 27, len(PLANES)).transpose(2, 1, 0).reshape(len(PLANES), -1)
        u = (x @ k1).reshape(-1, CHANNELS)                  # [cell and offset, channel]
        to = (rows - rows % (CELLS + 1))[:, None] + NB_BACK[rows % (CELLS + 1)]
        for f in range(CHANNELS):
            z1[:, f] = np.bincount(to.ravel(), u[:, f], n * (CELLS + 1))
    a1 = np.tanh(z1.reshape(n, CELLS + 1, CHANNELS)[:, :CELLS] + net['k1'].astype(DTYPE))
    pad = np.zeros((n,) + PADDED + (CHANNELS,), DTYPE)
    pad[:, 1:-1, 1:-1, 1:-1] = a1.reshape((n,) + GRID + (CHANNELS,))
    cols = np.empty((n, CELLS, 27, CHANNELS), DTYPE)
    for d, s in enumerate(SHIFTS):
        cols[:, :, d] = pad[(slice(None),) + s].reshape(n, CELLS, CHANNELS)
    cols = cols.reshape(n * CELLS, 27 * CHANNELS)
    a2 = np.tanh(cols @ net['K2'].T.astype(DTYPE) + net['k2'].astype(DTYPE)).reshape(n, CELLS, CHANNELS)
    return {'a1': a1, 'cols': cols, 'a2': a2, 'pooled': a2.mean(1)}


def target_rows(a2, cells):
    """Per option, one map's layer two averaged over the option's target cells, zeros for none."""
    return np.array([a2[c].mean(0) if len(c) else np.zeros(CHANNELS) for c in cells])


def extra(net, cache, b, cells):
    """What map `b` adds to the hidden layer's input, per option row."""
    out = net['M'] @ cache['pooled'][b]
    if cells is None:
        return out
    return out + target_rows(cache['a2'][b], cells) @ net['T'].T


def backward(net, mps, cache, d_pre):
    """Gradients of the map's weights summed over the maps, from d_pre: per
    map, per head, the gradient of the hidden layer's input (rows, hidden)
    and the head's target cells or None."""
    n = len(mps)
    a2 = cache['a2']
    g = {k: np.zeros_like(net[k]) for k in MAP_KEYS}
    d_pooled = np.zeros((n, CHANNELS))
    d_a2 = np.zeros((n, CELLS, CHANNELS), DTYPE)
    for b, heads in enumerate(d_pre):
        for dp, cells in heads:
            s = dp.sum(0)
            g['M'] += np.outer(s, cache['pooled'][b])
            d_pooled[b] += net['M'].T @ s
            if cells is not None:
                g['T'] += dp.T @ target_rows(a2[b], cells)
                dt = dp @ net['T']
                for r, c in enumerate(cells):
                    if len(c):
                        d_a2[b, c] += dt[r] / len(c)
    d_a2 += d_pooled[:, None, :] / CELLS
    d_z2 = (d_a2 * (1 - a2 ** 2)).reshape(n * CELLS, CHANNELS)
    g['K2'] = (d_z2.T @ cache['cols']).astype(float)
    g['k2'] = d_z2.sum(0, dtype=float)
    d_cols = (d_z2 @ net['K2'].astype(DTYPE)).reshape(n, CELLS, 27, CHANNELS)
    d_pad = np.zeros((n,) + PADDED + (CHANNELS,), DTYPE)
    for d, s in enumerate(SHIFTS):
        d_pad[(slice(None),) + s] += d_cols[:, :, d].reshape((n,) + GRID + (CHANNELS,))
    d_z1 = d_pad[:, 1:-1, 1:-1, 1:-1].reshape(n, CELLS, CHANNELS) * (1 - cache['a1'] ** 2)
    g['k1'] = d_z1.sum((0, 1), dtype=float)
    rows, x = _rows(mps)
    if len(rows):
        d_z1z = np.concatenate([d_z1, np.zeros((n, 1, CHANNELS), DTYPE)], 1).reshape(-1, CHANNELS)
        gath = d_z1z[(rows - rows % (CELLS + 1))[:, None] + NB_BACK[rows % (CELLS + 1)]]
        g['K1'] = np.einsum('ndf,nc->fdc', gath, x).reshape(CHANNELS, -1).astype(float)
    return g
