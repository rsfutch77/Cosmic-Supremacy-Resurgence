"""
test_training_tools.py: the training tools from gsbp's lessons
==============================================================
    py -3.14 sim\\tests\\test_training_tools.py

Numpy, so Python 3.14. Checks that pools leave a logical core free and run
below normal priority with one BLAS thread, that the code stamp ignores the
tool modules, that PPO's KL and clip readings are right at the edges, that a
run's seed changes its nets, that the assessment galaxies are not the
evaluation ones, that rivals' features read per rival, that a filmed game
ends as it does unfilmed, and that a film's events show how a homeworld fell.
"""
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from sim import pool as pools                                   # noqa: E402
from sim import assess                                          # noqa: E402
from sim import film as film_                                   # noqa: E402
from sim import viewer                                          # noqa: E402
from sim import learn                                           # noqa: E402

import numpy as np                                              # noqa: E402

PASS, FAIL = [], []
YARDSTICK_TAKES = 69                # a Single Player assessment game where the yardstick takes the other civ's home


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def main():
    print('pools')
    cores = os.cpu_count() or 2
    check('one run leaves a core for itself and one free', pools.spare_workers(1), max(1, cores - 2))
    check('three runs split what is left', 3 * (pools.spare_workers(3) + 1) <= cores - 1, True)
    check('numpy runs one BLAS thread a process', os.environ.get('OPENBLAS_NUM_THREADS'), '1')

    print('the code stamp')
    a = learn.stamp()
    check('the stamp is the same twice', learn.stamp(), a)
    check('tool modules stay out of it', {'assess.py', 'checks.py', 'watch.py', 'pool.py'} <= learn.UNSTAMPED)

    print('PPO readings')
    rng = np.random.default_rng(0)
    net = learn.new_net(rng, 4, 8)
    x = rng.normal(size=(3, 4))
    p = learn.softmax(learn.forward(net, x)[0])
    _g, ent, kl, clipped = learn.grads_policy(net, x, 1, 1.0, math.log(p[1]), 0.2, 0.01)
    check('an unmoved choice reads no KL and no clip', (round(kl, 12), clipped), (0.0, False))
    check('entropy is in nats, at most log of the options', 0 < ent <= math.log(3) + 1e-9)
    _g, _e, kl, clipped = learn.grads_policy(net, x, 1, 1.0, math.log(p[1]) - 1.0, 0.2, 0.01)
    check('a choice now far likelier than when drawn reads KL and is clipped', (kl > 0.5, clipped), (True, True))

    print('seeds')
    n0 = learn.new_net(np.random.default_rng(0), learn.WIDTH, learn.HIDDEN)
    n1 = learn.new_net(np.random.default_rng(1), learn.WIDTH, learn.HIDDEN)
    check('two seeds start two different nets', bool(np.allclose(n0['W1'], n1['W1'])), False)
    evals = {j['galaxy'] for j in learn.judge_jobs('x', ['a'], 'drawn')}
    assessed = {j['galaxy'] for j in assess.jobs_for('x', 'field, drawn')}
    hard = {j['galaxy'] for j in assess.hard_jobs('x')} - {None}
    check('assessment galaxies are not the evaluation ones', evals & assessed, set())
    check('nor are the hard ones', (evals | assessed) & hard, set())
    check('training never draws them', min(evals | assessed | hard) >= learn.JUDGE_SEED)
    check('the hard matches number 64', len(assess.hard_jobs('x')), 64)
    client = assess.jobs_for('x', 'held out, client')
    names = learn.galaxies.client_names()
    check('each client-built galaxy is played from both seats',
          sorted((j['galaxy'], j['seat']) for j in client), [(n, s) for n in names for s in (0, 1)])
    check('and loads with two civs and their homes',
          all(len(learn.galaxies.of(n).homes) == 2 for n in names[:3]) and bool(names))
    judging = learn.galaxies.client_names('judge')
    check('the judging galaxies are a set of their own', (len(judging), set(judging) & set(names)), (50, set()))
    check('validation opponents are neither trained with nor assessed on',
          set(learn.VALIDATION) & (set(learn.sweep.strategies()) | set(learn.HELD_OUT)), set())
    rng = np.random.default_rng(3)
    drawn = [learn.random_plan(rng) for _ in range(500)]
    taken = list(learn.HELD_OUT.values()) + list(learn.VALIDATION.values())
    check('random schedules are many and never a held-out or validation one',
          (len({str(p) for p in drawn}) > 400, any(p in taken for p in drawn)), (True, False))
    check('each opens at turn 0 at peace, and its turns rise',
          all(p[0][0] == 0 and not p[0][3] and [t for t, *_ in p] == sorted({t for t, *_ in p}) for p in drawn))

    print('features')
    check('the state, option, stock and tail columns are as wide as the net reads',
          len(learn.STATE) + len(learn.OPTION) + len(learn.STOCKS) + len(learn.TAIL), learn.WIDTH)
    check('400 citizens read 1', round(math.log1p(400) / learn.CITIZENS_LOG, 9), 1.0)

    print('tools')
    env = learn.Env(learn.galaxies.of(learn.JUDGE_SEED - 3), horizon=20, observe=False, reward=False)
    env.reset()
    civ = sorted(env.g.civs)[0]
    old = learn.new_net(np.random.default_rng(0), len(learn.STATE) + learn.OPTION.index('head_colony'),
                        learn.HIDDEN)                               # the columns before the tool heads
    path = os.path.join(tempfile.mkdtemp(), 'old.npz')
    np.savez(path, **old)
    s = learn.Strategist(learn.load(path), civ)
    s.decide(env.g)
    pl = s.player
    check('a net from before the tools keeps the tables',
          (pl.colony_ships, pl.settle_reach, pl.recruit, pl.food_margin, pl.science_share, pl.builds),
          ({}, learn.sg.SETTLE_REACH, {}, {}, {}, {}))
    net = {k: np.zeros_like(v) for k, v in learn.new_net(np.random.default_rng(0), learn.WIDTH, learn.HIDDEN).items()}
    col = {k: len(learn.STATE) + i for i, k in enumerate(learn.OPTION)}
    net['W1'][0, col['colony_ships']], net['W1'][0, col['colony_table']], net['w2'][0] = 1.0, -1.0, 1.0
    s = learn.Strategist(net, civ)
    s.decide(env.g)
    check('a net that wants the most colony ships keeps them in hand in every posture',
          s.player.colony_ships, dict.fromkeys(learn.sg.POSTURES, max(n for n in learn.COLONY_SHIPS if n)))
    net = {k: np.zeros_like(v) for k, v in net.items()}
    net['W1'][0, col['science']], net['W1'][0, col['science_table']] = 1.0, -1.0
    net['W1'][0, col['builds_grow']], net['w2'][0] = 1.0, 1.0
    s = learn.Strategist(net, civ)
    s.decide(env.g)
    check('and one that wants the most science and the grow builds has them in every posture',
          (s.player.science_share, s.player.builds),
          (dict.fromkeys(learn.sg.POSTURES, max(v for v in learn.SCIENCE_SHARE if v)),
           dict.fromkeys(learn.sg.POSTURES, learn.sg.BUILDS['grow'])))

    print('films')
    job = dict(learner=learn.YARDSTICK, opponents=['arm/weapons'], galaxy=learn.JUDGE_SEED - 3, seat=1,
               seed=0, sample=False, record=False, turns=20)
    film, result = film_.record(job, {'model': 'yardstick', 'title': 'check'})
    check('a film keeps a frame a turn', len(film['frames']), 20)
    check('a filmed game ends as the same game unfilmed', result['margin'], learn.play(job)['margin'])
    check('the film names the scored civ by the model', film['players'][film['me']], 'yardstick')
    page = viewer.page(film)
    check('the page carries the film', '__DATA__' not in page and '"frames"' in page)
    check('and has the video layout the films are shot in', 'body.video' in page)

    print('events')
    job = assess.jobs_for(learn.YARDSTICK, 'field, source')[YARDSTICK_TAKES]
    film, result = film_.record(job, {'model': 'yardstick', 'title': 'check'})
    events = [(fr['turn'], e) for fr in film['frames'] for e in fr['events']]
    taken = [(t, e) for t, e in events if e['kind'] == 'captured' and e['home']]
    check('the yardstick takes the homeworld in this game', result['took'], 1)
    check('a taken homeworld is a capture event', len(taken), result['took'])
    if taken:
        t, e = taken[0]
        check('the landing that took it is there the same turn',
              any(u == t and x['kind'] == 'landing' and x['taken'] and x['planet'] == e['planet']
                  for u, x in events), True)
        check('and a battle at that planet before it',
              any(u <= t and x['kind'] == 'battle' and x['planet'] == e['planet'] for u, x in events), True)
    wars = [e for _t, e in events if e['kind'] == 'war']
    check('the war is declared once, by the civ whose goal it was', [e['by'] for e in wars][:1],
          [195])
    them = next(c for c in wars[0]['civs'] if c != wars[0]['by'])
    check('an event reads as a line', viewer.describe(wars[0], film['names']).endswith(
        'declares war on ' + film['names'][str(them)]), True)

    print('rewards')
    check('harm is none at every rival\'s peak and all for a rival with no citizens left',
          (learn.harm({1: 5, 2: 8}, {1: 5, 2: 8}, [1, 2]), learn.harm({1: 0, 2: 4}, {1: 5, 2: 8}, [1, 2])),
          (0.0, 0.75))
    g = learn.galaxies.of(learn.JUDGE_SEED - 5, (6, 6))
    check('a run\'s suns per civ size its drawn galaxies', len(g.suns), max(learn.galaxies.MIN_SUNS, 6 * len(g.civs)))
    check('judging games carry the run\'s game',
          {j['reward'] for j in learn.judge_jobs('x', ['a'], 'judge', game={'reward': 'survival'})}, {'survival'})
    net = learn.new_net(np.random.default_rng(0), learn.WIDTH, learn.HIDDEN)
    base = dict(learner=net, opponents=['arm/weapons'], galaxy=learn.JUDGE_SEED - 3, seat=1,
                seed=0, sample=True, record=True, turns=20)
    games = {k: learn.play(dict(base, reward=k)) for k in learn.REWARDS}
    check('each reward scores its own measure',
          [games[k]['score'] for k in learn.REWARDS], [games['margin']['margin'], games['margin']['killed'], 1.0])
    check('survival pays only at the end', list(games['survival']['rewards'][:-1]),
          [0.0] * (len(games['survival']['rewards']) - 1))
    check('the reward changes no play', len({(g['margin'], len(g['steps'])) for g in games.values()}), 1)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
