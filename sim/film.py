"""
A video of one game, for seeing by eye how a trained strategist plays.

    py -3.14 -m sim.film MODEL [--pick median|worst|best] [--suite SUITE]
    py -3.14 -m sim.film MODEL --galaxy SEED|source --seat N --vs STRATEGY [...]
    py -3.14 -m sim.film --again FILM.json

MODEL is a run (its best.npz), a .npz path, or `yardstick`. With --pick, the
game is one of the model's assessment games (sim/assess.py), the one at the
median, lowest or highest margin of the suite; it replays the same game, so
its margin must match the saved one. Every film is a .json of the game's
frames, an .mp4, a PNG of the last frame and a page to step through it
(sim/viewer.py), in sim/corpus/films/. --again draws a saved .json again
without replaying it.

A frame is one turn:
- The map: planets in their owner's colour, sized by citizens, unowned ones
  hollow, homeworlds ringed; ships as small dots in their owner's colour. An
  event's mark stays on its planet for viewer.MARK_TURNS turns: an orange ring
  for a battle, a triangle for a landing, a thick ring in the new owner's
  colour for a capture; the newest events are listed under the map.
- Bars: each civ's citizens, completed techs and fleet strength (sim/reward.py),
  each on an axis fixed for the whole game, so growth reads as growth.
- The strip: each civ's posture and research line over the turns so far, a
  dark band while it is at war, marks for its battles, landings and captures,
  and a black cross where it lost its homeworld.
"""
import argparse
import json
import os
import shutil
import subprocess

from . import pool  # noqa: F401  (before numpy: it limits numpy's threads)

import numpy as np

from . import assess
from . import learn
from . import reward as rw
from . import orders as od
from . import strategy as sg
from . import viewer
from .viewer import BATTLE_COLOUR, LINE_COLOURS, MARK_TURNS, PALETTE, POSTURE_COLOURS, WAR_COLOUR

OUT = os.path.join(os.path.dirname(learn.OUT), 'films')
FPS = 12
HOLD_S = 3                          # the last frame stays this long
SIZE = (12.8, 7.2)                  # inches at DPI: a 1280 by 720 video
DPI = 100
TICKER = 4                          # events listed under the map


def label_of(spec):
    return 'learned' if isinstance(spec, dict) else spec


def events_of(g, seen, owners_before, wars_before):
    """The turn's events: battles and landings from the civs' news (`seen`
    holds how much of each civ's news is read), captures from planets that
    changed civ, and wars begun and ended from the stances."""
    out, battles = [], {}
    reports = {}
    for c, civ in g.civs.items():
        for _turn, (kind, what) in civ.news[seen.get(c, 0):]:
            if kind == 'battle':
                reports[id(what)] = what
            elif kind == 'landing':
                out.append({'kind': 'landing', 'planet': what['planet'], 'civ': c,
                            'landed': what['landed'], 'taken': what['taken']})
        seen[c] = len(civ.news)
    for r in reports.values():
        b = battles.setdefault(r['planet'], {'kind': 'battle', 'planet': r['planet'], 'sides': {}})
        for c, side in r['sides'].items():
            ships, destroyed = b['sides'].get(c, (0, 0))
            b['sides'][c] = (ships + side['ships'], destroyed + side['destroyed'])
    for b in battles.values():
        b['sides'] = [[c, s, d] for c, (s, d) in sorted(b['sides'].items())]
        out.append(b)
    homes = set(g.homes.values())
    for (oid, p), was in zip(g.planets.items(), owners_before):
        if was and p.owner and p.owner != was:
            out.append({'kind': 'captured', 'planet': oid, 'from': was, 'to': p.owner, 'home': oid in homes})
    wars = {tuple(sorted((c, o))) for c, civ in g.civs.items() for o, s in civ.stances.items() if s == od.WAR}
    out += [{'kind': 'war', 'civs': list(pair)} for pair in sorted(wars - wars_before)]
    out += [{'kind': 'peace', 'civs': list(pair)} for pair in sorted(wars_before - wars)]
    return out, wars


