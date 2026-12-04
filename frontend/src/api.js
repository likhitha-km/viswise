import { useCallback, useEffect, useRef, useState } from 'react';

export class ApiError extends Error {
  constructor(message, status, code, field) { super(message); this.status = status; this.code = code; this.field = field; }
}

let onUnauthorized = null;
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

async function request(method, path, body, { raw = false, signal, file } = {}) {
  const opts = { method, headers: { 'x-viswise': '1' }, credentials: 'same-origin', signal };
  if (file) { opts.headers['Content-Type'] = 'application/octet-stream'; opts.body = file; }
  else if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, opts); }
  catch (e) {
    if (e.name === 'AbortError') throw e;
    throw new ApiError('We could not reach Viswise. Check your connection and try again.', 0, 'network');
  }
  if (raw && res.ok) return res;
  let data = null;
  const text = await res.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = null; }
  if (!res.ok) {
    const err = data?.error || {};
    if (res.status === 401 && onUnauthorized && !path.startsWith('/api/auth/')) onUnauthorized();
    throw new ApiError(err.message || 'Something went wrong. Please try again.', res.status, err.code, err.field);
  }
  return data;
}

export const api = {
  get: (p, o) => request('GET', p, undefined, o),
  post: (p, b, o) => request('POST', p, b ?? {}, o),
  put: (p, b, o) => request('PUT', p, b ?? {}, o),
  patch: (p, b, o) => request('PATCH', p, b ?? {}, o),
  del: (p, o) => request('DELETE', p, undefined, o),
  upload: (p, file, o) => request('POST', p, undefined, { ...o, file }),
};

export async function download(path, fallbackName) {
  const res = await request('GET', path, undefined, { raw: true });
  const blob = await res.blob();
  const cd = res.headers.get('content-disposition') || '';
  const m = cd.match(/filename="?([^"]+)"?/);
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = m ? m[1] : fallbackName; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Fetch a resource; optional polling while `poll(data)` returns a truthy interval in ms. */
export function useApi(path, { poll, deps = [] } = {}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(!!path);
  const pollRef = useRef(poll); pollRef.current = poll;
  const tick = useRef(0);
  const load = useCallback(async (quiet = false) => {
    if (!path) return;
    const my = ++tick.current;
    if (!quiet) setLoading(true);
    try {
      const d = await api.get(path);
      if (my === tick.current) { setData(d); setError(null); }
    } catch (e) {
      if (my === tick.current && e.name !== 'AbortError') setError(e);
    } finally { if (my === tick.current) setLoading(false); }
  }, [path, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { setData(null); load(); }, [load]);
  useEffect(() => {
    if (!data || !pollRef.current) return;
    const ms = pollRef.current(data);
    if (!ms) return;
    const t = setTimeout(() => { if (document.visibilityState === 'visible') load(true); else setData((d) => ({ ...d })); }, ms);
    return () => clearTimeout(t);
  }, [data, load]);
  return { data, error, loading, reload: load, setData };
}
