// The companion's screens: sign in, the account's galaxies, and a galaxy's
// pages. Routes live in the URL's hash, so Android's back button walks them.
import * as auth from './auth.js';
import * as relay from './relay.js';
import * as reader from './reader.js';

const app = document.getElementById('app');
let cfg;
let first = true;                 // the route the app opened on
const checked = new Map();        // galaxy -> when /_me was last asked about it
const RECHECK_MS = 60_000;        // the relay may serve a copy this old anyway
let ticking = null;

// ----- building the page ---------------------------------------------------

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : String(kid));
  }
  return el;
}

const show = (...els) => app.replaceChildren(...els);
const icon = (name) => h('img', { src: `art/${name}.png`, alt: '' });

// Pulling a list down from its top runs `run`, as the Refresh button does.
const PULL_PX = 56;               // the drag that counts as a pull, after halving
function pullable(scroller, run) {
  const mark = h('div', { class: 'pull', 'aria-hidden': 'true' });
  let from = null;
  let pulled = 0;
  let busy = false;
  const set = (px, text) => { mark.style.height = `${px}px`; mark.textContent = text; };
  scroller.addEventListener('touchstart', (e) => {
    from = !busy && scroller.scrollTop <= 0 ? e.touches[0].clientY : null;
    pulled = 0;
  }, { passive: true });
  scroller.addEventListener('touchmove', (e) => {
    if (from === null) return;
    pulled = scroller.scrollTop > 0 ? 0 : Math.max(0, e.touches[0].clientY - from) / 2;
    if (!pulled) return set(0, '');
    set(Math.min(pulled, PULL_PX), pulled >= PULL_PX ? 'Release to refresh' : 'Pull to refresh');
  }, { passive: true });
  const end = async () => {
    if (from === null) return;
    from = null;
    if (pulled < PULL_PX) return set(0, '');
    busy = true;
    set(PULL_PX / 2, 'Refreshing…');
    try { await run(); } finally { busy = false; set(0, ''); }
  };
  scroller.addEventListener('touchend', end);
  scroller.addEventListener('touchcancel', () => { from = null; set(0, ''); });
  return mark;
}

// ----- what the phone keeps -------------------------------------------------

const PREFIX = 'cs.';
function load(key) {
  try { return JSON.parse(localStorage.getItem(PREFIX + key)); } catch { return null; }
}
function save(key, value) {
  try { localStorage.setItem(PREFIX + key, JSON.stringify(value)); } catch { /* full or off */ }
}
function forgetAll() {
  try {
    for (const k of Object.keys(localStorage)) if (k.startsWith(PREFIX)) localStorage.removeItem(k);
  } catch { /* nothing kept */ }
}

// ----- routes ---------------------------------------------------------------

function go(hash, replace = false) {
  if (replace) {
    history.replaceState(null, '', `#${hash}`);
    route();
  } else {
    location.hash = hash;
  }
}

function route() {
  clearInterval(ticking);
  ticking = null;
  const [screen, id, page] = location.hash.slice(1).split('/').map(decodeURIComponent);
  const opened = first;
  first = false;
  if (!auth.email()) return loginScreen();
  if (screen === 'g' && id) return galaxyScreen(id, page || 'news');
  return galaxiesScreen(opened);
}

// A refusal that means the player must log in again goes to the login screen;
// anything else is said where it happened.
function failed(e, where) {
  if (e?.code === 'SIGNED_OUT') {
    clearInterval(ticking);
    ticking = null;
    forgetAll();
    loginScreen(e.message);
    return;
  }
  where.replaceChildren(h('p', { class: 'error', role: 'alert' }, e?.message || String(e)));
}

// ----- sign in --------------------------------------------------------------

