// Thin fetch wrapper around the Flask API. Real data only — no mock layer.
// One core, three instances: `api` below (our pages), Direct's (../direct/api/client.js) and CP's (../cp/api/client.js), made with createApi().
// All share one sign-in token and its expiry, one "Saving…" counter, one loading count and one GET cache.

import { toast } from '../utils/toast.js';

const BASE = import.meta.env.VITE_API_BASE || '';

let token = null;
let expiresAt = Infinity;   // ms, from the token itself
// Guards the expiry notice: parallel 401s must not stack toasts/redirects.
let expiredFired = false;

// A super admin's "view as" (backend/api/auth.py bearer_email): the person's email, for this tab only. Sent on every request;
// the server answers as that person, read only. Signing out ends it.
const VIEW_AS = 'scrm_view_as';
export const viewingAs = () => sessionStorage.getItem(VIEW_AS) || '';
// A tab opened from the Inventory links (Layout) carries it as ?view_as: a new tab doesn't get this tab's sessionStorage.
const carried = new URLSearchParams(window.location.search).get('view_as');
if (carried) sessionStorage.setItem(VIEW_AS, carried);
export function setViewAs(email) {
  if (email) sessionStorage.setItem(VIEW_AS, email); else sessionStorage.removeItem(VIEW_AS);
  window.location.assign('/');   // start fresh as the new person: no cached answers, no page they can't open
}
function authHeaders(h = {}) {
  if (token) h.Authorization = `Bearer ${token}`;
  const v = viewingAs();
  if (v) h['X-View-As'] = v;
  return h;
}

