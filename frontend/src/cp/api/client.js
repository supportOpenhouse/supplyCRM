// Shell, not a copy: CP Inventory Portal's src/api.js (1a384fe) with its transport swapped for an instance of this app's one
// client (../../api/client.js), so CP's screens share our sign-in token (and its expiry, and adopting a newer `scrm_token` from
// another tab) and the GET cache. Every helper in `api` keeps CP's name, path and body. Differences from CP's file:
//  - CP's auth.js session (cookie + "View as CP" token, its forced reload on a 401) is not used: our token goes as a Bearer
//    header on every call (no cookies), and a 401 is ours (the session-expired toast, then our sign-in page);
//  - API_BASE is '/api' (CP read VITE_API_BASE_URL); the instance sends '/api/...' to '/api/cp/...';
//  - request(): CP's fetch, GET cache and in-flight de-dup are the shared core's, on the same rules (CP's TTL_RULES, any write
//    wipes the cache, identical GETs share one promise, reads hand out clones). Writes are silent there: no "Saving…" overlay and
//    no toast, as in CP (nothing in CP fed its overlay; its panels toast their own success), so the core's quietWhen
//    (switched_off) is never needed. CP's own "Update failed" toast for /admin/ writes is kept;
//  - `auth`, `autoLogout` and `resetCacheOnWrite` are accepted and ignored: our token goes on every call, the 401 rule is ours,
//    and a preset save wipes the GET cache like any write (CP kept it);
//  - errors are CP's ApiError, but a network error reads "Network error — could not reach the server. Please retry." (CP:
//    "Network error: <browser message>"), and a 2xx that isn't JSON throws (CP returned null);
//  - a DELETE sends no body (the core's delete has none): only the partner helper deleteVideo sent one, unused here;
//  - the ticket helpers and the two ticket TTL rules are left out (tickets stay in CP);
//  - invalidateCache / resetCache drop CP's cached reads through the core (the core also clears everything at every sign-in /
//    sign-out, where CP's AuthContext called resetCache);
//  - downloadAdminCsv() fetches through the core's download (our token, our 401 rule); CP's filename and link code are unchanged.
//  - openUpload() (not CP's) opens cloudinary.js's upload XMLHttpRequest through the core (our token, our 401 rule).

/**
 * Thin API client. Attaches JWT, parses JSON, throws ApiError on non-2xx.
 */

import { createApi } from '../../api/client.js';

const API_BASE = '/api';

export class ApiError extends Error {
  constructor(status, data) {
    super(data?.error || `Request failed (${status})`);
    this.status = status;
    this.data = data;
  }
}

// TTL (seconds) by path prefix — FIRST match wins. No match → 0 → not cached.
const TTL_RULES = [
  ['/me', 0],                        // identity — always fresh
  ['/health', 0],
  ['/version', 0],                   // update gate — always fresh
  // CHAT REMOVED 2026-10-08
  // ['/comet/', 20],                   // chat state (requests / access / history)
  ['/submissions/stats', 120],
  ['/', 1800],                       // everything else (most reads) — 30 min
];
function ttlFor(path) {
  for (const [prefix, ttl] of TTL_RULES) if (path.startsWith(prefix)) return ttl;
  return 0;
}

// The shared core's instance: CP's TTL rules on CP's own paths, no loading veil (CP's screens show their own loaders).
const cp = createApi({
  url: (path) => path.replace(/^\/api\//, '/api/cp/'),
  ttlFor: (path) => ttlFor(path.slice(API_BASE.length)) * 1000,
  veil: false,
});
const SILENT = { silent: true };

// Drop matching cache entries — for cross-user changes caught by polling
// (e.g. a tickets:updated broadcast), which aren't your own writes.
function invalidateCache(prefix) {
  cp.invalidate(`${API_BASE}${prefix}`);
}

// Clear every cached CP read.
function resetCache() {
  cp.invalidate(`${API_BASE}/`);
}

async function request(path, { method = 'GET', body = null, fresh = false } = {}) {
  const url = `${API_BASE}${path}`;
  try {
    if (method === 'GET') return await cp.get(url, { fresh });
    if (method === 'DELETE') return await cp.delete(url, SILENT);
    return await cp[method.toLowerCase()](url, body, SILENT);
  } catch (e) {
    const err = new ApiError(e.status, e.data || { error: e.message });
    // The submission detail panel is optimistic now (no re-fetch to reveal an
    // error), so surface admin save failures as a toast. Skip 401 (the logout
    // path handles it). Success toasts are fired by the panels themselves.
    if (method !== 'GET' && path.startsWith('/admin/') && err?.status !== 401) {
      window.dispatchEvent(new CustomEvent('app-toast', {
        detail: { message: `Update failed: ${err?.message || 'please retry'}`, kind: 'err' },
      }));
    }
    throw err;
  }
}

function buildQuery(params) {
  const entries = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '');
  if (entries.length === 0) return '';
  return '?' + entries.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
}

