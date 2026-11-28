// The relay's routes the companion reads, each with the player's ID token.

import { request, header } from './net.js';
import * as auth from './auth.js';

let cfg;

export class RelayError extends Error {
  constructor(status, text) {
    super(text);
    this.status = status;
  }
}

export function start(config) {
  cfg = config;
}

async function get(path, follow = true) {
  const tok = await auth.token();
  let r;
  try {
    r = await request('GET', cfg.relay + path,
      { headers: { Authorization: `Bearer ${tok}` }, follow });
  } catch {
    throw new RelayError(0, 'The game server cannot be reached. Check your connection.');
  }
  if (r.status >= 300 && r.status < 400 && !follow) return r;
  if (r.status < 200 || r.status >= 300) {
    let text = `The game server answered ${r.status}.`;
    try { text = JSON.parse(r.text).error || text; } catch { /* not JSON */ }
    throw new RelayError(r.status, text);
  }
  return r;
}

const json = async (path) => JSON.parse((await get(path)).text);

// The account's seats in every galaxy (`/_me`).
export async function seats() {
  return (await json('/_me')).galaxies;
}

// A galaxy's turn, deadline and roster (`/state`).
export async function state(galaxy) {
  return json(`/${encodeURIComponent(galaxy)}/state`);
}

// This seat's view of a turn, in the wire form. The relay redirects to a
// signed Storage URL; the token is not sent there.
export async function view(galaxy, turn) {
  const r = await get(`/${encodeURIComponent(galaxy)}/turn/${turn}`, false);
  if (r.status === 200) return r.text;
  const where = header(r.headers, 'location');
  let host = '';
  try { host = new URL(where).host; } catch { /* no location */ }
  if (!cfg.storage.includes(host)) {
    throw new RelayError(r.status, 'The game server sent the turn somewhere unexpected.');
  }
  let got;
  try {
    got = await request('GET', where);
  } catch {
    throw new RelayError(0, 'The turn could not be downloaded. Check your connection.');
  }
  if (got.status !== 200) {
    throw new RelayError(got.status, `The turn could not be downloaded (${got.status}).`);
  }
  return got.text;
}