function loginScreen(message = '') {
  const email = h('input', {
    id: 'email', type: 'email', autocomplete: 'username', inputmode: 'email',
    autocapitalize: 'off', spellcheck: 'false',
  });
  const password = h('input', { id: 'password', type: 'password', autocomplete: 'current-password' });
  const said = h('div', { class: 'error', role: 'alert' }, message);
  const submit = h('button', { type: 'submit', class: 'btn' }, 'Log in');
  const google = h('button', { type: 'button', class: 'btn', onclick: () => enter(auth.logInGoogle) },
    'Log in with Google');

  async function enter(how) {
    submit.disabled = google.disabled = true;
    said.className = 'error';
    said.textContent = '';
    try {
      await how();
      forgetAll();      // nothing read for an earlier account shows for this one
      first = true;    // one galaxy opens straight to its pages
      go('galaxies', true);
    } catch (x) {
      said.textContent = x.message;
    } finally {
      submit.disabled = google.disabled = false;
    }
  }

  function logIn(e) {
    e.preventDefault();
    enter(() => auth.logIn(email.value, password.value));
  }

  async function reset() {
    said.className = 'error';
    try {
      await auth.sendReset(email.value);
      said.className = 'status';
      said.textContent = `If an account uses ${email.value.trim()}, a link to set a new password is on its way.`;
    } catch (x) {
      said.textContent = x.message;
    }
  }

  show(h('div', { class: 'center' },
    h('div', { class: 'panel login' },
      h('div', { class: 'hdr' }, 'Cosmic Supremacy'),
      h('form', { class: 'body', onsubmit: logIn },
        h('label', { for: 'email' }, 'Email'), email,
        h('label', { for: 'password' }, 'Password'), password,
        h('div', { class: 'row' }, submit,
          h('button', { type: 'button', class: 'link', onclick: reset }, 'Forgot password?')),
        h('div', { class: 'row' }, google),
        said,
        h('p', { class: 'note' },
          'Log in with the account you use in the desktop launcher.'),
        h('p', { class: 'note' }, `Companion ${cfg.version}${cfg.dev ? ', test server' : ''}`)))));
}

// ----- the account's galaxies ----------------------------------------------

function due(row) {
  if (row.status === 'closed') return 'Galaxy ended';
  if (!row.deadline) return '';
  const left = row.deadline - Date.now() / 1000;
  if (left <= 0) return 'Next turn any moment';
  const m = Math.floor(left / 60);
  const d = Math.floor(m / 1440);
  const hrs = Math.floor((m % 1440) / 60);
  if (d > 0) return `Next turn in ${d}d ${hrs}h`;
  return `Next turn in ${hrs}h ${m % 60}m`;
}

function orders(row) {
  if (row.reclaimed) return h('span', { class: 'out' }, 'Seat reclaimed');
  if (row.status === 'closed') return '';
  return row.submitted
    ? h('span', { class: 'in' }, 'Orders in')
    : h('span', { class: 'out' }, 'No orders yet');
}

async function galaxiesScreen(opened) {
  const list = h('div', { class: 'body' });
  const logOut = h('button', {
    type: 'button', class: 'btn small',
    onclick: async () => { await auth.logOut(); forgetAll(); go('login', true); },
  }, 'Log out');
  show(h('div', { class: 'center' },
    h('div', { class: 'panel list' },
      h('div', { class: 'hdr' }, 'Your galaxies'),
      pullable(list, () => reload(false)),
      list,
      h('div', { class: 'foot' },
        h('span', { class: 'who' }, auth.email()), logOut))));

  function fill(rows) {
    if (!rows.length) {
      list.replaceChildren(h('p', { class: 'status' },
        'This account holds no seat in any galaxy. Join one from the launcher.'));
      return;
    }
    list.replaceChildren(...rows.map((r) => h('button', {
      type: 'button', class: 'galaxy', onclick: () => go(`g/${encodeURIComponent(r.id)}/news`),
    },
    h('span', { class: 'name' }, r.name), h('span', { class: 'n' }, orders(r)),
    h('span', { class: 'sub' }, `${r.civ} · Turn ${r.turn ?? '?'}`), h('span', { class: 'sub n' }, due(r)))));
  }

  // True while the list is still the screen.
  async function reload(opening) {
    try {
      const rows = await relay.seats();
      save('seats', rows);
      for (const r of rows) checked.set(r.id, Date.now());
      if (opening && rows.length === 1) {
        go(`g/${encodeURIComponent(rows[0].id)}/news`, true);
        return false;
      }
      fill(rows);
    } catch (e) {
      // Kept rows stay up through a network fault, but not past an ended login.
      const rows = load('seats');
      if (!rows || e?.code === 'SIGNED_OUT') {
        failed(e, list);
        return false;
      }
      fill(rows);
      list.prepend(h('p', { class: 'error' }, e.message));
    }
    return true;
  }

  const kept = load('seats');
  if (kept) fill(kept);
  else list.replaceChildren(h('p', { class: 'status' }, 'Loading your galaxies…'));
  if (await reload(opened)) ticking = setInterval(() => fill(load('seats') || []), 30_000);
}

