// The Supply Forms section (Phase 4), one row per page, in sidebar order. Read by ../App.jsx (routes: path and path/:uid) and
// ../components/Layout.jsx (sidebar + titles). Who may open a page is the server's: `page` = its key in backend/services/access.py FORMS.
// The numbers are Forms' own: staff call them "Form 3". 4, 6, 7 and 8 were closed there (Transaction Management does their work).
export const FORMS_PAGES = [
  { path: '/forms/visit', page: 'forms_visit', title: '2. Visit Form (Audit)', icon: 'IconVisit', load: () => import('./pages/Visit.jsx') },
  { path: '/forms/token-request', page: 'forms_token_request', title: '3. Token Request', icon: 'IconToken', load: () => import('./pages/TokenRequest.jsx') },
  { path: '/forms/co-owner', page: 'forms_co_owner', title: '5. Co-owner & Loan', icon: 'IconUsers', load: () => import('./pages/CoOwner.jsx') },
  { path: '/forms/key-handover', page: 'forms_final', title: '9. Key Handover', icon: 'IconHome', load: () => import('./pages/KeyHandover.jsx') },
  { path: '/forms/my-properties', page: 'forms_my_properties', title: 'My Properties', icon: 'IconTasks', load: () => import('./pages/MyProperties.jsx') },
  { path: '/forms/admin', page: 'forms_admin', title: 'Admin panel', icon: 'IconEdit', load: () => import('./pages/Admin.jsx') },
];
export const formsTitle = (pathname) => FORMS_PAGES.find((p) => pathname === p.path || pathname.startsWith(`${p.path}/`))?.title || 'Supply Forms';
