// The player's Firebase account, as the launcher's fb_auth.py signs in: the
// public Identity Toolkit endpoints with the project's public Web API key.
// The refresh token is kept by the native TokenStore, encrypted; the ID token
// only in memory.

import { request } from './net.js';

const REFRESH_MARGIN = 300;     // seconds before expiry to renew the ID token
const KEPT = 'account';         // the TokenStore entry

let cfg, words;
let account = null;             // { uid, email, refresh, id, expires }

const store = () => window.Capacitor?.Plugins?.TokenStore;

export class AuthError extends Error {
  constructor(code, text) {
    super(text);
    this.code = code;
  }
}

// The player's words for a refusal code, as the launcher says it.
function refusal(code, detail) {
  if (words.detailed.includes(code) && detail) return new AuthError(code, detail);
  return new AuthError(code, words.said[code] || `Logging in failed (${code}).`);
}

async function call(url, payload, form) {
  let r;
  try {
    r = await request('POST', url, form ? { form: payload } : { body: payload });
  } catch {
    throw refusal('OFFLINE');
  }
  let out = {};
  try { out = JSON.parse(r.text || '{}'); } catch { /* not JSON */ }
  if (r.status >= 200 && r.status < 300) return out;
  // The message reads `CODE` or `CODE : detail`.
  const message = String(out?.error?.message || `HTTP_${r.status}`);
  const at = message.indexOf(' : ');
  const code = (at < 0 ? message : message.slice(0, at)).trim();
  throw refusal(code, at < 0 ? '' : message.slice(at + 3).trim());
}

async function keep() {
  const s = store();
  const kept = JSON.stringify({ uid: account.uid, email: account.email, refresh: account.refresh });
  if (s) await s.set({ name: KEPT, value: kept });
}

function took(got, email) {
  account = {
    uid: got.localId || got.user_id,
    email: email ?? account?.email,
    refresh: got.refreshToken || got.refresh_token,
    id: got.idToken || got.id_token,
    expires: Date.now() / 1000 + Number(got.expiresIn || got.expires_in || 3600),
  };
}

export async function start(config, said) {
  cfg = config;
  words = said;
  const s = store();
  if (!s) return null;
  const got = await s.get({ name: KEPT });
  if (!got?.value) return null;
  try {
    const kept = JSON.parse(got.value);
    account = { ...kept, id: null, expires: 0 };
    return account.email;
  } catch {
    await s.remove({ name: KEPT });
    return null;
  }
}

export function email() {
  return account?.email ?? null;
}

export async function logIn(address, password) {
  address = (address || '').trim();
  if (!address) throw refusal('MISSING_EMAIL');
  if (!address.includes('@')) throw refusal('INVALID_EMAIL');
  if (!password) throw refusal('MISSING_PASSWORD');
  const got = await call(`${cfg.toolkit}accounts:signInWithPassword?key=${cfg.api_key}`,
    { email: address, password, returnSecureToken: true });
  took(got, got.email || address);
  await keep();
}

// Android picks the Google account; Firebase turns its ID token into the
// project's account for that Google login, as the launcher's log_in_google.
export async function logInGoogle() {
  const google = window.Capacitor?.Plugins?.GoogleSignIn;
  if (!google) throw refusal('GOOGLE_REFUSED');
  let picked;
  try {
    picked = await google.signIn({ client: cfg.google });
  } catch (e) {
    throw refusal(e?.code === 'CANCELLED' ? 'CANCELLED' : 'GOOGLE_REFUSED');
  }
  const got = await call(`${cfg.toolkit}accounts:signInWithIdp?key=${cfg.api_key}`, {
    postBody: `id_token=${encodeURIComponent(picked.idToken)}&providerId=google.com`,
    requestUri: 'http://localhost', returnSecureToken: true,
  });
  if (got.needConfirmation || !got.idToken) throw refusal('GOOGLE_REFUSED');
  took(got, got.email);
  await keep();
}

export async function sendReset(address) {
  address = (address || '').trim();
  if (!address) throw refusal('MISSING_EMAIL');
  await call(`${cfg.toolkit}accounts:sendOobCode?key=${cfg.api_key}`,
    { requestType: 'PASSWORD_RESET', email: address });
}

// A fresh ID token, renewed shortly before it expires. A refresh token the
// service no longer honours signs the player out.
export async function token() {
  if (!account) throw new AuthError('SIGNED_OUT', 'Log in to continue.');
  if (account.id && account.expires - Date.now() / 1000 > REFRESH_MARGIN) return account.id;
  try {
    const got = await call(`${cfg.securetoken}?key=${cfg.api_key}`,
      { grant_type: 'refresh_token', refresh_token: account.refresh }, true);
    took(got);
    await keep();
    return account.id;
  } catch (e) {
    if (['TOKEN_EXPIRED', 'USER_DISABLED', 'USER_NOT_FOUND', 'INVALID_REFRESH_TOKEN']
      .includes(e.code)) {
      await logOut();
      throw new AuthError('SIGNED_OUT', 'Your login has ended. Log in again.');
    }
    throw e;
  }
}

export async function logOut() {
  account = null;
  const s = store();
  if (s) await s.remove({ name: KEPT });
  try { await window.Capacitor?.Plugins?.GoogleSignIn?.signOut(); } catch { /* none chosen */ }
}