// ----- one galaxy -----------------------------------------------------------

const PAGES = [
  { key: 'news', name: 'News', art: 'app_news' },
  { key: 'overview', name: 'Overview' },
  { key: 'planets', name: 'Planets', art: 'app_planets' },
  { key: 'ships', name: 'Ships', art: 'app_ships' },
  { key: 'recon', name: 'Recon', art: 'app_recon' },
];

function galaxyScreen(id, page) {
  const row = () => (load('seats') || []).find((r) => r.id === id);
  const kept = () => load(`sum.${id}`);
  const pill = h('div', { class: 'pill' });
  const status = h('div', { class: 'status', role: 'status' });
  const content = h('div', { class: 'body' });
  const title = h('div', { class: 'hdr' });
  const again = h('button', { type: 'button', class: 'btn small', onclick: () => refresh(true) }, 'Refresh');

  const nav = h('nav', { class: 'panel nav', 'aria-label': 'Pages' },
    h('div', { class: 'hdr' }, row()?.name || id),
    h('div', { class: 'pages' }, PAGES.map((p) => h('button', {
      type: 'button',
      class: `btn${p.key === page ? ' on' : ''}`,
      disabled: p.later || null,
      'aria-current': p.key === page ? 'page' : null,
      onclick: () => go(`g/${encodeURIComponent(id)}/${p.key}`, true),
    }, p.art ? icon(p.art) : null, p.name))),
    h('div', { class: 'back' },
      h('button', { type: 'button', class: 'btn small', style: 'width:100%', onclick: () => go('galaxies') },
        'Galaxies')));

  show(h('div', { class: 'split' }, nav,
    h('main', { class: 'page' },
      h('div', { class: 'top' }, pill, again),
      h('section', { class: 'panel' }, title, pullable(content, () => refresh(true)), status, content))));

  function paintHeader() {
    const r = row();
    if (!r) {
      pill.replaceChildren(h('span', { class: 'due' }, 'Checking your seat…'));
      return;
    }
    pill.replaceChildren(
      h('span', { class: 'turn' }, `Turn ${r.turn ?? '?'}`),
      h('span', { class: 'sep' }),
      h('span', { class: 'due' }, due(r)),
      h('span', { class: 'sep' }),
      orders(r));
  }

  function paint() {
    paintHeader();
    const p = PAGES.find((x) => x.key === page) || PAGES[0];
    const s = kept()?.summary;
    // A page kept from an earlier turn says which turn it shows.
    const latest = row()?.turn;
    const older = s && latest !== undefined && s.turn !== latest ? ` (turn ${s.turn})` : '';
    title.textContent = s ? `${p.name}: ${s.civ}${older}` : p.name;
    if (!s) {
      content.replaceChildren();
      return;
    }
    const draw = { overview, planets, ships, recon }[page] || news;
    content.replaceChildren(draw(s));
  }

  // A refresh asked for while one runs waits on that one.
  let running = null;
  function refresh(force) {
    if (!running) running = check(force).finally(() => { running = null; });
    return running;
  }

  // The kept summary is the one the seat row names.
  const current = (k, r) => k && r && k.turn === r.turn && k.civ === r.civ && k.version === cfg.version;

  async function check(force) {
    // A recent ask about the galaxy skips the relay, not the read of a newer turn.
    if (!force && Date.now() - (checked.get(id) || 0) < RECHECK_MS && current(kept(), row())) return;
    again.disabled = true;
    status.className = 'status';
    try {
      const rows = await relay.seats();
      save('seats', rows);
      checked.set(id, Date.now());
      const r = rows.find((x) => x.id === id);
      paintHeader();
      if (!r) {
        status.textContent = 'This account no longer holds a seat in this galaxy.';
        return;
      }
      if (r.reclaimed) {
        status.textContent = 'Your seat in this galaxy was reclaimed. Ask to join again from the launcher.';
        return;
      }
      if (current(kept(), r)) {
        status.textContent = force ? `Turn ${r.turn} is the latest.` : '';
        return;
      }
      status.textContent = `Reading turn ${r.turn}…`;
      const wire = await relay.view(id, r.turn);
      let summary;
      try {
        summary = await reader.summarize(wire, r.civ);
      } catch (e) {
        throw new Error(`Turn ${r.turn} could not be read (Companion ${cfg.version}): ${e.message}`);
      }
      // A copy of another turn is never shown under this one's number.
      if (summary.turn !== r.turn) {
        throw new Error(`The game server sent turn ${summary.turn} for turn ${r.turn}. Try again in a minute.`);
      }
      save(`sum.${id}`, { turn: r.turn, civ: r.civ, version: cfg.version, summary });
      status.textContent = '';
      if (location.hash.startsWith(`#g/${encodeURIComponent(id)}/`)) paint();
    } catch (e) {
      if (location.hash.startsWith(`#g/${encodeURIComponent(id)}/`)) paint();
      failed(e, status);
    } finally {
      again.disabled = false;
    }
  }

  paint();
  if (!kept()) status.textContent = 'Loading…';
  refresh(false);
  ticking = setInterval(paintHeader, 30_000);
}

