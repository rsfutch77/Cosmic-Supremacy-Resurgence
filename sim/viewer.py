"""
A page for checking a game by eye, from a film of it (sim/film.py): the map
each turn with a slider, each civ's growth, science and strength as bars, its
posture and research line over the game, and the game's events.

    py -3.14 -m sim.viewer FILM.json [-o PAGE.html]

sim.film writes this page beside every film. The page is one self-contained
file; `PAGE.html?turn=N` opens it at turn N, `?video` in a 1280 by 720 layout
without controls for sim.film, and `?theme=dark` or `?theme=light` sets the
theme.

- The map: planets in their owner's colour, sized by citizens, unowned ones
  hollow, homeworlds ringed; ships as small triangles. An event's mark stays
  on its planet for MARK_TURNS turns: an orange ring for a battle, a triangle
  for a landing, a thick ring in the new owner's colour for a capture.
- Bars: citizens, completed techs and fleet strength, each on an axis fixed
  for the whole game.
- The strip: each civ's posture (upper row) and research line (lower row), a
  dark band while it is at war, and marks for its battles, landings,
  captures and a lost homeworld. Click it to go to a turn.
- Events: every event up to the turn, newest first. Click one to go there.
"""
import argparse
import json

PALETTE = ('#2f7fd8', '#d8462f', '#2fa85a', '#c48a12', '#8a4fd0', '#c43f8f',
           '#3fa6b0', '#7a7a2a')
POSTURE_COLOURS = {'expand': '#4caf50', 'grow': '#26a69a', 'arm': '#e53935', 'defend': '#1e88e5',
                   'balanced': '#9e9e9e'}
LINE_COLOURS = {'economy': '#f9a825', 'weapons': '#ad1457', 'hulls': '#6a1b9a', 'defence': '#283593',
                'intel': '#00acc1'}
WAR_COLOUR = '#424242'
BATTLE_COLOUR = '#ff8f00'
MARK_TURNS = 5


def describe(e, names):
    """One line for an event."""
    def n(c):
        return names.get(str(c), f'civ {c}')

    def where(p):
        return f'planet {p}' if p is not None else 'in space'

    if e['kind'] == 'war':
        a, b = e['civs']
        by = e.get('by', a)
        return f'{n(by)} declares war on {n(b if by == a else a)}'
    if e['kind'] == 'peace':
        return f'{n(e["civs"][0])} and {n(e["civs"][1])} make peace'
    if e['kind'] == 'battle':
        sides = '; '.join(f'{n(c)} {s} ship{"s" * (s != 1)}, {d} lost' for c, s, d in e['sides'])
        at = f'at {where(e["planet"])}' if e['planet'] is not None else 'in space'
        return f'Battle {at}: {sides}'
    if e['kind'] == 'landing':
        return (f'{n(e["civ"])} lands {e["landed"]} troops on {where(e["planet"])}: '
                + ('taken' if e['taken'] else 'beaten off'))
    if e['kind'] == 'captured':
        what = 'homeworld' if e['home'] else 'planet'
        return f'{n(e["to"])} takes {n(e["from"])}\'s {what} ({where(e["planet"])})'
    return e['kind']


def page(film):
    names = film['names']
    for f in film['frames']:
        for e in f['events']:
            e['text'] = describe(e, names)
    data = json.dumps({'film': film, 'palette': PALETTE, 'postures': POSTURE_COLOURS,
                       'lines': LINE_COLOURS, 'war': WAR_COLOUR, 'battle': BATTLE_COLOUR,
                       'mark': MARK_TURNS})
    title = film['title'].replace('&', '&amp;').replace('<', '&lt;')
    return PAGE.replace('__TITLE__', title).replace('__DATA__', data)


