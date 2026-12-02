"""
test_galmap.py: the strategist's map of the galaxy
==================================================
    py -3.14 sim\\tests\\test_galmap.py

Numpy, so Python 3.14. Checks that the map's convolutions match a plain
convolution, that its gradients match finite differences and add up over
maps read together, that a map with
zero weights into the hidden layer changes no score and no game, that every
measured galaxy fits the grid, and that the planes read what the civ knows.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from sim import pool as pools                                   # noqa: E402,F401
from sim import galaxies                                        # noqa: E402
from sim import galmap                                          # noqa: E402
from sim import learn                                           # noqa: E402

import numpy as np                                              # noqa: E402

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def plain_conv(x, k, b):
    """A 3 by 3 by 3 convolution with zero padding, cell by cell."""
    gx, gy, gz = galmap.GRID
    c = x.shape[-1]
    x = x.reshape(gx, gy, gz, c)
    pad = np.zeros((gx + 2, gy + 2, gz + 2, c))
    pad[1:-1, 1:-1, 1:-1] = x
    k = k.reshape(k.shape[0], 27, c)
    out = np.zeros((gx, gy, gz, k.shape[0]))
    for d, (a, bb, cc) in enumerate(galmap.OFFSETS):
        out += pad[1 + a:1 + a + gx, 1 + bb:1 + bb + gy, 1 + cc:1 + cc + gz] @ k[:, d, :].T
    return np.tanh(out.reshape(-1, k.shape[0]) + b)


def random_map(rng, n=40):
    cells = np.sort(rng.choice(galmap.CELLS, n, replace=False))
    # cells on the grid's faces and corners, where padding matters
    cells[:2] = (0, galmap.CELLS - 1)
    cells = np.unique(cells)
    return {'cells': cells, 'x': rng.random((len(cells), len(galmap.PLANES))), 'targets': {}}


def decision(rng, net, mp):
    """Rows for a posture head and the two target heads, as a decision records them."""
    rows = []
    for head, n in (('posture', 4), ('war', 3), ('mission', 4)):
        x = rng.normal(0, 1, (n, learn.WIDTH))
        if head in galmap.TARGET_HEADS:
            mp['targets'][head] = [np.zeros(0, dtype=np.int64)] + [
                rng.choice(galmap.CELLS, int(rng.integers(1, 4)), replace=False) for _ in range(n - 1)]
        rows.append((head, x, int(rng.integers(n)), 0.0))
    cache = galmap.forward(net, [mp])
    out = []
    for head, x, k, _old in rows:
        z = learn.forward(net, x, galmap.extra(net, cache, 0, mp['targets'].get(head)))[0]
        out.append((head, x, k, float(np.log(learn.softmax(z)[k]))))
    return out


def objective(net, rows, mp, adv, ent):
    """PPO's objective before clipping, plus the entropy bonus, summed over heads."""
    cache = galmap.forward(net, [mp])
    total = 0.0
    for head, x, k, old in rows:
        p = learn.softmax(learn.forward(net, x, galmap.extra(net, cache, 0, mp['targets'].get(head)))[0])
        total += adv * math.exp(math.log(p[k]) - old) - ent * float(np.sum(p * np.log(p)))
    return total