// ----- the pages ------------------------------------------------------------

function news(s) {
  const items = [...(s.news || [])].reverse();
  if (!items.length) return h('p', { class: 'status' }, 'No news.');
  return h('div', {}, items.map((n) => {
    const text = h('pre', { hidden: true }, n.text);
    const item = h('div', { class: 'item' });
    const toggle = h('button', {
      type: 'button', 'aria-expanded': 'false',
      onclick: () => {
        const open = text.hidden;
        text.hidden = !open;
        item.classList.toggle('open', open);
        toggle.setAttribute('aria-expanded', String(open));
      },
    }, h('span', { class: 'when' }, `Turn ${n.turn}`), h('span', { class: 'what' }, n.title));
    item.append(toggle, text);
    return item;
  }));
}

const JOBS = [
  ['farmer', 'Farmers', 'app_food'],
  ['worker', 'Workers', 'app_production'],
  ['miner', 'Miners', null],
  ['banker', 'Bankers', 'app_gold'],
  ['scientist', 'Scientists', 'app_science'],
  ['military', 'Military', 'app_crew'],
];

const num = (n) => Number(n).toLocaleString('en-US');
const rep = (n) => Number(n).toFixed(2);

function line(label, value, art) {
  return h('tr', {}, h('td', {}, art ? icon(art) : null, label), h('td', { class: 'n' }, value));
}

