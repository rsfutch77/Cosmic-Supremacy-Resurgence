"""
Watching training: a progress bar for `sim.learn train` in a terminal, and a
chart of one or more runs' curve.jsonl that redraws as iterations land.

    py -3.14 -m sim.watch RUN [RUN ...]             live, until the window closes
    py -3.14 -m sim.watch RUN [RUN ...] --png PATH  one picture, then exit

The panels, each run a colour:
- Evaluation: the greedy games' mean margin on the evaluation galaxies, every
  EVAL_EVERY iterations, the number best.npz is picked on. Up is better.
- Training margin: the mean margin of the training games against the fixed
  strategies (league games left out), a SMOOTH-iteration mean. Up is better.
- Training wins: the share of those games won, smoothed the same way.
- Entropy: how undecided the policy is, in nats a head. It should fall
  slowly; near 0 the policy always makes the same choice and has stopped
  exploring.
- Coach error: the critic's squared error on the returns. Low and steady means
  the coach can judge the game; rising means the game changed under it.
- Policy step: the mean KL of the chosen options per update, and the share of
  choices the clip bound. Near 0 the policy has stopped learning; gsbp's runs
  learned at a KL of 0.001 to 0.002 with about 1% clipped.
"""
import argparse
import json
import os
import sys
import time

from . import learn

SMOOTH = 5
REDRAW_S = 10
COLOURS = ('#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', '#8c564b', '#e377c2', '#7f7f7f')
PANELS = (('Evaluation margin', 'judged', False), ('Training margin', 'fixed_margin', True),
          ('Training wins', 'won', True), ('Entropy', 'entropy', False),
          ('Coach error', 'coach_error', False), ('KL per update', 'kl', False),
          ('Share clipped', 'clipped', False))


class Bar:
    """One line on stderr, redrawn in place: the run, the iteration, games done
    in it, and the time left. Off when stderr is not a terminal."""

    def __init__(self, name, iterations, width=30):
        self.name, self.iterations, self.width = name, iterations, width
        self.on = sys.stderr.isatty()
        self.t0, self.iteration = time.time(), 0

    def games(self, done, total):
        frac = (self.iteration + done / total) / self.iterations
        left = (time.time() - self.t0) * (1 - frac) / max(frac, 1e-9)
        fill = int(self.width * frac)
        sys.stderr.write(f'\r{self.name} [{"#" * fill}{"." * (self.width - fill)}] '
                         f'iteration {self.iteration + 1}/{self.iterations}, game {done}/{total}, '
                         f'{left / 60:.0f} min left ')
        sys.stderr.flush()
        if done == total:
            self.iteration += 1

    def close(self):
        if self.on:
            sys.stderr.write('\n')


def curve(run):
    path = os.path.join(learn.OUT, run, 'curve.jsonl')
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def smooth(xs, ys):
    out = []
    for i in range(len(ys)):
        window = [y for y in ys[max(0, i - SMOOTH + 1):i + 1] if y is not None]
        out.append(sum(window) / len(window) if window else None)
    return xs, out


def draw(fig, runs):
    fig.clf()
    axes = fig.subplots(len(PANELS), 1, sharex=True)
    for i, run in enumerate(runs):
        rows = curve(run)
        colour = COLOURS[i % len(COLOURS)]
        for ax, (title, key, smoothed) in zip(axes, PANELS):
            pts = [(r['iteration'], r.get(key)) for r in rows if r.get(key) is not None]
            if not pts:
                continue
            xs, ys = zip(*pts)
            if smoothed:
                xs, ys = smooth(xs, ys)
            ax.plot(xs, ys, color=colour, marker='o' if key == 'judged' else None,
                    markersize=3, label=run)
    for ax, (title, key, _s) in zip(axes, PANELS):
        ax.set_title(title, fontsize=9, loc='left')
        ax.grid(alpha=0.3)
        if key in ('kl', 'coach_error') and ax.has_data():
            ax.set_yscale('log')
    axes[0].legend(fontsize=8, loc='lower right')
    axes[-1].set_xlabel('iteration')
    fig.tight_layout()


def main(argv=None):
    ap = argparse.ArgumentParser(description='Chart training runs.')
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--png', help='write one picture here and exit')
    args = ap.parse_args(argv)
    import matplotlib
    if args.png:
        matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(8, 2 * len(PANELS)))
    draw(fig, args.runs)
    if args.png:
        fig.savefig(args.png, dpi=100)
        return
    plt.ion()
    plt.show()
    while plt.fignum_exists(fig.number):
        draw(fig, args.runs)
        fig.canvas.draw_idle()
        plt.pause(REDRAW_S)


if __name__ == '__main__':
    main()
