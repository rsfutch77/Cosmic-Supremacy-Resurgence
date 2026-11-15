"""
A video of one game, for seeing by eye how a trained strategist plays.

    py -3.14 -m sim.film MODEL [--pick median|worst|best] [--suite SUITE]
    py -3.14 -m sim.film MODEL --galaxy SEED|source --seat N --vs STRATEGY [...]
    py -3.14 -m sim.film --again FILM.json

MODEL is a run (its best.npz), a .npz path, or `yardstick`. With --pick, the
game is one of the model's assessment games (sim/assess.py), the one at the
median, lowest or highest margin of the suite; it replays the same game, so
its margin must match the saved one. Every film is a .json of the game's
frames, the page that steps through it (sim/viewer.py), an .mp4 and a PNG of
the last frame, in sim/corpus/films/. --again draws a saved .json again
without replaying it.

The video is the page itself: one headless Edge or Chrome opens it in its dark
1280 by 720 video layout, steps it a turn at a time over the DevTools protocol
and screenshots each turn, and ffmpeg joins the frames. The page's own text says what each part shows.
"""
import argparse
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

from . import pool  # noqa: F401  (before numpy: it limits numpy's threads)
from . import assess
from . import learn
from . import reward as rw
from . import orders as od
from . import strategy as sg
from . import viewer

OUT = os.path.join(os.path.dirname(learn.OUT), 'films')
FPS = 12
HOLD_S = 3                          # the last frame stays this long
WIDTH, HEIGHT = 1280, 720
START_S = 30                        # the most a browser may take to open the page
CALL_S = 60                         # the most one DevTools call may take
AWAKE = ('--disable-background-timer-throttling', '--disable-renderer-backgrounding',
         '--disable-backgrounding-occluded-windows',
         '--disable-features=CalculateNativeWinOcclusion')    # a hidden page stops drawing otherwise
BROWSERS = (r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
            r'C:\Program Files\Google\Chrome\Application\chrome.exe')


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


# -- the video -------------------------------------------------------------------

def browser():
    """Edge or Chrome, for screenshots of the page: an installed copy first,
    since a command on the path may be a launcher that exits at once."""
    for path in BROWSERS:
        if os.path.exists(path):
            return path
    return shutil.which('msedge') or shutil.which('chrome')


