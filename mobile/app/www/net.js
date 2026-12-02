// HTTP through Capacitor's native layer, which CORS does not apply to.
// In a plain browser (no Capacitor) it falls back to fetch.

const native = () => window.Capacitor?.Plugins?.CapacitorHttp;

export class NetError extends Error {
  constructor(status, text) {
    super(text);
    this.status = status;
  }
}

function header(headers, name) {
  const want = name.toLowerCase();
  for (const [k, v] of Object.entries(headers || {})) {
    if (k.toLowerCase() === want) return Array.isArray(v) ? v[0] : v;
  }
  return null;
}

// { status, headers, text } for one request. `follow: false` stops at a
// redirect so the caller decides where its token goes.
export async function request(method, url, { headers = {}, body, form, follow = true } = {}) {
  const http = native();
  // The native layer takes the object and encodes it for the content type.
  let data, sent;
  if (form) {
    data = form;
    sent = new URLSearchParams(form).toString();
    headers = { ...headers, 'Content-Type': 'application/x-www-form-urlencoded' };
  } else if (body !== undefined) {
    data = body;
    sent = JSON.stringify(body);
    headers = { ...headers, 'Content-Type': 'application/json' };
  }
  try {
    if (http) {
      const r = await http.request({
        method, url, headers, data, responseType: 'text',
        disableRedirects: !follow, connectTimeout: 20000, readTimeout: 60000,
      });
      const text = typeof r.data === 'string' ? r.data : JSON.stringify(r.data ?? '');
      return { status: r.status, headers: r.headers || {}, text };
    }
    const r = await fetch(url, { method, headers, body: sent, redirect: follow ? 'follow' : 'manual' });
    return { status: r.status, headers: Object.fromEntries(r.headers), text: await r.text() };
  } catch (e) {
    throw new NetError(0, String(e?.message || e));
  }
}

export { header };
