// The page's side of worker.js: one summary per request, in order.

let worker = null;
let next = 1;
const waiting = new Map();

export function start() {
  if (worker) return;
  worker = new Worker('./worker.js', { type: 'module' });
  worker.onmessage = (e) => {
    const m = e.data;
    if (m.ready !== undefined) {
      console.log(`Python ready in ${m.ready} ms`);
      return;
    }
    const w = waiting.get(m.id);
    waiting.delete(m.id);
    if (!w) return;
    if (m.error) w.reject(new Error(m.error));
    else {
      console.log(`Summary in ${m.ms} ms`);
      w.resolve(JSON.parse(m.json));
    }
  };
  worker.onerror = (e) => {
    for (const w of waiting.values()) w.reject(new Error(e.message || 'the reader stopped'));
    waiting.clear();
  };
}

export function summarize(wire, civ) {
  start();
  const id = next++;
  return new Promise((resolve, reject) => {
    waiting.set(id, { resolve, reject });
    worker.postMessage({ id, wire, civ });
  });
}