PAGE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Game Viewer</title>
<style>
:root { --bg:#fbfbf9; --panel:#ffffff; --fg:#1d1d1b; --muted:#6b6b66; --line:#d9d9d2; --unowned:#a9a9a0; --sun:#e0b21b; --ring:#333; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#151514; --panel:#1c1c1a; --fg:#ececea; --muted:#9a9a94; --line:#33332f; --unowned:#66665f; --sun:#c99a12; --ring:#ddd; } }
:root[data-theme="dark"] { --bg:#151514; --panel:#1c1c1a; --fg:#ececea; --muted:#9a9a94; --line:#33332f; --unowned:#66665f; --sun:#c99a12; --ring:#ddd; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:13px/1.4 system-ui, sans-serif; }
#app { display:grid; grid-template-columns:minmax(0,1.25fr) minmax(280px,1fr); align-items:start; gap:12px; padding:12px 16px 16px;
       grid-template-areas:"head head" "map bars" "map events" "strip strip"; }
@media (max-width:820px) { #app { grid-template-columns:minmax(0,1fr); grid-template-areas:"head" "map" "bars" "events" "strip"; } }
#head { grid-area:head; } #mapcard { grid-area:map; } #barscard { grid-area:bars; } #eventscard { grid-area:events; } #stripcard { grid-area:strip; }
h1 { font-size:16px; margin:0 0 8px; font-weight:600; }
#vturn { display:none; }
.controls { display:flex; gap:8px; align-items:center; }
.controls input[type=range] { flex:1; min-width:120px; }
button, select { font:inherit; padding:3px 10px; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:8px; }
svg { display:block; width:100%; height:auto; }
.muted { color:var(--muted); }
h2 { font-size:13px; margin:2px 0 4px; font-weight:600; }
#legend { display:flex; flex-wrap:wrap; gap:4px 12px; margin-top:6px; }
#legend span i { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:4px; vertical-align:-1px; }
#events { max-height:260px; overflow:auto; margin:0; padding:0; list-style:none; font-variant-numeric:tabular-nums; }
#events li { padding:3px 4px; border-bottom:1px solid var(--line); cursor:pointer; }
#events li:hover { background:var(--line); }
#events li.now { font-weight:600; }
#events b { display:inline-block; width:3.2em; color:var(--muted); font-weight:400; }
#strip { cursor:pointer; }
#keys { display:flex; flex-wrap:wrap; gap:8px; margin-top:6px; }
#keys fieldset { display:flex; flex-wrap:wrap; gap:4px 12px; margin:0; padding:4px 10px 6px; border:1px solid var(--line); border-radius:6px; }
#keys legend { padding:0 4px; color:var(--muted); font-size:12px; }
#keys span i { display:inline-block; width:12px; height:10px; margin-right:4px; vertical-align:-1px; }
#keys svg.glyph { display:inline-block; width:16px; height:12px; margin-right:4px; vertical-align:-2px; }
/* ?video: one 1280 by 720 frame for sim.film, no controls */
body.video { width:1280px; height:720px; overflow:hidden; }
body.video #app { width:1280px; height:720px; padding:10px 14px; gap:10px; align-items:stretch;
                  grid-template-columns:470px 400px minmax(0,1fr); grid-template-rows:auto 420px minmax(0,1fr);
                  grid-template-areas:"head head head" "map bars events" "strip strip strip"; }
body.video h1 { margin:0; font-size:17px; }
body.video #vturn { display:inline; margin-left:12px; color:var(--muted); font-weight:400; }
body.video .controls { display:none; }
body.video #map { height:368px; }
body.video #eventscard, body.video #stripcard { overflow:hidden; }
body.video #events { max-height:none; }
body.video #events li { cursor:default; }
body.video .stripbody { display:flex; gap:10px; align-items:flex-start; }
body.video #strip { flex:1; min-width:0; }
body.video #keys { flex-direction:column; width:270px; margin-top:0; gap:4px; }
body.video #keys fieldset { padding:1px 8px 3px; gap:1px 10px; font-size:12px; }
body.video #keys legend { font-size:11px; }
#veil { display:none; } body.video #veil { display:inline; }
</style></head><body>
<div id="app">
<header id="head"><h1>__TITLE__<span id="vturn"></span></h1>
<div class="controls"><button id="play">Play</button>
<select id="speed" aria-label="speed"><option value="300">slow</option><option value="120" selected>normal</option><option value="40">fast</option></select>
<input id="turn" type="range" min="0" value="0" aria-label="turn"><span id="label" class="muted"></span></div></header>
<section id="mapcard" class="card"><svg id="map"></svg><div id="legend"></div></section>
<section id="barscard" class="card"><h2>Growth: citizens</h2><svg id="bar-citizens"></svg>
<h2>Science: techs completed</h2><svg id="bar-techs"></svg>
<h2>Strength: fleet</h2><svg id="bar-strength"></svg></section>
<section id="eventscard" class="card"><h2>Events</h2><ul id="events"></ul></section>
<section id="stripcard" class="card"><h2>Choices</h2><div class="stripbody"><svg id="strip"></svg><div id="keys"></div></div></section>
</div>
<script>
const q = new URLSearchParams(location.search);
if (q.has('video')) document.body.classList.add('video');
if (q.get('theme')) document.documentElement.dataset.theme = q.get('theme');
const D = __DATA__, F = D.film, frames = F.frames;
const civs = Object.keys(F.names).sort((a, b) => a - b);
const colour = c => civs.includes(String(c)) ? D.palette[civs.indexOf(String(c)) % D.palette.length] : 'var(--unowned)';
const name = c => F.names[String(c)] || ('civ ' + c);
const Y = y => -y;                           // the map's y runs up, as in the video
const pos = {}; F.planets.forEach(p => pos[p[0]] = [p[1], Y(p[2])]);
const homes = new Set(Object.values(F.homes));
const slider = document.getElementById('turn');
slider.max = frames.length - 1;
const esc = s => String(s).replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));

