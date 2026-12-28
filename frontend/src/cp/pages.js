// Shell, not a copy: the CP Inventory section, one row per in-app path, in sidebar order. Read by ../App.jsx (routes, lazy
// screens), ../components/Layout.jsx (sidebar + topbar titles) and ../../scripts/check-copy.mjs (kept screens, CP's route
// names). Who may open a page is the server's: `page` = its key in backend/services/access.py PAGES (cp_ keys need a CP staff
// row; an admin of ours without one looks only). Same columns as ../direct/pages.js:
//   path   in-app path (CP's own path under /cp)     page  access key     title  topbar title (CP's TITLES)
//   load   the screen, a copy in ./pages
//   nav    sidebar entry: label, icon (a name in ./components/icons.jsx, CP's, as CP's Layout drew it)
export const CP_PAGES = [
  { path: '/cp/submissions', page: 'cp_submissions', title: 'Submissions', load: () => import('./pages/Submissions.jsx'),
    nav: { label: 'Submissions', icon: 'IconBoard' } },
];

// CP's PublicIdRoute: a bare public_id link (/cp/OHLGHC0009) opens that submission's popup on Submissions. public_id is
// OHL + city letter(s) + C + digits. Anything else goes to Submissions (CP sent it to its Home, which isn't copied).
const PUBLIC_ID_RE = /^OHL[A-Z]{1,2}C\d+$/i;
export const CP_PUBLIC_ID = {
  path: '/cp/:publicId',
  page: 'cp_submissions',
  to: (publicId) => (PUBLIC_ID_RE.test(publicId || '') ? `/cp/submissions?open=${encodeURIComponent(publicId.toUpperCase())}` : '/cp/submissions'),
};

// The topbar title for an in-app path under /cp (CP's TITLES, its fallback 'CP Inventory').
export function cpTitle(pathname) {
  const row = CP_PAGES.find((p) => p.path === pathname);
  return row ? row.title : 'CP Inventory';
}