def main():
    rng = np.random.default_rng(3)
    single = galmap.DTYPE
    galmap.DTYPE = np.float64       # exact enough for finite differences; single precision is checked after
    print('the convolutions')
    net = learn.new_net(rng, learn.WIDTH, learn.HIDDEN)
    net.update(galmap.new_map(rng, learn.HIDDEN))
    net['k1'] = rng.normal(0, 0.1, galmap.CHANNELS)
    mp = random_map(rng)
    dense = np.zeros((galmap.CELLS, len(galmap.PLANES)))
    dense[mp['cells']] = mp['x']
    cache = galmap.forward(net, [random_map(np.random.default_rng(9)), mp])
    a1 = plain_conv(dense, net['K1'], net['k1'])
    check('layer one matches a plain convolution', bool(np.allclose(cache['a1'][1], a1, atol=1e-12)))
    check('layer two matches a plain convolution',
          bool(np.allclose(cache['a2'][1], plain_conv(a1, net['K2'], net['k2']), atol=1e-12)))

    print('gradients')
    for key in ('M', 'T'):
        net[key] = rng.normal(0, 0.3, net[key].shape)
    rows = decision(rng, net, mp)
    adv, ent = 0.7, 0.05
    g, _stats = learn.grads_mapped(net, [(rows, mp, adv)], 10.0, ent)
    eps = 1e-6
    for key in ('K1', 'k1', 'K2', 'k2', 'M', 'T', 'W1', 'w2'):
        worst = 0.0
        for _ in range(6):
            idx = tuple(int(rng.integers(n)) for n in net[key].shape)
            keep = net[key][idx]
            net[key][idx] = keep + eps
            up = objective(net, rows, mp, adv, ent)
            net[key][idx] = keep - eps
            down = objective(net, rows, mp, adv, ent)
            net[key][idx] = keep
            num = (up - down) / (2 * eps)
            worst = max(worst, abs(num - g[key][idx]) / max(1e-6, abs(num) + abs(g[key][idx])))
        check(f'{key} matches finite differences', worst < 1e-5)
    other = random_map(rng, 25)
    rows2 = decision(rng, net, other)
    both, _s = learn.grads_mapped(net, [(rows, mp, adv), (rows2, other, -0.4)], 10.0, ent)
    one, _s = learn.grads_mapped(net, [(rows2, other, -0.4)], 10.0, ent)
    check('maps read together add their gradients',
          all(np.allclose(both[k], g[k] + one[k], atol=1e-12) for k in g), True)
    galmap.DTYPE = single
    g32, _s = learn.grads_mapped(net, [(rows, mp, adv)], 10.0, ent)
    check('single precision gives the same gradients to 1e-4',
          max(float(np.abs(g32[k] - g[k]).max() / (np.abs(g[k]).max() + 1e-9)) for k in g) < 1e-4)
    check('and returns them in double precision', {g32[k].dtype for k in g}, {np.dtype(float)})

    print('a map that starts as the net without it')
    plain = learn.new_net(np.random.default_rng(1), learn.WIDTH, learn.HIDDEN)
    mapped = dict(plain, **galmap.new_map(np.random.default_rng(2), learn.HIDDEN))
    x = rng.normal(0, 1, (5, learn.WIDTH))
    z0 = learn.forward(plain, x)[0]
    z1 = learn.forward(mapped, x, galmap.extra(mapped, galmap.forward(mapped, [mp]), 0, None))[0]
    check('zero weights into the hidden layer change no score', bool(np.array_equal(z0, z1)))
    job = dict(opponents=['farmer'], galaxy=learn.JUDGE_SEED - 7, seat=0, seed=5, sample=True, record=True,
               turns=60)
    a, b = learn.play(dict(job, learner=plain)), learn.play(dict(job, learner=mapped))
    check('nor any choice in a game', [[r[2] for r in rows] for rows, _t, _m in a['steps']],
          [[r[2] for r in rows] for rows, _t, _m in b['steps']])
    check('a net without a map records none', {m is None for _r, _t, m in a['steps']}, {True})
    check('a net with one records it', {m is None for _r, _t, m in b['steps']}, {False})

    print('the grid')
    worst = 0.0
    specs = list(range(60)) + [learn.JUDGE_SEED + i for i in range(30)] + galaxies.client_names('client')[:10]
    for s in specs:
        g = galaxies.of(s)
        corner = galmap.frame(g)
        pts = np.array(list(g.suns.values()) + [p.pos for p in g.planets.values()])
        inside = (pts - corner) / (np.array(galmap.GRID) * galmap.CELL)
        worst = max(worst, float(inside.max()), float(1 - inside.min()))
    check('every galaxy measured fits the grid', worst < 1.0)

    g = galaxies.of(learn.JUDGE_SEED - 7)
    pl = learn.Strategist(mapped, sorted(g.civs)[0]).player
    corner = galmap.frame(g)
    mp = galmap.encode(g, pl, corner)
    planes = dict(zip(galmap.PLANES, mp['x'].sum(0)))
    home = [p for p in g.planets.values() if p.owner == pl.civ]
    check('own citizens are on the map', planes['own_citizens'] > 0)
    check('each sun is explored or not, once', round(planes['explored'] + planes['unexplored']), len(g.suns))
    check('no rival is seen before looking', planes['rival_citizens'], 0.0)
    check('the home planet\'s cell holds its citizens',
          float(mp['x'][list(mp['cells']).index(galmap.cell_of(corner, home[0].pos)), 0]) > 0)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