function overview(s) {
  const pop = s.population || { jobs: {} };
  const known = new Set(JOBS.map((j) => j[0]));
  const jobs = [
    ...JOBS.filter(([k]) => pop.jobs[k]).map(([k, label, art]) => line(label, num(pop.jobs[k]), art)),
    ...Object.entries(pop.jobs).filter(([k]) => !known.has(k)).map(([k, n]) => line(k, num(n))),
  ];
  const citizens = Object.values(pop.jobs).reduce((a, b) => a + b, 0);
  const left = h('div', {},
    h('h2', {}, 'Population'),
    h('table', {}, h('tbody', {}, jobs,
      line('Military on planets', num(pop.stationed ?? 0), 'app_crew'),
      line('Crew on ships', num(pop.crew ?? 0), 'app_crew'),
      line('Citizens', num(citizens)))),
    h('h2', {}, 'Empire'),
    h('table', {}, h('tbody', {},
      'credits' in s ? line('Credits', num(s.credits), 'app_gold') : null,
      line('Reputation', rep(s.reputation)),
      line('Planets', num(s.planets.length), 'app_planets'),
      line('Ships', num(s.ships.reduce((n, r) => n + r.ships, 0)), 'app_ships'),
      line('Fleets', num(s.ships.filter((r) => r.fleet).length)))));
  const scores = s.scores || [];
  const right = h('div', {},
    h('h2', {}, 'Highscores'),
    scores.length
      ? h('table', {},
        h('thead', {}, h('tr', {}, h('th', {}, '#'), h('th', {}, 'Civilization'),
          h('th', { class: 'n' }, 'Score'), h('th', { class: 'n' }, 'Reputation'))),
        h('tbody', {}, scores.map((r, i) => h('tr', { class: r.me ? 'mine' : null },
          h('td', {}, i + 1), h('td', {}, r.civ), h('td', { class: 'n' }, num(r.score)),
          h('td', { class: 'n' }, rep(r.reputation))))))
      : h('p', { class: 'status' }, 'No highscores yet; the list fills at the first turn.'));
  return h('div', { class: 'cols' }, left, right);
}

// A list in the client's column order. Tapping a header sorts by it, and
// tapping it again reverses. Each column gives its cell and its sort value.
const sorted = new Map();         // page -> { col, down }

function list(page, columns, rows) {
  const wrap = h('div', {});
  function draw() {
    const by = sorted.get(page);
    const order = rows.map((r, i) => [r, i]);
    if (by) {
      const key = columns[by.col].sort;
      order.sort(([a, i], [b, j]) => {
        const x = key(a), y = key(b);
        const c = x === y ? i - j : x === undefined ? 1 : y === undefined ? -1 : x < y ? -1 : 1;
        return by.down ? -c : c;
      });
    }
    const head = columns.map((c, n) => {
      const on = by?.col === n;
      return h('th', {
        class: c.n ? 'n' : null,
        'aria-sort': on ? (by.down ? 'descending' : 'ascending') : null,
      }, h('button', {
        type: 'button', class: 'sort',
        onclick: () => {
          sorted.set(page, { col: n, down: on ? !by.down : !!c.down });
          draw();
        },
      }, c.name, on ? (by.down ? ' ▼' : ' ▲') : ''));
    });
    wrap.replaceChildren(h('table', { class: 'rows' },
      h('thead', {}, h('tr', {}, head)),
      h('tbody', {}, order.map(([r]) => h('tr', {},
        columns.map((c) => h('td', { class: c.n ? 'n' : null }, c.cell(r))))))));
  }
  draw();
  return wrap;
}

const sub = (text) => (text ? h('span', { class: 'sub' }, text) : null);
const label = (r) => `(${r.label})`;

function planets(s) {
  const rows = s.planets || [];
  if (!rows.length) return h('p', { class: 'status' }, 'No planets.');
  return list('planets', [
    { name: 'Name', sort: (r) => (r.name || label(r)).toLowerCase(),
      cell: (r) => [r.name || label(r), sub(r.name ? label(r) : '')] },
    { name: 'System', sort: (r) => `${r.system_label} ${r.founded ?? 0}`,
      cell: (r) => [r.system, sub(`(${r.system_label})`)] },
    { name: 'Population', n: true, down: true, sort: (r) => r.citizens,
      cell: (r) => [
        h('span', { class: 'dim' }, `(${num(r.military ?? 0)}) `),
        num(r.citizens), 'max' in r ? sub(`of ${num(r.max)}`) : null] },
    { name: 'Current Production', sort: (r) => r.production?.turns,
      cell: (r) => building(r.production) },
  ], rows);
}

