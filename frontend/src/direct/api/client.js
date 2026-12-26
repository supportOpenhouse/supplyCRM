// Shell, not a copy: the `api` Direct's copied screens import, as an instance of this app's one client
// (../../api/client.js), so both share the sign-in token (and its expiry, and adopting a newer `scrm_token`
// from another tab), the "Saving…" counter and the GET cache. Set up as Direct's src/api/client.js (5ac2347) was:
//  - every '/api/...' path is sent to '/api/direct/...' (callers, cache and TTL rules keep Direct's paths);
//  - Direct's TTL rules, without its three ticket rules (no tickets here);
//  - no loading veil: Direct's screens show their own loaders;
//  - no automatic 'Saved' toast when the answer has switched_off: true (a job route that is off until swap day;
//    the screen shows its own message).
// Differences from Direct's own client that come with the shared core: a non-JSON answer (the host's error page)
// gives a readable error, and a 401 on a download signs out like any other 401.
import { createApi } from '../../api/client.js';

// Path-prefix → TTL in seconds. First match wins (most specific first).
// Caching is safe even for live data: any write (post/put/patch/delete) wipes
// the whole cache, so a cached page only ever survives until the
// next mutation or its TTL — whichever comes first. The inventory-list and
// home-summary rules below are what make navigating BACK to a board instant
// (the table is served from cache instead of refetched).
// Every API caches for 10 min; the Home summary for 5 min.
const TTL_RULES = [
  ['/api/home/summary', 300],       // Home cards — 5 min
  ['/api/users/master-areas', 600],
  ['/api/inventory/societies', 600],
  ['/api/inventory/counts', 600],
  ['/api/inventory/notifications', 600],
  ['/api/inventory?', 600],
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

export const api = createApi({
  url: (path) => path.replace(/^\/api\//, '/api/direct/'),
  ttlFor,
  veil: false,
  quietWhen: (data) => Boolean(data?.switched_off),
});
