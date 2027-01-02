import { useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { canOpen, useAuth } from '../contexts/AuthContext.jsx';
import { useTheme } from '../contexts/ThemeContext.jsx';
import BusyOverlay from './BusyOverlay.jsx';
import ViewAs from './ViewAs.jsx';
import { setViewAs, viewingAs } from '../api/client.js';
import LoadingVeil from './LoadingVeil.jsx';
import { isFestive } from '../utils/festive.js';
import { IconHome, IconLeads, IconVisit, IconQualified, IconToken, IconUsers, IconTicketTag, IconTasks, IconMoney, IconReport, IconSun, IconMoon, IconMenu, IconLogout, IconChevron, IconPhone, IconLogs, IconUser } from './icons.jsx';
import * as Icons from './icons.jsx';
import { DIRECT_PAGES, directTitle } from '../direct/pages.js';
import { CP_PAGES, cpTitle } from '../cp/pages.js';
import { FORMS_PAGES, formsTitle } from '../forms/pages.js';
import * as CpIcons from '../cp/components/icons.jsx';

// Modules ported from Direct / CP portals get a nav entry + TITLES key here. Also read by pages/Profile.jsx.
export const TITLES = { home: 'Home', units: 'Closure dashboard', leads: 'Leads', visits: 'Visits', 'price-checks': 'Price checks', 'match-review': 'Match review', approvals: 'Approvals', payouts: 'CP payouts', partners: 'Channel partners', performance: 'Performance', analytics: 'Analytics', logs: 'Logs', users: 'Users', profile: 'My Profile' };
// Pages that cover every app: in the main sidebar, and in the Direct, CP and Forms tabs too, under that tab's address (/direct/logs, /cp/users),
// so its sidebar stays. Routes: App.jsx.
const SHARED = [{ to: '/logs', page: 'logs', label: 'Logs', Icon: IconLogs }, { to: '/users', page: 'users', label: 'Users', Icon: IconUser }];
// The Direct Inventory section's sidebar entries (direct/pages.js). `mirror`: Direct flips its chat-bubble icon for the Call Log.
const DIRECT_NAV = DIRECT_PAGES.filter((p) => p.nav).map(({ path, page, nav }) => {
  const Icon = Icons[nav.icon];
  return { to: path, page, label: nav.label, end: nav.end, unless: nav.unless,
    Icon: nav.mirror ? () => <span style={{ display: 'inline-flex', transform: 'scaleX(-1)' }}><Icon /></span> : Icon };
});
// The CP Inventory section's sidebar entries (cp/pages.js), with CP's own icons.
const CP_NAV = CP_PAGES.filter((p) => p.nav).map(({ path, page, nav }) => ({ to: path, page, label: nav.label, Icon: CpIcons[nav.icon] }));
// The Supply Forms section's sidebar entries (forms/pages.js).
const FORMS_NAV = FORMS_PAGES.map(({ path, page, title, icon }) => ({ to: path, page, label: title, Icon: Icons[icon] }));

function initials(name, email) {
  const s = (name || (email || '').split('@')[0] || '').trim();
  const parts = s.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return s.slice(0, 2).toUpperCase() || '?';
}

// Plain fade on route change (Direct's slide-by-hierarchy returns with more pages).
function AnimatedOutlet() {
  const location = useLocation();
  // Direct's and CP's screens fade inside DirectSection / CpSection, which must stay mounted from one of their screens to the next.
  if (/^\/(direct|cp)(\/|$)/.test(location.pathname)) return <Outlet />;
  return (
    <div key={location.pathname} className="page-anim page-none">
      <Outlet />
    </div>
  );
}

export default function Layout() {
  const [picking, setPicking] = useState(false);
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const nav = useNavigate();
  const loc = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('scrm_sidebar_collapsed') === '1');
  const seg = loc.pathname.split('/')[1] || '';
  const shared = SHARED.find((i) => loc.pathname === `/${seg}${i.to}`);      // a shared page shown in another app's tab
  const title = shared ? shared.label : seg === 'direct' ? directTitle(loc.pathname) : seg === 'cp' ? cpTitle(loc.pathname) : seg === 'forms' ? formsTitle(loc.pathname) : TITLES[seg] || 'Supply CRM';

  function toggleCollapse() {
    setCollapsed((c) => { const n = !c; localStorage.setItem('scrm_sidebar_collapsed', n ? '1' : '0'); return n; });
  }

  const navItem = ({ to, label, Icon, end }) => (
    <NavLink key={to} to={to} end={end}
      className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
      onClick={() => setMobileOpen(false)} title={collapsed ? label : undefined}>
      <span className="nav-ic"><Icon /></span>
      <span className="nav-label">{label}</span>
    </NavLink>
  );

  // `page` = the access key (backend/services/access.py). Pages the person may not open are left out, and so is a heading with none left.
  // `unless`: left out when the person may open that page too.
  const section = (label, items) => {
    const shown = items.filter((i) => canOpen(user, i.page) && !(i.unless && canOpen(user, i.unless)));
    return shown.length > 0 && (
      <>
        <div className="sidebar-section-label">{label}</div>
        {shown.map(navItem)}
      </>
    );
  };

  // Inventory: one entry per copied app, opening it in its own tab (only that app's pages in its sidebar, like the old apps),
  // at the first of its pages the person may open; left out when there is none. A super admin's "view as" goes along (?view_as).
  const firstOpen = (items) => items.find((i) => canOpen(user, i.page) && !(i.unless && canOpen(user, i.unless)));
  const appTab = (label, items, Icon) => {
    const first = firstOpen(items);
    const v = viewingAs();
    return first && (
      <a key={label} href={first.to + (v ? `?view_as=${encodeURIComponent(v)}` : '')} target="_blank" rel="noopener" className="nav-item"
        title={collapsed ? label : undefined}>
        <span className="nav-ic"><Icon /></span>
        <span className="nav-label">{label}</span>
      </a>
    );
  };
  const apps = [appTab('CP Inventory', CP_NAV, CpIcons.IconBoard), appTab('Direct Inventory', DIRECT_NAV, IconHome), appTab('Supply Forms', FORMS_NAV, IconTasks)].filter(Boolean);

  return (
    <div className={`app-shell ${collapsed ? 'collapsed' : ''}`}>
      <aside className={`sidebar ${mobileOpen ? 'open' : ''}`}>
        <div className="sidebar-brand">
          <img className="brand-mark" src="/openhouse-logo.png" alt="Openhouse" />
          <div className="brand-logo">
            <img src="/oh_full_logo.png" alt="Openhouse" />
            <span>Supply CRM</span>
          </div>
        </div>

        <button className="sidebar-collapse-btn" onClick={toggleCollapse} title={collapsed ? 'Expand' : 'Collapse'} aria-label="Toggle sidebar">
          <span className="scb-chev"><IconChevron size={16} /></span>
          <span className="scb-label">Collapse</span>
        </button>

        <nav className="sidebar-nav">
          {seg === 'direct' ? section('Direct Inventory', DIRECT_NAV) : seg === 'cp' ? section('CP Inventory', CP_NAV) : seg === 'forms' ? section('Supply Forms', FORMS_NAV) : (<>
          {section('Work', [
            { to: '/home', page: 'home', label: 'Home', Icon: IconHome },
            { to: '/leads', page: 'leads', label: 'Leads', Icon: IconLeads },
            { to: '/units', page: 'units', label: 'Closure dashboard', Icon: IconTicketTag },
            { to: '/visits', page: 'visits', label: 'Visits', Icon: IconVisit },
            { to: '/price-checks', page: 'price_checks', label: 'Price checks', Icon: IconPhone },
            { to: '/match-review', page: 'match_review', label: 'Match review', Icon: IconQualified },
          ])}
          {section('Close', [
            { to: '/approvals', page: 'approvals', label: 'Approvals', Icon: IconToken },
            { to: '/payouts', page: 'payouts', label: 'CP payouts', Icon: IconMoney },
          ])}
          {section('Insights', [
            { to: '/performance', page: 'performance', label: 'Performance', Icon: IconTasks },
            { to: '/partners', page: 'partners', label: 'Channel partners', Icon: IconUsers },
            { to: '/analytics', page: 'analytics', label: 'Analytics', Icon: IconReport },
            ...SHARED,
          ])}
          {apps.length > 0 && (<><div className="sidebar-section-label">Inventory</div>{apps}</>)}
          </>)}
          {(seg === 'direct' || seg === 'cp' || seg === 'forms') && section('All apps', SHARED.map((i) => ({ ...i, to: `/${seg}${i.to}` })))}
        </nav>

        <div className="sidebar-foot">
          <button type="button" className="sidebar-user" onClick={() => { nav('/profile'); setMobileOpen(false); }} title="My profile">
            <span className="avatar">{initials(user?.name, user?.email)}</span>
            <div className="su-text">
              <div className="su-name">{user?.name || user?.email}</div>
              <div className="su-role">{user?.super_admin && !user.viewing_as ? 'super admin' : user?.role}</div>
            </div>
          </button>
          {user?.super_admin && <button type="button" className="icon-btn" onClick={() => setPicking(true)} title="View as someone else" aria-label="View as"><IconUser /></button>}
        </div>
      </aside>

      {mobileOpen && <div className="modal-backdrop" style={{ zIndex: 400 }} onClick={() => setMobileOpen(false)} />}
      <div className="main-col">
        {user?.viewing_as && (
          <div className="banner view-as-bar">
            Viewing as {user.name} ({user.email}): read only
            <button type="button" className="btn-link" onClick={() => setViewAs('')}>Back to me</button>
          </div>
        )}
        <header className="topbar">
          <button className="icon-btn topbar-menu" onClick={() => setMobileOpen(true)} aria-label="Menu"><IconMenu /></button>
          <h1>{title}{isFestive() && <img className="festive-diya" src="/festive/diya.png" alt="" aria-hidden="true" />}</h1>
          <div className="topbar-spacer" />
          {/* Portal target for Direct's topbar buttons (direct/DirectSection.jsx), before the page's own actions as in Direct; CP's Submissions puts Select / CSV here, as in CP. */}
          <div id="topbar-actions" className="topbar-slot" />
          {/* Portal target for page-owned topbar actions (Analytics' view toggle, CP's Add Inventory from cp/CpSection.jsx). */}
          <div id="topbar-slot" className="topbar-slot" />
          {/* Portal target for Direct's two bells (direct/DirectSection.jsx), after the page's own actions as in Direct. */}
          <div id="topbar-bells" className="topbar-slot" />
          {seg === 'profile' && (
            <>
              <button className="icon-btn" onClick={toggle} aria-label="Toggle theme" title={theme === 'dark' ? 'Switch to light' : 'Switch to dark'}>
                {theme === 'dark' ? <IconSun /> : <IconMoon />}
              </button>
              <button className="icon-btn" onClick={logout} aria-label="Logout" title="Logout"><IconLogout /></button>
            </>
          )}
        </header>
        <main className="main"><AnimatedOutlet /></main>
        <LoadingVeil />
      </div>
      <BusyOverlay />
      {picking && <ViewAs onClose={() => setPicking(false)} />}
    </div>
  );
}