// map
const xs = F.planets.map(p => p[1]), ys = F.planets.map(p => Y(p[2]));
const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
const span = Math.max(maxX - minX, maxY - minY, 1), pad = span * 0.05, r = span / 260;
const map = document.getElementById('map');
map.setAttribute('viewBox', `${minX - pad} ${minY - pad} ${maxX - minX + 2 * pad} ${maxY - minY + 2 * pad}`);
document.getElementById('legend').innerHTML = civs.map(c =>
  `<span><i style="background:${colour(c)}"></i>${esc(name(c))}: ${esc(F.players[c])}</span>`).join('');

function drawMap(i) {
  const f = frames[i];
  let s = F.suns.map(p => `<circle cx="${p[0]}" cy="${Y(p[1])}" r="${r * 0.9}" fill="var(--sun)" opacity="0.35"/>`).join('');
  F.planets.forEach((p, k) => {
    const owner = f.owners[k], pop = f.citizens[k], x = p[1], y = Y(p[2]);
    const rad = r * (1 + Math.sqrt(pop) * 0.45);
    s += owner ? `<circle cx="${x}" cy="${y}" r="${rad}" fill="${colour(owner)}"/>`
               : `<circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="var(--unowned)" stroke-width="${r * 0.3}"/>`;
    if (homes.has(p[0])) s += `<circle cx="${x}" cy="${y}" r="${rad + r * 1.6}" fill="none" stroke="var(--ring)" stroke-width="${r * 0.35}"/>`;
  });
  s += f.ships.map(p => `<path d="M${p[0]} ${Y(p[1]) - r * 1.2} l${r * 0.8} ${r * 1.8} h${-1.6 * r} z" fill="${colour(p[2])}" opacity="0.85"/>`).join('');
  for (let j = Math.max(0, i - D.mark + 1); j <= i; j++) {
    const fade = 1 - (i - j) / D.mark;
    frames[j].events.forEach(e => {
      const at = pos[e.planet];
      if (!at) return;
      if (e.kind === 'battle') s += `<circle cx="${at[0]}" cy="${at[1]}" r="${r * 4.5}" fill="none" stroke="${D.battle}" stroke-width="${r * 0.9}" opacity="${fade}"/>`;
      if (e.kind === 'landing') s += `<path d="M${at[0]} ${at[1] - r * 3} l${r * 2.2} ${r * 3.6} h${-4.4 * r} z" fill="none" stroke="${colour(e.civ)}" stroke-width="${r * 0.7}" opacity="${fade}"/>`;
      if (e.kind === 'captured') s += `<circle cx="${at[0]}" cy="${at[1]}" r="${r * 6.5}" fill="none" stroke="${colour(e.to)}" stroke-width="${r * 1.6}" opacity="${fade}"/>`;
    });
  }
  map.innerHTML = s;
}