def recorder(frames):
    """A `watch` for learn.play that appends one frame a turn."""
    seen, last = {}, {'owners': None, 'wars': set()}

    def watch(g, sides, me):
        owners = [p.owner for p in g.planets.values()]
        events, last['wars'] = events_of(g, seen, last['owners'] or owners, last['wars'])
        last['owners'] = owners
        for e in events:
            if e['kind'] == 'war':
                a, b = e['civs']
                goal = getattr(getattr(sides.get(b), 'player', None), 'goals', None)
                e['by'] = b if goal is not None and goal.war == a else a
        civs = {}
        for c in sorted(g.civs):
            mine = [p for p in g.planets.values() if p.owner == c]
            goals = getattr(getattr(sides.get(c), 'player', None), 'goals', None) or sg.Goals()
            civs[str(c)] = {
                'citizens': sum(len(p.citizens) for p in mine), 'planets': len(mine),
                'techs': len(g.civs[c].completed or ()), 'strength': round(rw.strength(g, c), 1),
                'posture': goals.posture, 'line': goals.line,
                'war': [o for o, s in g.civs[c].stances.items() if s == od.WAR],
                'home': g.homes.get(c) is not None and g.planets[g.homes[c]].owner == c}
        frames.append({
            'turn': g.turn,
            'owners': owners,
            'citizens': [len(p.citizens) for p in g.planets.values()],
            'ships': [[round(s.pos[0], 1), round(s.pos[2], 1), s.owner] for s in g.ships.values()],
            'civs': civs, 'events': events})
    return watch


def record(job, labels):
    """Play `job` with learn.play and keep every turn: (film, result)."""
    frames = []
    g0 = learn.galaxies.source() if job['galaxy'] is None else learn.galaxies.draw(job['galaxy'])
    result = learn.play(job, watch=recorder(frames))
    civs = sorted(g0.civs)
    me = civs[job['seat'] % len(civs)]
    names = iter(job['opponents'] * len(civs))
    who = {str(c): labels['model'] if c == me else label_of(next(names)) for c in civs}
    film = {
        'title': labels['title'], 'galaxy': job['galaxy'], 'seat': job['seat'], 'me': str(me),
        'names': {str(c): g0.civs[c].name for c in civs}, 'players': who,
        'homes': {str(c): oid for c, oid in g0.homes.items()},
        'planets': [[oid, round(p.pos[0], 1), round(p.pos[2], 1)] for oid, p in g0.planets.items()],
        'suns': [[round(p[0], 1), round(p[2], 1)] for p in g0.suns.values()],
        'margin': result['margin'], 'took': result['took'], 'lost': result['lost'],
        'frames': frames}
    return film, result


