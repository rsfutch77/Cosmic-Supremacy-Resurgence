// Times each step from app start to a summary of a bundled sample view.
import { loadPyodide } from './pyodide/pyodide.mjs';

const t0 = performance.now();
const times = document.querySelector('#times tbody');
const log = document.getElementById('log');

function say(text) {
  log.textContent += text + '\n';
  console.log(text);
}

function row(tbody, label, value) {
  const tr = document.createElement('tr');
  const a = document.createElement('td');
  const b = document.createElement('td');
  a.textContent = label;
  b.textContent = value;
  b.className = 'n';
  tr.append(a, b);
  tbody.append(tr);
}

async function step(label, fn) {
  const t = performance.now();
  const out = await fn();
  const ms = Math.round(performance.now() - t);
  row(times, label, `${ms} ms`);
  say(`${label}: ${ms} ms`);
  return out;
}

// A plain JavaScript loop, to compare this device's speed with a desktop's.
function calibrate() {
  let x = 0;
  for (let i = 0; i < 50_000_000; i++) x = (x + i * 7) % 1000003;
  return x;
}

async function main() {
  await step('JS loop (calibration)', calibrate);
  const py = await step('Start Pyodide', () => loadPyodide({ indexURL: './pyodide/' }));
  await step('Unpack project modules', async () => {
    const buf = await (await fetch('./py.zip')).arrayBuffer();
    py.unpackArchive(buf, 'zip', { extractDir: '/cs' });
  });
  await step('Import summary.py', () => py.runPythonAsync(
    "import sys, json; sys.path.insert(0, '/cs/server'); import summary"));
  const rows = (await (await fetch('./samples/index.txt')).text()).trim().split('\n');
  const [name, civ] = rows[0].split('\t');
  const wire = await step(`Read ${name}`, async () =>
    (await fetch(`./samples/${name}`)).text());
  row(times, 'View size', `${(wire.length / 1024).toFixed(0)} KB`);
  py.globals.set('WIRE', wire);
  py.globals.set('CIV', civ);
  const run = () => JSON.parse(py.runPython('json.dumps(summary.summarize(WIRE, CIV))'));
  const out = await step('Summarize (first)', run);
  await step('Summarize (second)', run);
  row(times, 'Tap to summary', `${Math.round(performance.now() - t0)} ms`);
  show(out);
  document.getElementById('again').onclick = () => step('Summarize (again)', run);
}

function show(s) {
  document.getElementById('title').textContent = `${s.civ}, turn ${s.turn}`;
  const tb = document.querySelector('#summary tbody');
  for (const k of ['credits', 'reputation', 'planets', 'ships', 'fleets']) {
    if (k in s) row(tb, k, String(s[k]));
  }
  for (const [job, n] of Object.entries(s.population.jobs)) row(tb, job, String(n));
  for (const r of s.scores || []) row(tb, `score ${r.civ}`, String(r.score));
  const items = s.news || [];
  row(tb, 'news items', String(items.length));
  for (const n of items.slice(-3)) row(tb, `turn ${n.turn}`, n.title);
}

main().catch((e) => say(`Failed: ${e && e.stack || e}`));
