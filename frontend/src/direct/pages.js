// Shell, not a copy: the Direct Inventory section, one row per in-app path, in sidebar order. Read by ../App.jsx (routes,
// lazy screens), ../components/Layout.jsx (sidebar + topbar titles) and ../../scripts/check-copy.mjs direct (kept screens,
// Direct's route names). Who may open a page is the server's: `page` = its key in backend/services/access.py PAGES.
//   path   in-app path (Direct's own path under /direct; Direct's '/' = '/direct')
//   page   access key                   title  topbar title (Direct's TITLES)
//   load   the screen, a copy in ./pages (rows without one redirect: `to`)
//   nav    sidebar entry: label, icon (a name in components/icons.jsx), end (match the path exactly),
//          mirror (icon flipped, as Direct drew the Call Log's), unless (hidden when this page key can be opened too)
export const DIRECT_PAGES = [
  { path: '/direct', page: 'direct_home', title: 'Home', load: () => import('./pages/Home.jsx'), nav: { label: 'Home', icon: 'IconHome', end: true } },
  { path: '/direct/leads', page: 'direct_leads', title: 'Leads', load: () => import('./pages/Leads.jsx'), nav: { label: 'Leads', icon: 'IconLeads' } },
  { path: '/direct/qualified-leads', page: 'direct_qualified', title: 'Qualified Leads', load: () => import('./pages/QualifiedLeads.jsx'),
    nav: { label: 'Qualified Leads', icon: 'IconQualified' } },
  { path: '/direct/follow-ups', page: 'direct_follow_ups', title: 'Follow Ups', load: () => import('./pages/FollowUps.jsx'),
    nav: { label: 'Follow Ups', icon: 'IconFollowUp' } },
  { path: '/direct/visit-scheduled', page: 'direct_visits', title: 'Visit Status', load: () => import('./pages/VisitScheduled.jsx'),
    nav: { label: 'Visit Status', icon: 'IconVisit' } },
  { path: '/direct/pipeline', page: 'direct_pipeline', title: 'Supply Closure Tracker', load: () => import('./pages/SupplyClosureTracker.jsx'),
    nav: { label: 'Supply Closure Tracker', icon: 'IconPipeline' } },
  { path: '/direct/post-token', to: '/direct/pipeline', title: 'Post Token' },   // Direct's old link
  { path: '/direct/rejected', page: 'direct_rejected', title: 'Rejected', load: () => import('./pages/Rejected.jsx'),
    nav: { label: 'Rejected', icon: 'IconRejected' } },
  { path: '/direct/call-log', page: 'direct_call_log', title: 'Call Log', load: () => import('./pages/CallLog.jsx'),
    nav: { label: 'Call Log', icon: 'IconTicket', mirror: true } },
  // Managers and admins get the team report, everyone else their own.
  { path: '/direct/report', page: 'direct_report', title: 'Report', load: () => import('./pages/Report.jsx'), nav: { label: 'Report', icon: 'IconReport' } },
  { path: '/direct/my-report', page: 'direct_my_report', title: 'My Report', load: () => import('./pages/ReportDetail.jsx'),
    nav: { label: 'My Report', icon: 'IconReport', unless: 'direct_report' } },
  { path: '/direct/report/detail', page: 'direct_my_report', title: 'Report', load: () => import('./pages/ReportDetail.jsx') },
  { path: '/direct/track-tasks', page: 'direct_track_tasks', title: 'Track Tasks', load: () => import('./pages/TrackTasks.jsx'),
    nav: { label: 'Track Tasks', icon: 'IconTasks' } },
  // Direct's own Users without the accounts (user, 28 Dec; adding someone, phone, role and active stay in Direct's app): areas, clashing
  // societies and reassigning, i.e. who gets which leads. "Users" in this tab is the page for every app (../pages/Users.jsx, at /direct/users).
  { path: '/direct/lead-areas', page: 'direct_users', title: 'Lead areas', load: () => import('./pages/Users.jsx'), nav: { label: 'Lead areas', icon: 'IconUsers' } },
  { path: '/direct/ai-calls', page: 'direct_ai_calls', title: 'AI Calls', load: () => import('./pages/AiCalls.jsx'), nav: { label: 'AI Calls', icon: 'IconPhone' } },
  { path: '/direct/profile', page: 'direct_profile', title: 'My Profile', load: () => import('./pages/MyProfile.jsx'), nav: { label: 'My Profile', icon: 'IconUser' } },
];

// The topbar title for an in-app path under /direct: its row's, else the row of its first segment's (as Direct keyed TITLES).
export function directTitle(pathname) {
  const row = DIRECT_PAGES.find((p) => p.path === pathname)
    || DIRECT_PAGES.find((p) => p.path === `/direct/${pathname.split('/')[2] || ''}`.replace(/\/$/, ''));
  return row ? row.title : 'Direct Inventory';
}