// bars
const KEYS = ['citizens', 'techs', 'strength'];
const axisEnd = {}; KEYS.forEach(k => axisEnd[k] = Math.max(1, ...frames.flatMap(f => civs.map(c => f.civs[c][k]))) * 1.15);
const compact = v => v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : v >= 1e3 ? (v / 1e3).toFixed(1) + 'k' : String(Math.round(v));
function drawBars(i) {
  const f = frames[i], W = 400, row = 18, left = 70;
  KEYS.forEach(k => {
    const svg = document.getElementById('bar-' + k), H = civs.length * row + 4;
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.innerHTML = civs.map((c, n) => {
      const v = f.civs[c][k], w = (W - left - 50) * v / axisEnd[k], y = 2 + n * row;
      return `<text x="${left - 6}" y="${y + 12}" text-anchor="end" font-size="11" fill="currentColor">${esc(name(c))}</text>` +
        `<rect x="${left}" y="${y + 2}" width="${w}" height="${row - 5}" rx="2" fill="${colour(c)}"/>` +
        `<text x="${left + w + 4}" y="${y + 12}" font-size="11" fill="currentColor">${compact(v)}</text>`;
    }).join('');
  });
}

// strip
const strip = document.getElementById('strip');
const SW = 1000, SL = 80, ROW = 34, last = frames[frames.length - 1].turn, first = frames[0].turn;
const unit = (SW - SL - 10) / Math.max(1, last - first + 1);
const tx = t => SL + unit * (t - first);
function runs(vals) { const out = []; let s = 0; for (let k = 1; k <= vals.length; k++) if (k === vals.length || vals[k] !== vals[s]) { out.push([s, k - s, vals[s]]); s = k; } return out; }
function stripBase() {
  strip.setAttribute('viewBox', `0 0 ${SW} ${civs.length * ROW + 22}`);
  let s = '';
  civs.forEach((c, n) => {
    const y = n * ROW;
    s += `<text x="${SL - 6}" y="${y + 15}" text-anchor="end" font-size="11" fill="currentColor">${esc(name(c))}</text>`;
    [['posture', D.postures, 2], ['line', D.lines, 12]].forEach(([key, pal, dy]) => {
      runs(frames.map(f => f.civs[c][key])).forEach(([s0, len, v]) =>
        s += `<rect x="${tx(frames[s0].turn)}" y="${y + dy}" width="${len * unit + 0.3}" height="9" fill="${pal[v] || '#ccc'}"><title>${esc(key)}: ${esc(v)}</title></rect>`);
    });
    runs(frames.map(f => f.civs[c].war.length > 0)).forEach(([s0, len, v]) => {
      if (v) s += `<rect x="${tx(frames[s0].turn)}" y="${y + 22}" width="${len * unit}" height="4" fill="${D.war}"/>`;
    });
    const lost = frames.find(f => !f.civs[c].home);
    if (lost) s += `<text x="${tx(lost.turn)}" y="${y + 15}" text-anchor="middle" font-size="15" font-weight="700" fill="currentColor">&#10005;</text>`;
  });
  frames.forEach(f => f.events.forEach(e => {
    const x = tx(f.turn);
    const mark = (c, shape) => {
      const n = civs.indexOf(String(c)); if (n < 0) return;
      const y = n * ROW + 30;
      if (shape === 'battle') s += `<line x1="${x}" x2="${x}" y1="${y - 3}" y2="${y + 3}" stroke="${D.battle}" stroke-width="2"/>`;
      if (shape === 'landing') s += `<path d="M${x} ${y - 4} l4 7 h-8 z" fill="${colour(c)}" stroke="currentColor" stroke-width="0.6"/>`;
      if (shape === 'captured') s += `<path d="M${x} ${y - 5} l5 5 l-5 5 l-5 -5 z" fill="${colour(c)}" stroke="currentColor" stroke-width="0.6"/>`;
    };
    if (e.kind === 'battle') e.sides.forEach(sd => mark(sd[0], 'battle'));
    if (e.kind === 'landing') mark(e.civ, 'landing');
    if (e.kind === 'captured') mark(e.to, 'captured');
  }));
  for (let t = Math.ceil(first / 50) * 50; t <= last; t += 50)
    s += `<text x="${tx(t)}" y="${civs.length * ROW + 16}" text-anchor="middle" font-size="10" fill="currentColor" opacity="0.7">${t}</text>`;
  return s + `<rect id="veil" y="0" height="${civs.length * ROW}" fill="var(--panel)"/>` + '<line id="cursor" y1="0" stroke="currentColor" stroke-width="1.5"/>';
}
strip.innerHTML = stripBase();
const cursor = document.getElementById('cursor'), veil = document.getElementById('veil');
cursor.setAttribute('y2', civs.length * ROW);
strip.onclick = ev => {
  const b = strip.getBoundingClientRect(), x = (ev.clientX - b.left) * SW / b.width;
  const t = first + (x - SL) / unit, k = frames.findIndex(f => f.turn >= t);
  go(k >= 0 ? k : frames.length - 1);
};
const swatches = pal => Object.entries(pal).map(([v, c]) => `<span><i style="background:${c}"></i>${v}</span>`).join('');
const glyph = body => `<svg class="glyph" viewBox="0 0 16 12" width="16" height="12" aria-hidden="true">${body}</svg>`;
const marks = [
  [glyph(`<rect x="0" y="4" width="16" height="4" fill="${D.war}"/>`), 'at war'],
  [glyph(`<line x1="8" x2="8" y1="2" y2="10" stroke="${D.battle}" stroke-width="2"/>`), 'battle'],
  [glyph('<path d="M8 2 l4 8 h-8 z" fill="#888" stroke="currentColor" stroke-width="0.6"/>'), 'landing'],
  [glyph('<path d="M8 1 l5 5 l-5 5 l-5 -5 z" fill="#888" stroke="currentColor" stroke-width="0.6"/>'), 'capture'],
  [glyph('<text x="8" y="11" text-anchor="middle" font-size="12" font-weight="700" fill="currentColor">&#10005;</text>'), 'homeworld lost']];