class Tab:
    """One headless browser tab, driven over the DevTools protocol through a
    plain WebSocket (the standard library has no client)."""

    def __init__(self, exe, url, folder):
        self.proc = subprocess.Popen([exe, '--headless=new', '--disable-gpu', '--hide-scrollbars', *AWAKE,
                                      '--remote-debugging-port=0', f'--user-data-dir={folder}',
                                      f'--window-size={WIDTH},{HEIGHT}', url],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.next_id, self.folder = 0, folder
        port_file = os.path.join(folder, 'DevToolsActivePort')
        deadline = time.time() + START_S
        while not os.path.exists(port_file) or not open(port_file).read().strip():
            if time.time() > deadline:
                self.close()
                raise SystemExit('the browser did not open its debugging port')
            time.sleep(0.1)
        port = int(open(port_file).read().split()[0])
        while True:
            tabs = json.loads(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list').read())
            pages = [t for t in tabs if t.get('type') == 'page' and t.get('url', '').startswith('file:')]
            if pages:
                break
            if time.time() > deadline:
                self.close()
                raise SystemExit('the browser did not open the page')
            time.sleep(0.1)
        ws = urllib.parse.urlparse(pages[0]['webSocketDebuggerUrl'])
        self.sock = socket.create_connection((ws.hostname, ws.port), timeout=CALL_S)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f'GET {ws.path} HTTP/1.1\r\nHost: {ws.hostname}:{ws.port}\r\nUpgrade: websocket\r\n'
                           f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n')
                          .encode())
        head = b''
        while b'\r\n\r\n' not in head:
            head += self.sock.recv(1)
        if b' 101 ' not in head.split(b'\r\n')[0]:
            self.close()
            raise SystemExit('the browser refused the DevTools connection')

    def _read(self, n):
        out = b''
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError('the browser closed the connection')
            out += chunk
        return out

    def _message(self):
        data = b''
        while True:
            b0, b1 = self._read(2)
            size = b1 & 0x7F
            if size == 126:
                size = struct.unpack('>H', self._read(2))[0]
            elif size == 127:
                size = struct.unpack('>Q', self._read(8))[0]
            data += self._read(size)
            if b0 & 0x80:
                return json.loads(data)

    def call(self, method, **params):
        self.next_id += 1
        body = json.dumps({'id': self.next_id, 'method': method, 'params': params}).encode()
        mask = os.urandom(4)
        n = len(body)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else
                                bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536 else
                                bytes([0x80 | 127]) + struct.pack('>Q', n))
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
        while True:
            msg = self._message()
            if msg.get('id') == self.next_id:
                if 'error' in msg:
                    raise RuntimeError(f'{method}: {msg["error"]}')
                return msg.get('result', {})

    def close(self):
        """Close the browser over the protocol. Edge's launcher exits once the
        browser is up, so the browser is found again by its profile folder,
        which is this film's own, to end it if it stays."""
        try:
            if hasattr(self, 'sock'):
                self.call('Browser.close')
                self.sock.close()
        except (OSError, RuntimeError):
            pass
        deadline = time.time() + 10
        while time.time() < deadline and self.running():
            time.sleep(0.2)
        if os.name == 'nt' and self.running():
            subprocess.run(['powershell', '-NoProfile', '-Command',
                            'Get-CimInstance Win32_Process | Where-Object { /c/Users/tmog7/Desktop/Working/resurgence_workspace/resurgence-fast-sim.CommandLine -like '
                            f"'*{self.folder}*' }} | ForEach-Object {{ Stop-Process -Id /c/Users/tmog7/Desktop/Working/resurgence_workspace/resurgence-fast-sim.ProcessId -Force }}"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    def running(self):
        """Whether a browser still holds the profile: its lock file stays
        until it exits."""
        return os.path.exists(os.path.join(self.folder, 'lockfile'))


def render(film, path):
    """The page (sim/viewer.py), an .mp4 of it in its video layout, one frame a
    turn, and a .png of the last frame."""
    page = write_page(film, path)
    exe, ffmpeg = browser(), shutil.which('ffmpeg')
    if exe is None or ffmpeg is None:
        raise SystemExit('a film needs Edge or Chrome and ffmpeg; the page is at ' + page)
    url = 'file:///' + os.path.abspath(page).replace('\\', '/') + '?video&theme=dark&frame=0'
    count = len(film['frames'])
    work = tempfile.mkdtemp(prefix='film_')
    tab = None
    try:
        tab = Tab(exe, url, os.path.join(work, 'profile'))
        tab.call('Emulation.setDeviceMetricsOverride', width=WIDTH, height=HEIGHT, deviceScaleFactor=1,
                 mobile=False)
        deadline = time.time() + START_S
        while tab.call('Runtime.evaluate', expression="typeof go === 'function'")['result'].get('value') is not True:
            if time.time() > deadline:
                raise SystemExit('the page did not load')
            time.sleep(0.1)
        ffm = subprocess.Popen([ffmpeg, '-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', str(FPS),
                                '-i', '-', '-vf', f'tpad=stop_mode=clone:stop_duration={HOLD_S}',
                                '-pix_fmt', 'yuv420p', '-movflags', 'faststart', path + '.mp4'],
                               stdin=subprocess.PIPE)
        png = b''
        for n in range(count):
            tab.call('Runtime.evaluate', expression=f'go({n})')
            png = base64.b64decode(tab.call('Page.captureScreenshot', format='png')['data'])
            ffm.stdin.write(png)
        ffm.stdin.close()
        if ffm.wait() != 0:
            raise SystemExit('ffmpeg failed')
        with open(path + '.png', 'wb') as f:
            f.write(png)
    finally:
        if tab is not None:
            tab.close()
        shutil.rmtree(work, ignore_errors=True)
    return path + '.mp4'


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


if __name__ == '__main__':
    main()
