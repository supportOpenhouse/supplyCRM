// Thin fetch wrapper around the Flask API. Real data only — no mock layer.

import { toast } from '../utils/toast.js';

const BASE = import.meta.env.VITE_API_BASE || '';

let token = null;
let expiresAt = Infinity;   // ms, from the token itself
// Guards the expiry notice: parallel 401s must not stack toasts/redirects.
let expiredFired = false;

export function setAuthToken(t) {
  token = t;
  expiresAt = t ? JSON.parse(atob(t.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).exp * 1000 : Infinity;
  if (t) expiredFired = false;   // fresh session — re-arm the expiry notice
  // User changed (login/logout) — drop everything cached for the old identity.
  epoch += 1;
  cache.clear();
  inflight.clear();
}

// Log out by itself when the session runs out, even on a page nobody is touching.
// A repeating check, not one long timer: those stop while a laptop sleeps.
function checkExpiry() { if (Date.now() >= expiresAt) sessionExpired(); }
setInterval(checkExpiry, 15_000);
document.addEventListener('visibilitychange', checkExpiry);

// The session ran out, or a 401 while we still hold a token = the server killed it. Say so once,
// then let AuthContext drop auth so RequireAuth lands the user on /login. A soft
// redirect (not location.reload) keeps the toast alive across the route change.
function sessionExpired() {
  if (expiredFired) return;
  // Already logged in again in another tab: carry on with that session.
  const stored = localStorage.getItem('scrm_token');
  if (stored && stored !== token) { setAuthToken(stored); return; }
  expiredFired = true;
  toast('Session expired. Please login again.', 'error');
  window.dispatchEvent(new CustomEvent('auth:expired'));
}

async function request(method, path, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(BASE + path, {
      method,
      headers,
      body: body == null ? undefined : JSON.stringify(body),
    });
  } catch {
    const err = new Error('Network error — could not reach the server. Please retry.');
    err.status = 0;
    throw err;
  }
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    // Not JSON: the host's own error page (a timeout or a crashed worker), not our API.
    const err = new Error(res.ok
      ? 'The server sent back something unexpected. Please retry.'
      : `Server error ${res.status}: the server took too long or failed. Please retry in a minute.`);
    err.status = res.status;
    throw err;
  }
  if (!res.ok) {
    // `token` gate: a 401 with no token is just a failed sign-in, not an expiry.
    if (res.status === 401 && token) sessionExpired();
    const err = new Error(data?.error || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

// Authenticated GET returning the raw response Blob — for file downloads
// (CSV export) where the JSON wrapper doesn't apply. Needs the real backend.
async function download(path) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(BASE + path, { method: 'GET', headers });
  if (!res.ok) {
    if (res.status === 401 && token) sessionExpired();
    const text = await res.text();
    const err = new Error(`HTTP ${res.status}`);
    err.status = res.status;
    try { err.data = JSON.parse(text); } catch { /* non-JSON error body */ }
    throw err;
  }
  return res.blob();
}

// Tiny in-memory GET layer: identical concurrent GETs share one promise, and a
// few hot read endpoints get a short TTL cache (keyed on full path+query).
// Any write wipes the whole cache — correctness over cleverness. Cache hits
// hand out structuredClone copies so components can't mutate shared data.

// Path-prefix → TTL in seconds. First match wins (most specific first).
// Caching is safe even for live data: any write (post/put/patch/delete) wipes
// the whole cache in mutate(), so a cached page only ever survives until the
// next mutation or its TTL — whichever comes first. The inventory-list and
// home-summary rules below are what make navigating BACK to a board instant
// (the table is served from cache instead of refetched).
// Every API caches for 10 min; the Home summary for 5 min. Any write still
// wipes the whole cache (mutate), so your own edits are never stale.
const TTL_RULES = [
  ['/api/home/summary', 300],       // Home cards — 5 min
  ['/api/users/master-areas', 600],
  ['/api/inventory/societies', 600],
  ['/api/inventory/counts', 600],
  ['/api/inventory/notifications', 600],
  ['/api/inventory?', 600],
  ['/api/tickets/pending-count', 10],   // live ticket badge — keep short
  ['/api/tickets?oh_id=', 600],
  ['/api/tickets?', 600],
  ['/api/geo/', 600],
  ['/api/users', 600],
];
// Single-record detail (/api/inventory/<oh_id>) — re-expanding a row shouldn't
// refetch. Static sub-routes are excluded; /<oh_id>/visible-rms has an extra
// segment so it never matches.
const INV_DETAIL_RE = /^\/api\/inventory\/(?!counts$|ids$|badges|notifications$|societies|export)[^/?]+$/;
function ttlFor(path) {
  // Single-record detail (opened from the bell / Logs UID) — cache 10 min so
  // re-opening an already-viewed oh_id never refetches. Any write clears it.
  if (INV_DETAIL_RE.test(path)) return 600 * 1000;
  const rule = TTL_RULES.find(([prefix]) => path.startsWith(prefix));
  return rule ? rule[1] * 1000 : 0;
}

const cache = new Map();    // path -> { data, expires }
const inflight = new Map(); // path -> promise
let epoch = 0;              // bumped on writes so stale in-flight GETs never cache

// Counts page loads in flight; LoadingVeil listens to 'api:loading'.
let loadCount = 0;
function loadDelta(d) {
  loadCount += d;
  window.dispatchEvent(new CustomEvent('api:loading', { detail: loadCount }));
}

function cachedGet(path, fresh = false, silent = false) {
  // fresh=true skips the cache READ (explicit Reload / auto-sync want a network
  // hit), but still joins an in-flight fetch and still refreshes the cache.
  if (!fresh) {
    const hit = cache.get(path);
    if (hit && hit.expires > Date.now()) return Promise.resolve(structuredClone(hit.data));
  }
  let p = inflight.get(path);
  if (!p) {
    const started = epoch;
    p = request('GET', path)
      .then((data) => {
        const ttl = ttlFor(path);
        if (ttl && epoch === started) cache.set(path, { data, expires: Date.now() + ttl });
        return data;
      })
      .finally(() => inflight.delete(path));
    inflight.set(path, p);
    if (!silent) { loadDelta(1); p.catch(() => {}).finally(() => loadDelta(-1)); }
  }
  return p.then((data) => structuredClone(data));
}

// Global busy counter for writes — BusyOverlay listens to 'api:busy' and
// shows a "Saving…" animation while any mutation is awaiting its response.
let busyCount = 0;
function busyDelta(d) {
  busyCount = Math.max(0, busyCount + d);
  window.dispatchEvent(new CustomEvent('api:busy', { detail: busyCount }));
}

// opts.silent → no overlay AND no toast (background/fire-and-forget writes).
// opts.toast → custom success message (string), or false to skip the success
// toast for this one call. Failures ALWAYS toast (unless silent) — this is the
// safety net so a note that never reached the server can't fail invisibly.
function mutate(method, path, body, opts = {}) {
  if (!opts.silent) busyDelta(1);
  return request(method, path, body).then(
    (data) => {
      if (!opts.silent && opts.toast !== false) {
        toast(typeof opts.toast === 'string' ? opts.toast : 'Saved', 'success');
      }
      return data;
    },
    (err) => {
      // 401 → the session-expired toast already explains it; don't stack a second.
      if (!opts.silent && err?.status !== 401) {
        const msg = err?.status === 0
          ? 'Not saved — network issue. Your change wasn’t stored. Please retry.'
          : `Not saved — ${err?.message || 'the server rejected the change'}. Please retry.`;
        toast(msg, 'error');
      }
      throw err;  // re-throw so component-level catch/optimistic-revert still runs
    },
  ).finally(() => {
    if (!opts.silent) busyDelta(-1);
    epoch += 1;
    cache.clear();
    // Drop in-flight GETs too: a fetch issued after this write must not
    // join a pre-write request and render stale rows.
    inflight.clear();
  });
}

// Targeted invalidation for cross-user changes detected by polling (our own
// writes already clear everything via mutate()).
function invalidate(prefix) {
  for (const k of [...cache.keys()]) if (k.startsWith(prefix)) cache.delete(k);
  for (const k of [...inflight.keys()]) if (k.startsWith(prefix)) inflight.delete(k);
}

export const api = {
  // opts.silent = true: no loading sign (the caller shows its own).
  get: (p, opts) => cachedGet(p, opts?.fresh, opts?.silent),
  // opts.silent = true skips the global "Saving…" overlay (for background
  // writes that shouldn't block the user, e.g. fire-and-forget syncs).
  post: (p, b, opts) => mutate('POST', p, b, opts),
  put: (p, b, opts) => mutate('PUT', p, b, opts),
  patch: (p, b, opts) => mutate('PATCH', p, b, opts),
  delete: (p, opts) => mutate('DELETE', p, undefined, opts),
  download,
  invalidate,
};