document.getElementById('keys').innerHTML =
  `<fieldset><legend>Posture, upper row</legend>${swatches(D.postures)}</fieldset>` +
  `<fieldset><legend>Research line, lower row</legend>${swatches(D.lines)}</fieldset>` +
  `<fieldset><legend>Marks</legend>${marks.map(([g, t]) => `<span>${g}${t}</span>`).join('')}</fieldset>`;

// events
const all = frames.flatMap((f, k) => f.events.map(e => [k, f.turn, e]));
const list = document.getElementById('events');
function drawEvents(i) {
  const shown = all.filter(([k]) => k <= i).reverse();
  list.innerHTML = shown.length ? shown.map(([k, t, e]) =>
    `<li data-k="${k}" class="${k === i ? 'now' : ''}"><b>${t}</b>${esc(e.text)}</li>`).join('') : '<li class="muted">No events yet</li>';
}
list.onclick = ev => { const li = ev.target.closest('li[data-k]'); if (li) go(+li.dataset.k); };

function go(i) {
  slider.value = i;
  const f = frames[i];
  drawMap(i); drawBars(i); drawEvents(i);
  cursor.setAttribute('x1', tx(f.turn) + unit / 2); cursor.setAttribute('x2', tx(f.turn) + unit / 2);
  veil.setAttribute('x', tx(f.turn) + unit); veil.setAttribute('width', Math.max(0, SW - tx(f.turn) - unit));
  document.getElementById('label').textContent = document.getElementById('vturn').textContent = `turn ${f.turn} of ${last}`;
}
slider.oninput = () => go(+slider.value);
let timer = null;
const playBtn = document.getElementById('play');
function stop() { clearInterval(timer); timer = null; playBtn.textContent = 'Play'; }
function start() {
  if (+slider.value >= frames.length - 1) go(0);
  playBtn.textContent = 'Pause';
  timer = setInterval(() => { const k = +slider.value + 1; if (k >= frames.length) return stop(); go(k); }, +document.getElementById('speed').value);
}
playBtn.onclick = () => timer ? stop() : start();
document.getElementById('speed').onchange = () => { if (timer) { stop(); start(); } };
const want = q.has('frame') ? Math.min(+q.get('frame'), frames.length - 1) : frames.findIndex(f => f.turn >= +(q.get('turn') || 0));
go(want >= 0 ? want : frames.length - 1);
</script></body></html>
'''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('film', help='a film .json from sim.film')
    ap.add_argument('-o', '--out', help='the page; beside the film by default')
    args = ap.parse_args(argv)
    with open(args.film) as f:
        film = json.load(f)
    out = args.out or args.film[:-len('.json')] + '.html'
    with open(out, 'w', encoding='utf-8') as f:
        f.write(page(film))
    print(out)


if __name__ == '__main__':
    main()