export { API_BASE };

export const api = {
  // Auth
  phoneLogin: (phone) =>
    request('/auth/phone-login', { method: 'POST', body: { phone }, auth: false }),
  sendOtp: (phone) =>
    request('/auth/send-otp', { method: 'POST', body: { phone }, auth: false }),
  verifyOtp: (phone, code) =>
    request('/auth/verify-otp', { method: 'POST', body: { phone, code }, auth: false }),
  me: () => request('/me'),
  // App-mount session probe: same as me() but never triggers force-logout/
  // reload, so a logged-out visitor just lands on Login instead of looping.
  meBootstrap: () => request('/me', { autoLogout: false }),
  // Clears the HttpOnly session cookie server-side. auth:false (no header
  // needed; cookie rides along via credentials:'include') and never reloads.
  logout: () => request('/auth/logout', { method: 'POST', auth: false }),

  // Public lookups
  getRmContacts: () => request('/rm-contacts', { auth: false }),
  // Auth'd: returns the CP's own assigned RM (via channel_partners.rm -> rms)
  getMyRm: () => request('/my-rm'),

  // Societies
  searchSocieties: (search = '', limit = 20, city = '') => {
    const qs = new URLSearchParams();
    if (search) qs.set('search', search);
    qs.set('limit', String(limit));
    if (city) qs.set('city', city);
    return request(`/societies?${qs.toString()}`);
  },
  getSocietyInventory: (id) => request(`/societies/${id}/inventory`),

  // Submissions (CP side)
  listSubmissions: () => request('/submissions'),
  // Accurate per-stage counts over the CP's FULL history (the list caps at 100).
  submissionsStats: () => request('/submissions/stats'),
  // Search the CP's full submission history (server-side, past the 100 cap).
  searchSubmissions: (q) => request(`/submissions/search?q=${encodeURIComponent(q)}`),
  createSubmission: (payload) =>
    request('/submissions', { method: 'POST', body: payload }),
  checkDuplicate: (payload) =>
    request('/check-duplicate', { method: 'POST', body: payload }),
  // CP accepts or rejects a pending counter offer (optional comment)
  counterOfferResponse: (submissionId, action /* 'accept' | 'reject' */, comment = '') =>
    request(`/submissions/${submissionId}/counter-offer-response`, {
      method: 'POST', body: { action, comment },
    }),
  // Timeline for a CP's own submission (detail modal)
  listMySubmissionEvents: (submissionId) =>
    request(`/submissions/${submissionId}/events`),
  // CP shares media on a Submitted listing (Cloudinary refs already uploaded
  // client-side). payload: { photos: [public_id], videos: [{public_id, url}] }
  shareMedia: (submissionId, payload) =>
    request(`/submissions/${submissionId}/media`, { method: 'POST', body: payload }),
  // CP deletes one of their uploaded videos by Cloudinary public_id.
  deleteVideo: (submissionId, publicId) =>
    request(`/submissions/${submissionId}/media/video`, { method: 'DELETE', body: { public_id: publicId } }),
  // RMs in the submission's city — for the "Book visit" RM dropdown.
  getRmOptions: (submissionId) =>
    request(`/submissions/${submissionId}/rm-options`),
  // CP requests a visit slot. payload: { date, slot, rm_id }
  bookVisit: (submissionId, payload) =>
    request(`/submissions/${submissionId}/book-visit`, { method: 'POST', body: payload }),

  // Admin (staff only)
  adminListSubmissions: (filters = {}, opts = {}) =>
    request(`/admin/submissions${buildQuery(filters)}`, opts),
  // Daily submission counts for Home's trend chart. Always returns exactly
  // `days` points (zero-filled server-side), oldest first.
  adminSubmissionsByDate: (days = 30) =>
    request(`/admin/submissions/by-date${buildQuery({ days })}`),
  adminGetSubmission: (id) => request(`/admin/submissions/${id}`),
  // A matched Direct Inventory lead, read-only (MatchDetailsModal's detail view).
  adminGetDirectLead: (ohId) => request(`/admin/direct-inventory/${encodeURIComponent(ohId)}`),
  // Admin/manager: listings no active RM can work (disabled RM, or none),
  // grouped by owner — { total, live, owners: [{ rm_id, rm_name, n, live }] }.
  adminInvalidRmSummary: () => request('/admin/submissions/invalid-rm'),
  adminChangeStatus: (id, status, statusReason = null) =>
    request(`/admin/submissions/${id}/status`, {
      method: 'POST',
      body: statusReason == null ? { status } : { status, status_reason: statusReason },
    }),
  adminAddComment: (id, text) =>
    request(`/admin/submissions/${id}/comment`, { method: 'POST', body: { text } }),
  adminUpdateSubmission: (id, fields) =>
    request(`/admin/submissions/${id}`, { method: 'PATCH', body: fields }),
  adminDeleteSubmission: (id) =>
    request(`/admin/submissions/${id}`, { method: 'DELETE' }),
  adminGetCpHistory: (cpId) =>
    request(`/admin/cp/${cpId}/submissions`),
  // Active RMs only, unless `includeInactive` — which ONLY the board's RM
  // filter should pass. Every assignment picker relies on the default, so a
  // deactivated RM can never be chosen as a target. Separate cache keys, since
  // the query string differs.
  adminListRms: ({ includeInactive = false } = {}) =>
    request(`/admin/rms${includeInactive ? '?include_inactive=true' : ''}`),
  // Admin-only: change a CP's permanent RM (channel_partners.rm_id)
  // rmId may be null to unassign.
  adminSetCpRm: (cpId, rmId) =>
    request(`/admin/channel-partners/${cpId}/rm`, {
      method: 'PATCH',
      body: { rm_id: rmId },
    }),
  // statusReason is required by the backend when status === 'Rejected' (one
  // of REJECTED_REASONS) and ignored/cleared otherwise — same rule as the
  // single-row adminChangeStatus above.
  adminBulkStatus: (ids, status, statusReason = null) =>
    request('/admin/submissions/bulk-status', {
      method: 'POST',
      body: statusReason == null ? { ids, status } : { ids, status, status_reason: statusReason },
    }),
  adminListCpNotes: (cpId) => request(`/admin/cp/${cpId}/notes`),
  adminAddCpNote: (cpId, text) =>
    request(`/admin/cp/${cpId}/notes`, { method: 'POST', body: { text } }),
  adminDeleteCpNote: (noteId) =>
    request(`/admin/cp/notes/${noteId}`, { method: 'DELETE' }),
  // Admin sends a counter offer; price is in LAKHS (converted server-side)
  adminSendCounterOffer: (submissionId, priceLakhs) =>
    request(`/admin/submissions/${submissionId}/counter-offer`, {
      method: 'POST', body: { price_lakhs: priceLakhs },
    }),
  // Forms-app integration — Schedule Visit
  adminListFieldExecs: () => request('/admin/field-execs'),
  // Pre-flight for Schedule Visit: lists units already in the properties DB
  // for the given society_name (case-insensitive). Used to warn the admin
  // before pushing the visit to the Forms app.
  adminListPropertiesBySociety: (societyName) =>
    request(`/admin/properties/by-society?society_name=${encodeURIComponent(societyName || '')}`),
  adminScheduleVisit: (submissionId, payload) =>
    request(`/admin/submissions/${submissionId}/schedule-visit`, {
      method: 'POST', body: payload,
    }),
  // Reschedule / reassign an existing visit. payload = { schedule_date,
  // schedule_time, field_exec_id? } — field_exec_id optional (reassign).
  adminRescheduleVisit: (submissionId, payload) =>
    request(`/admin/submissions/${submissionId}/reschedule-visit`, {
      method: 'POST', body: payload,
    }),
  // Cancel an existing visit → moves the submission to 'Visit Cancelled'.
  // payload = { reason? }.
  adminCancelVisit: (submissionId, payload = {}) =>
    request(`/admin/submissions/${submissionId}/cancel-visit`, {
      method: 'POST', body: payload,
    }),
  // Bulk variant: payload = { schedule_date, schedule_time, items: [{id, field_exec_id}, ...] }
  // Cap of 20 items per request enforced server-side.
  adminBulkScheduleVisit: (payload) =>
    request('/admin/submissions/bulk-schedule-visit', {
      method: 'POST', body: payload,
    }),

  // Add Inventory on Behalf of CP — RM/Manager/Admin only.
  // Search returns up to 20 CPs. If `city` is given, results are restricted
  // to that city AND the caller's personal CP scope is IGNORED — staff can
  // pick any active CP of the chosen city. Without `city`, falls back to
  // the caller's personal scope.
  adminCpSearch: (q, limit = 20, city = '') => {
    const params = { q, limit };
    if (city) params.city = city;
    const qs = new URLSearchParams(params).toString();
    return request(`/admin/cps?${qs}`);
  },
  // Admin-only: reassign a submission to a different CP. Returns the new CP's
  // { cp_id, cp_name, cp_code, cp_phone } so the caller can patch in place.
  adminChangeSubmissionCp: (submissionId, cpId) =>
    request(`/admin/submissions/${submissionId}/cp`, { method: 'PATCH', body: { cp_id: cpId } }),
  // Admin-only: mint a short-lived CP-scoped token for "View as CP". Returns { token }.
  adminImpersonateCp: (cpId) =>
    request(`/admin/impersonate-cp/${cpId}`, { method: 'POST' }),
  // payload mirrors createSubmission body, plus required `target_cp_id`.
  adminCreateSubmissionOnBehalf: (payload) =>
    request('/admin/submissions/on-behalf', {
      method: 'POST', body: payload,
    }),

  // Admin-only: bulk reassign multiple CPs to a different RM.
  // Body: { cp_ids: [int], target_rm_id: int }. Cap of 100 per request.
  // CHANGES THE CP'S PERMANENT RM (channel_partners.rm_id). All of those CPs'
  // listings move to the new RM going forward.
  adminBulkReassignRm: (payload) =>
    request('/admin/cps/bulk-reassign-rm', {
      method: 'POST', body: payload,
    }),

  // Admin-only: per-listing RM override (sets submissions.listing_rm_id).
  // Does NOT touch the CP's permanent rm_id. Use this when an admin wants
  // a specific listing handled by a different RM than the CP's normal one.
  // Body: { submission_ids: [int], target_rm_id: int|null }. null clears the override.
  adminBulkReassignListingRm: (payload) =>
    request('/admin/submissions/bulk-reassign-listing-rm', {
      method: 'POST', body: payload,
    }),
  // Single-listing RM override.
  // Body: { target_rm_id: int|null, update_society_mapping?: bool }
  // When updateSocietyMapping is true (and target_rm_id is not null), the
  // backend also writes society_rm_mappings so future submissions of this
  // listing's society route to the same RM.
  adminSetListingRm: (submissionId, targetRmId, { updateSocietyMapping = false } = {}) =>
    request(`/admin/submissions/${submissionId}/listing-rm`, {
      method: 'PATCH',
      body: {
        target_rm_id: targetRmId,
        update_society_mapping: !!updateSocietyMapping,
      },
    }),

  // Admin Panel — staff user management (admin only).
  adminListStaffUsers: () => request('/admin/staff-users'),
  // body: { name, phone, role: 'admin'|'rm'|'manager', email? }
  adminAddStaffUser: (payload) =>
    request('/admin/staff-users', { method: 'POST', body: payload }),
  // source: 'cp' | 'rm'.  fields: { role?, is_active? }
  adminPatchStaffUser: (source, id, fields) =>
    request(`/admin/staff-users/${source}/${id}`, { method: 'PATCH', body: fields }),
  adminForceLogoutUser: (source, id) =>
    request(`/admin/staff-users/${source}/${id}/force-logout`, { method: 'POST' }),
  adminForceLogoutAll: () =>
    request('/admin/staff-users/force-logout-all', { method: 'POST' }),


  // Activity Log — admin-only feed of all mutations across the dashboard.
  // Filters: { action, category, actor_email, actor_name, search, date_from, date_to, page, page_size }
  adminListActivityLog: (filters = {}) =>
    request(`/admin/activity-log${buildQuery(filters)}`),
  // Distinct values for the filter dropdowns. Computed over the whole table,
  // not the current filter set (same anti-narrowing rule as the facet dropdowns).
  adminListActivityLogFacets: () => request('/admin/activity-log/facets'),

  // Saved filter presets for the Submissions board — one document per user,
  // read and written whole (see routes/filter_presets.py for why).
  getFilterPresets: () => request('/presets'),
  // resetCacheOnWrite:false — a preset is the caller's own UI preference and
  // mutates nothing the board reads, so it must not wipe the submissions cache.
  saveFilterPresets: (doc) => request('/presets', { method: 'PUT', body: doc, resetCacheOnWrite: false }),

  /* CHAT REMOVED 2026-10-08 — /api/comet is no longer mounted (backend/_disabled/chat/).
  // Chat (CometChat) — backend provisions the CometChat user, mints login
  // tokens, and proxies/logs sends. Paths mount under /api/comet.
  // Provisioning POSTs — they don't mutate any cached read, so they must NOT
  // wipe the GET cache (they fire on every chat mount / detail open).
  getCometAuthToken: () => request('/comet/auth-token', { method: 'POST', resetCacheOnWrite: false }),
  cometEnsureCpUser: (cpId) => request('/comet/ensure-user', { method: 'POST', body: { cp_id: cpId }, resetCacheOnWrite: false }),
  cometBroadcast: (payload) => request('/comet/broadcast', { method: 'POST', body: payload }),
  cometRequestChat: () => request('/comet/request-chat', { method: 'POST' }),
  cometSend: ({ cp_id = null, text }) => request('/comet/send', { method: 'POST', body: { cp_id, text } }),
  cometHistory: (cpId) => request(`/comet/history?cp_id=${cpId}`),
  cometListRequests: () => request('/comet/requests'),
  cometAccessStatus: (cpIds) => request(`/comet/access?cp_ids=${cpIds.join(',')}`),
  cometEnableCp: (cpId) => request('/comet/enable', { method: 'POST', body: { cp_id: cpId } }),
  cometDisableCp: (cpId) => request('/comet/disable', { method: 'POST', body: { cp_id: cpId } }),
  */

  // Health
  health: () => request('/health', { auth: false }),
  // Update gate — returns { force_reload_after }. Public; polled by versionGuard.
  version: () => request('/version', { auth: false }),

  // Cache controls: invalidate(prefix) drops matching cached GETs (for changes
  // caught by polling, not your own writes); resetCache() wipes all (auth
  // change). Your own writes already clear the cache automatically.
  invalidate: (prefix) => invalidateCache(prefix),
  resetCache,
};

/**
 * CSV export needs the browser to follow a blob download, so it builds its own
 * fetch instead of going through request(). Through the shared core's download:
 * our Bearer token, our 401 rule (CP: its cookie, its forced logout).
 */
export async function downloadAdminCsv(filters = {}) {
  const qs = buildQuery(filters);
  let res;
  try {
    res = await cp.download(`${API_BASE}/admin/submissions.csv${qs}`, { raw: true });
  } catch (e) {
    if (e.status == null) throw e;   // no answer at all, as CP's fetch
    throw new ApiError(e.status, { error: 'Failed to export CSV' });
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);

  // Extract filename from Content-Disposition header, fallback to default
  let filename = 'submissions.csv';
  const disp = res.headers.get('Content-Disposition') || '';
  const match = disp.match(/filename="([^"]+)"/);
  if (match) filename = match[1];

  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

/**
 * cloudinary.js's upload (its XMLHttpRequest, for progress) goes out through the shared core: opened to /api/cp/... with our
 * Bearer token and our 401 rule (CP: its cookie, plus getToken()'s header in a "View as CP" tab).
 */
export function openUpload(xhr, path) {
  cp.openXhr(xhr, 'POST', path);
}
