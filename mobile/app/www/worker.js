// Runs the project's own Python (server/summary.py) on a view, off the page's
// thread. Pyodide starts once, when the app opens.
import { loadPyodide } from './pyodide/pyodide.mjs';

const ready = (async () => {
  const t = performance.now();
  const py = await loadPyodide({ indexURL: './pyodide/' });
  const zip = await (await fetch('./py.zip')).arrayBuffer();
  py.unpackArchive(zip, 'zip', { extractDir: '/cs' });
  await py.runPythonAsync("import sys, json; sys.path.insert(0, '/cs/server'); import summary");
  postMessage({ ready: Math.round(performance.now() - t) });
  return py;
})();

onmessage = async (e) => {
  const { id, wire, civ } = e.data;
  try {
    const py = await ready;
    const t = performance.now();
    py.globals.set('WIRE', wire);
    py.globals.set('CIV', civ);
    const out = py.runPython('json.dumps(summary.summarize(WIRE, CIV))');
    py.globals.delete('WIRE');
    postMessage({ id, json: out, ms: Math.round(performance.now() - t) });
  } catch (err) {
    // A Python error's last line names it.
    const text = String(err?.message || err).trim().split('\n').pop();
    postMessage({ id, error: text });
  }
};