export function setAuthToken(t) {
  token = t;
  if (!t) sessionStorage.removeItem(VIEW_AS);
  expiresAt = t ? JSON.parse(atob(t.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).exp * 1000 : Infinity;
  if (t) expiredFired = false;   // fresh session — re-arm the expiry notice
  // User changed (login/logout) — drop everything cached for the old identity.
  dropCache();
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

// `url` = the full address (BASE + path, after the instance's rewrite).
async function request(method, url, body) {
  const headers = authHeaders({ 'Content-Type': 'application/json' });
  let res;
  try {
    res = await fetch(url, {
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
// raw = true: the Response itself (CP's CSV export reads its file name from the headers).
async function download(url, raw = false) {
  const res = await fetch(url, { method: 'GET', headers: authHeaders() });
  if (!res.ok) {
    if (res.status === 401 && token) sessionExpired();
    const text = await res.text();
    const err = new Error(`HTTP ${res.status}`);
    err.status = res.status;
    try { err.data = JSON.parse(text); } catch { /* non-JSON error body */ }
    throw err;
  }
  return raw ? res : res.blob();
}

// Tiny in-memory GET layer: identical concurrent GETs share one promise, and an
// instance's ttlFor() can keep an answer for a while (keyed on the full address).
// Any write wipes the whole cache — correctness over cleverness. Cache hits
// hand out structuredClone copies so components can't mutate shared data.
const cache = new Map();    // url -> { data, expires }
const inflight = new Map(); // url -> promise
let epoch = 0;              // bumped on writes so stale in-flight GETs never cache

function dropCache() {
  epoch += 1;
  cache.clear();
  // Drop in-flight GETs too: a fetch issued after this must not
  // join an earlier request and render stale rows.
  inflight.clear();
}

// Counts page loads in flight; LoadingVeil listens to 'api:loading'.
let loadCount = 0;
function loadDelta(d) {
  loadCount += d;
  window.dispatchEvent(new CustomEvent('api:loading', { detail: loadCount }));
}

// Global busy counter for writes — BusyOverlay listens to 'api:busy' and
// shows a "Saving…" animation while any mutation is awaiting its response.
let busyCount = 0;
function busyDelta(d) {
  busyCount = Math.max(0, busyCount + d);
  window.dispatchEvent(new CustomEvent('api:busy', { detail: busyCount }));
}

// One instance of the client.
//   url(path)       rewrites a caller's path before BASE is added (Direct's: /api/ -> /api/direct/).
//   ttlFor(path)    ms to keep a GET's answer, on the caller's own path (0 = not kept).
//   veil            GETs count for the loading veil unless { silent: true }.
//   quietWhen(data) true = no automatic success toast for that write's answer.
export function createApi({ url = (p) => p, ttlFor = () => 0, veil = true, quietWhen = () => false } = {}) {
  const at = (path) => BASE + url(path);

  function cachedGet(path, fresh = false, silent = false) {
    const key = at(path);
    // fresh=true skips the cache READ (explicit Reload / auto-sync want a network
    // hit), but still joins an in-flight fetch and still refreshes the cache.
    if (!fresh) {
      const hit = cache.get(key);
      if (hit && hit.expires > Date.now()) return Promise.resolve(structuredClone(hit.data));
    }
    let p = inflight.get(key);
    if (!p) {
      const started = epoch;
      p = request('GET', key)
        .then((data) => {
          const ttl = ttlFor(path);
          if (ttl && epoch === started) cache.set(key, { data, expires: Date.now() + ttl });
          return data;
        })
        .finally(() => inflight.delete(key));
      inflight.set(key, p);
      if (veil && !silent) { loadDelta(1); p.catch(() => {}).finally(() => loadDelta(-1)); }
    }
    return p.then((data) => structuredClone(data));
  }

  // opts.silent → no overlay AND no toast (background/fire-and-forget writes).
  // opts.toast → custom success message (string), or false to skip the success
  // toast for this one call. Failures ALWAYS toast (unless silent) — this is the
  // safety net so a note that never reached the server can't fail invisibly.
  function mutate(method, path, body, opts = {}) {
    if (!opts.silent) busyDelta(1);
    return request(method, at(path), body).then(
      (data) => {
        if (!opts.silent && opts.toast !== false && !quietWhen(data)) {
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
      dropCache();
    });
  }

  // Targeted invalidation for cross-user changes detected by polling (our own
  // writes already clear everything via mutate()).
  function invalidate(prefix) {
    const p = at(prefix);
    for (const k of [...cache.keys()]) if (k.startsWith(p)) cache.delete(k);
    for (const k of [...inflight.keys()]) if (k.startsWith(p)) inflight.delete(k);
  }

  return {
    // opts.silent = true: no loading sign (the caller shows its own).
    get: (p, opts) => cachedGet(p, opts?.fresh, opts?.silent),
    // opts.silent = true skips the global "Saving…" overlay (for background
    // writes that shouldn't block the user, e.g. fire-and-forget syncs).
    post: (p, b, opts) => mutate('POST', p, b, opts),
    put: (p, b, opts) => mutate('PUT', p, b, opts),
    patch: (p, b, opts) => mutate('PATCH', p, b, opts),
    delete: (p, opts) => mutate('DELETE', p, undefined, opts),
    // opts.raw = true: the Response, not its Blob.
    download: (p, opts) => download(at(p), opts?.raw),
    // For a file upload that shows progress (fetch can't): opens the caller's XMLHttpRequest to this instance's address with
    // our token, and applies our 401 rule to its answer. The caller sets its handlers, sends it and reads the answer itself
    // (no overlay, no toast). Like any write, it drops the GET cache once answered. Used by CP's uploads (../cp/cloudinary.js).
    openXhr: (xhr, method, p) => {
      xhr.open(method, at(p), true);
      Object.entries(authHeaders()).forEach(([k, v]) => xhr.setRequestHeader(k, v));
      xhr.addEventListener('loadend', () => {
        if (xhr.status === 401 && token) sessionExpired();
        dropCache();
      });
    },
    invalidate,
  };
}

// Our pages: nothing is kept past its request (identical concurrent GETs still share one).
export const api = createApi();