function building(p) {
  if (!p) return '';
  if (p.kind === 'WLTH') return h('span', { class: 'dim' }, p.item);
  const left = p.turns ? `${p.turns} ${p.turns === 1 ? 'turn' : 'turns'}` : '';
  const done = 'cost' in p ? `${num(p.progress)} / ${num(p.cost)}` : '';
  return [p.item || p.kind, sub([done, left].filter(Boolean).join(' · '))];
}

function ships(s) {
  const rows = s.ships || [];
  if (!rows.length) return h('p', { class: 'status' }, 'No ships.');
  return list('ships', [
    { name: 'Name', sort: (r) => r.name.toLowerCase(),
      cell: (r) => [r.name, sub(r.fleet ? `Fleet of ${r.ships}` : '')] },
    { name: 'Condition', n: true, sort: (r) => r.condition,
      cell: (r) => ('condition' in r ? `${r.condition}%` : '') },
    { name: 'Crew', n: true, sort: (r) => r.crew,
      cell: (r) => ('crew' in r
        ? h('span', { class: r.crew < r.crew_needed ? 'short' : null }, `${num(r.crew)} / ${num(r.seats ?? r.crew_needed)}`)
        : '') },
    { name: 'Location', sort: (r) => r.location, cell: (r) => r.location || '' },
    { name: 'Command', sort: (r) => r.command, cell: (r) => r.command || '' },
    { name: 'ETA', n: true, sort: (r) => r.eta, cell: (r) => r.eta ?? '' },
  ], rows);
}

// Scouted Planets shows each planet as the civ last saw it, stale values
// included, as the client does.
function recon(s) {
  const rows = s.recon?.planets || [];
  const near = s.recon?.ships || [];
  const threats = near.filter((r) => r.threat);
  const kind = { name: 'Ship/Fleet', sort: (r) => r.kind,
    cell: (r) => h('span', { class: r.stance === 'war' ? 'short' : null }, r.kind) };
  const owner = { name: 'Owner', sort: (r) => r.owner.toLowerCase(), cell: (r) => r.owner };
  return h('div', {},
    h('h2', {}, 'Ships In Vicinity'),
    near.length
      ? list('vicinity', [kind, owner,
        { name: 'Location', sort: (r) => r.location, cell: (r) => r.location || '' }], near)
      : h('p', { class: 'status' }, 'No other ships in scanner range.'),
    h('h2', {}, 'Ships Posing A Threat'),
    threats.length
      ? list('threats', [kind, owner,
        { name: 'Location', sort: (r) => r.distance,
          cell: (r) => [r.location || '',
            sub(r.near ? `${num(r.distance)} from ${r.near}` : '')] }], threats)
      : h('p', { class: 'status' }, 'None in range.'),
    h('h2', {}, 'Scouted Planets'),
    rows.length
      ? list('recon', [
        { name: 'Planet', sort: (r) => (r.name || label(r)).toLowerCase(),
          cell: (r) => [r.name || label(r), sub(r.name ? label(r) : '')] },
        { name: 'Owner', sort: (r) => r.owner?.toLowerCase(), cell: (r) => r.owner || '' },
        { name: 'System', sort: (r) => r.system_label,
          cell: (r) => [r.system, sub(`(${r.system_label})`)] },
        { name: 'Population', n: true, down: true, sort: (r) => r.population,
          cell: (r) => [num(r.population), sub(`turn ${r.seen}`)] },
      ], rows)
      : h('p', { class: 'status' }, 'No planets scouted yet.'));
}

// ----- start ----------------------------------------------------------------

async function main() {
  const [config, words] = await Promise.all([
    fetch('config.json').then((r) => r.json()),
    fetch('words.json').then((r) => r.json()),
  ]);
  cfg = config;
  relay.start(cfg);
  await auth.start(cfg, words);
  reader.start();
  window.addEventListener('hashchange', route);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && location.hash.startsWith('#g/')) route();
  });
  route();
}

main().catch((e) => {
  app.replaceChildren(h('p', { class: 'error', style: 'padding:16px' }, `The app did not start: ${e.message}`));
});