def picked(learner, suite, how, saved_path):
    """The assessment job at the median, lowest or highest margin of a suite,
    and the margin it ended with."""
    with open(saved_path) as f:
        rows = json.load(f)['suites'][suite]
    order = sorted(range(len(rows)), key=lambda i: rows[i]['margin'])
    i = {'median': order[len(order) // 2], 'worst': order[0], 'best': order[-1]}[how]
    return assess.jobs_for(learner, suite)[i], rows[i]['margin'], i


def model_of(arg):
    """(learner, label, assessment path) for a run, a .npz or the yardstick."""
    if arg == 'yardstick':
        return learn.YARDSTICK, 'yardstick', assess.YARDSTICK_FILE
    path = arg if arg.endswith('.npz') else os.path.join(learn.OUT, arg, 'best.npz')
    run = os.path.basename(os.path.dirname(path))
    return learn.load(path), f'{run} {os.path.basename(path)[:-4]}', assess.saved(path)


# -- drawing -----------------------------------------------------------------------

def colours(film):
    return {c: PALETTE[i % len(PALETTE)] for i, c in enumerate(sorted(film['names'], key=int))}


def tops(film):
    """Each bar chart's axis end over the whole game."""
    out = {}
    for key in ('citizens', 'techs', 'strength'):
        out[key] = max(1.0, max(f['civs'][c][key] for f in film['frames'] for c in f['civs'])) * 1.12
    return out


def compact(v):
    for unit, size in (('M', 1e6), ('k', 1e3)):
        if abs(v) >= size:
            return f'{v / size:.1f}{unit}'
    return f'{v:.0f}'


def runs(values):
    """[(start, length, value)] of equal values in a row."""
    out, start = [], 0
    for i in range(1, len(values) + 1):
        if i == len(values) or values[i] != values[start]:
            out.append((start, i - start, values[start]))
            start = i
    return out


def draw(fig, film, n, top, col):
    """Frame n of the film on `fig`."""
    import matplotlib.gridspec as gridspec
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.ticker import FuncFormatter
    fig.clf()
    f = film['frames'][n]
    civs = sorted(film['names'], key=int)
    gs = gridspec.GridSpec(4, 2, figure=fig, width_ratios=[1.2, 1], height_ratios=[1, 1, 1, 1.15],
                           left=0.075, right=0.85, top=0.93, bottom=0.05, wspace=0.12, hspace=0.45)
    fig.suptitle(f'{film["title"]}    turn {f["turn"]}', x=0.03, ha='left', fontsize=13)

    ax = fig.add_subplot(gs[0:3, 0])
    xs = [p[1] for p in film['planets']]
    ys = [p[2] for p in film['planets']]
    if film['suns']:
        sx, sy = zip(*film['suns'])
        ax.scatter(sx, sy, s=10, c='#e0b21b', alpha=0.35, linewidths=0)
    homes = set(film['homes'].values())
    for (oid, x, y), owner, pop in zip(film['planets'], f['owners'], f['citizens']):
        size = 14 + 5 * pop
        if owner and str(owner) in col:
            ax.scatter([x], [y], s=size, c=col[str(owner)], linewidths=0, zorder=3)
        else:
            ax.scatter([x], [y], s=14, facecolors='none', edgecolors='#9e9e9e', linewidths=0.8, zorder=2)
        if oid in homes:
            ax.scatter([x], [y], s=size + 120, facecolors='none', edgecolors='#333333', linewidths=1.0, zorder=4)
    for c in civs:
        pts = [(s[0], s[1]) for s in f['ships'] if str(s[2]) == c]
        if pts:
            px, py = zip(*pts)
            ax.scatter(px, py, s=5, marker='^', c=col[c], alpha=0.8, linewidths=0, zorder=5)
    at = {p[0]: (p[1], p[2]) for p in film['planets']}
    for j in range(max(0, n - MARK_TURNS + 1), n + 1):
        fade = 1 - (n - j) / MARK_TURNS
        for e in film['frames'][j]['events']:
            if e.get('planet') not in at:
                continue
            x, y = at[e['planet']]
            if e['kind'] == 'battle':
                ax.scatter([x], [y], s=420, facecolors='none', edgecolors=BATTLE_COLOUR, linewidths=2.2,
                           alpha=fade, zorder=6)
            elif e['kind'] == 'landing':
                ax.scatter([x], [y], s=260, marker='^', facecolors='none', edgecolors=col.get(str(e['civ']), 'k'),
                           linewidths=1.8, alpha=fade, zorder=6)
            elif e['kind'] == 'captured':
                ax.scatter([x], [y], s=900, facecolors='none', edgecolors=col.get(str(e['to']), 'k'),
                           linewidths=3.5, alpha=fade, zorder=6)
    recent = [(fr['turn'], e) for fr in film['frames'][:n + 1] for e in fr['events']][-TICKER:]
    if recent:
        ax.text(0.01, 0.01, '\n'.join(f'{t:>3}  {viewer.describe(e, film["names"])}' for t, e in reversed(recent)),
                transform=ax.transAxes, va='bottom', ha='left', fontsize=6.5, family='monospace', zorder=7,
                bbox=dict(boxstyle='round,pad=0.3', facecolor='white', edgecolor='#cccccc', alpha=0.85))
    pad =0.05 * max(max(xs) - min(xs), max(ys) - min(ys), 1)
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.set_ylim(min(ys) - pad, max(ys) + pad)
    ax.set_aspect('equal')
    ax.set_xticks([])
    ax.set_yticks([])
    handles = [ax.scatter([], [], s=40, c=col[c],
                          label=f'{film["names"][c]}: {film["players"][c]}' + ('  (home lost)' if not f['civs'][c]['home'] else ''))
               for c in civs]
    ax.legend(handles=handles, loc='upper left', fontsize=8, framealpha=0.85)

    for row, (key, title) in enumerate((('citizens', 'Growth: citizens'), ('techs', 'Science: techs completed'),
                                        ('strength', 'Strength: fleet'))):
        bx = fig.add_subplot(gs[row, 1])
        vals = [f['civs'][c][key] for c in civs]
        bx.barh(range(len(civs)), vals, color=[col[c] for c in civs])
        bx.set_xlim(0, top[key])
        bx.set_yticks(range(len(civs)), [film['names'][c] for c in civs], fontsize=8)
        bx.invert_yaxis()
        bx.set_title(title, fontsize=10, loc='left')
        bx.tick_params(axis='x', labelsize=7)
        bx.xaxis.set_major_formatter(FuncFormatter(lambda v, _p: compact(v)))
        for i, v in enumerate(vals):
            bx.text(v + top[key] * 0.01, i, compact(v), va='center', fontsize=8)

    strip = gridspec.GridSpec(1, 1, figure=fig, left=0.1, right=0.755,
                              top=gs[3, :].get_position(fig).y1, bottom=0.05)
    sx = fig.add_subplot(strip[0, 0])
    turns = [fr['turn'] for fr in film['frames']]
    last = turns[-1]
    shown = film['frames'][:n + 1]
    ticks, names = [], []
    for k, c in enumerate(civs):
        y0 = k * 3
        for key, palette, dy in (('posture', POSTURE_COLOURS, 0.2), ('line', LINE_COLOURS, 1.1)):
            for start, length, value in runs([fr['civs'][c][key] for fr in shown]):
                sx.broken_barh([(turns[start], length)], (y0 + dy, 0.8), color=palette.get(value, '#cccccc'))
        for start, length, value in runs([bool(fr['civs'][c]['war']) for fr in shown]):
            if value:
                sx.broken_barh([(turns[start], length)], (y0 + 2.0, 0.35), color=WAR_COLOUR)
        lost = next((fr['turn'] for fr in shown if not fr['civs'][c]['home']), None)
        if lost is not None:
            sx.plot([lost], [y0 + 1.1], marker='X', color='black', markeredgecolor='white', markersize=9)
        marks = {'battle': [], 'landing': [], 'captured': []}
        for fr in shown:
            for e in fr['events']:
                if e['kind'] == 'battle' and any(str(s[0]) == c for s in e['sides']):
                    marks['battle'].append(fr['turn'])
                elif e['kind'] == 'landing' and str(e['civ']) == c:
                    marks['landing'].append(fr['turn'])
                elif e['kind'] == 'captured' and str(e['to']) == c:
                    marks['captured'].append(fr['turn'])
        for kind, style in (('battle', dict(marker='|', color=BATTLE_COLOUR, markersize=6, mew=1.5)),
                            ('landing', dict(marker='^', color=col[c], markeredgecolor='black', markersize=5,
                                             mew=0.5)),
                            ('captured', dict(marker='D', color=col[c], markeredgecolor='black', markersize=5,
                                              mew=0.5))):
            if marks[kind]:
                sx.plot(marks[kind], [y0 + 2.65] * len(marks[kind]), linestyle='none', **style)
        ticks += [y0 + 0.6, y0 + 1.5]
        names += [f'{film["names"][c]} posture', 'line']
    sx.set_xlim(turns[0], last + 1)
    sx.set_ylim(-0.3, 3 * len(civs))
    sx.set_yticks(ticks, names, fontsize=7)
    sx.invert_yaxis()
    sx.tick_params(axis='x', labelsize=7)
    sx.set_xlabel('turn', fontsize=8)
    marks = [Line2D([], [], color=WAR_COLOUR, linewidth=3, label='at war'),
             Line2D([], [], marker='|', linestyle='none', color=BATTLE_COLOUR, markersize=8, mew=1.5,
                    label='battle'),
             Line2D([], [], marker='^', linestyle='none', color='#888888', markeredgecolor='black', label='landing'),
             Line2D([], [], marker='D', linestyle='none', color='#888888', markeredgecolor='black', markersize=5,
                    label='capture'),
             Line2D([], [], marker='X', linestyle='none', color='black', label='home lost')]
    top_y = sx.get_position().y1
    for k, (title, handles) in enumerate((
            ('Posture, upper', [Patch(color=c, label=v) for v, c in POSTURE_COLOURS.items()]),
            ('Line, lower', [Patch(color=c, label=v) for v, c in LINE_COLOURS.items()]),
            ('Marks', marks))):
        fig.legend(handles=handles, title=title, loc='upper left', bbox_to_anchor=(0.765 + 0.078 * k, top_y + 0.01),
                   fontsize=6.5, title_fontsize=7, handlelength=1.4, handletextpad=0.4, borderpad=0.4,
                   labelspacing=0.3, framealpha=1, edgecolor='#cccccc')


def render(film, path):
    """The .mp4 (or a .gif without ffmpeg) and a .png of the last frame."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=SIZE, dpi=DPI)
    top, col = tops(film), colours(film)
    count = len(film['frames'])
    ffmpeg = shutil.which('ffmpeg')
    w, h = int(SIZE[0] * DPI), int(SIZE[1] * DPI)
    if ffmpeg:
        out = path + '.mp4'
        proc = subprocess.Popen([ffmpeg, '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba',
                                 '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-', '-pix_fmt', 'yuv420p',
                                 '-movflags', 'faststart', out], stdin=subprocess.PIPE)
        for n in range(count):
            draw(fig, film, n, top, col)
            fig.canvas.draw()
            data = bytes(fig.canvas.buffer_rgba())
            for _ in range(FPS * HOLD_S if n == count - 1 else 1):
                proc.stdin.write(data)
        proc.stdin.close()
        proc.wait()
    else:
        from PIL import Image
        out = path + '.gif'
        images = []
        for n in range(count):
            draw(fig, film, n, top, col)
            fig.canvas.draw()
            images.append(Image.frombuffer('RGBA', (w, h), bytes(fig.canvas.buffer_rgba())).convert('P'))
        images[0].save(out, save_all=True, append_images=images[1:], duration=1000 // FPS,
                       loop=0)
    fig.savefig(path + '.png', dpi=DPI)
    plt.close(fig)
    return out


def write_page(film, path):
    with open(path + '.html', 'w', encoding='utf-8') as f:
        f.write(viewer.page(film))
    return path + '.html'


def main(argv=None):
    ap = argparse.ArgumentParser(description='A video of one game.')
    ap.add_argument('model', nargs='?', help='a run, a .npz, or yardstick')
    ap.add_argument('--pick', choices=('median', 'worst', 'best'), default='median')
    ap.add_argument('--suite', default='field, drawn', help='an assessment suite, as sim.assess names them')
    ap.add_argument('--galaxy', help='a draw seed, or source for the Single Player galaxy')
    ap.add_argument('--seat', type=int, default=0)
    ap.add_argument('--vs', nargs='+', default=[learn.YARDSTICK], metavar='STRATEGY')
    ap.add_argument('--name', help='the film\'s file name')
    ap.add_argument('--again', metavar='FILM.json', help='draw a saved film again')
    args = ap.parse_args(argv)
    os.makedirs(OUT, exist_ok=True)
    if args.again:
        with open(args.again) as f:
            film = json.load(f)
        print(render(film, args.again[:-len('.json')]))
        print(write_page(film, args.again[:-len('.json')]))
        return
    if not args.model:
        ap.error('a model, or --again')
    learner, label, saved_path = model_of(args.model)
    if args.galaxy is not None:
        galaxy = None if args.galaxy == 'source' else int(args.galaxy)
        job = dict(learner=learner, opponents=args.vs, galaxy=galaxy, seat=args.seat, seed=0,
                   sample=False, record=False)
        want, where = None, f'galaxy {args.galaxy}, seat {args.seat}'
    else:
        job, want, i = picked(learner, args.suite, args.pick, saved_path)
        where = f'{args.suite} game {i}, the {args.pick}'
    film, result = record(job, {'model': label, 'title': f'{label}, {where}'})
    print(f'{where}: margin {result["margin"]:+.3f}, took {result["took"]}, lost {result["lost"]}')
    if want is not None and abs(result['margin'] - want) > 1e-9:
        print(f'the assessment saved {want:+.3f} for this game: the code changed since')
    game = f'{args.suite.replace(", ", "_").replace(" ", "_")}_{args.pick}' if args.galaxy is None else 'game'
    name = args.name or f'{label.replace(" ", "_")}_{game}'
    path = os.path.join(OUT, name)
    with open(path + '.json', 'w') as f:
        json.dump(film, f)
    print(render(film, path))
    print(write_page(film, path))


if __name__ == '__main__':
    main()
