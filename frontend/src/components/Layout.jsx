import { useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext.jsx';
import { useTheme } from '../contexts/ThemeContext.jsx';
import BusyOverlay from './BusyOverlay.jsx';
import LoadingVeil from './LoadingVeil.jsx';
import { isFestive } from '../utils/festive.js';
import { IconHome, IconPipeline, IconVisit, IconQualified, IconToken, IconUsers, IconTicketTag, IconTasks, IconMoney, IconReport, IconSun, IconMoon, IconMenu, IconLogout, IconChevron, IconPhone } from './icons.jsx';

// Modules ported from Direct / CP portals get a nav entry + TITLES key here.
const TITLES = { home: 'Home', pipeline: 'Pipeline', units: 'Units', visits: 'Visits', 'price-checks': 'Price checks', 'match-review': 'Match review', approvals: 'Approvals', payouts: 'CP payouts', partners: 'Channel partners', performance: 'Performance', analytics: 'Analytics', profile: 'My Profile' };

function initials(name, email) {
  const s = (name || (email || '').split('@')[0] || '').trim();
  const parts = s.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return s.slice(0, 2).toUpperCase() || '?';
}

// Plain fade on route change (Direct's slide-by-hierarchy returns with more pages).
function AnimatedOutlet() {
  const location = useLocation();
  return (
    <div key={location.pathname} className="page-anim page-none">
      <Outlet />
    </div>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const nav = useNavigate();
  const loc = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('scrm_sidebar_collapsed') === '1');
  const seg = loc.pathname.split('/')[1] || '';
  const title = TITLES[seg] || 'Supply CRM';

  function toggleCollapse() {
    setCollapsed((c) => { const n = !c; localStorage.setItem('scrm_sidebar_collapsed', n ? '1' : '0'); return n; });
  }

  const navItem = ({ to, label, Icon }) => (
    <NavLink key={to} to={to}
      className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
      onClick={() => setMobileOpen(false)} title={collapsed ? label : undefined}>
      <span className="nav-ic"><Icon /></span>
      <span className="nav-label">{label}</span>
    </NavLink>
  );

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
          <div className="sidebar-section-label">Work</div>
          {navItem({ to: '/home', label: 'Home', Icon: IconHome })}
          {navItem({ to: '/pipeline', label: 'Pipeline', Icon: IconPipeline })}
          {navItem({ to: '/units', label: 'Units', Icon: IconTicketTag })}
          {navItem({ to: '/visits', label: 'Visits', Icon: IconVisit })}
          {navItem({ to: '/price-checks', label: 'Price checks', Icon: IconPhone })}
          {navItem({ to: '/match-review', label: 'Match review', Icon: IconQualified })}
          <div className="sidebar-section-label">Close</div>
          {navItem({ to: '/approvals', label: 'Approvals', Icon: IconToken })}
          {navItem({ to: '/payouts', label: 'CP payouts', Icon: IconMoney })}
          <div className="sidebar-section-label">Insights</div>
          {navItem({ to: '/performance', label: 'Performance', Icon: IconTasks })}
          {navItem({ to: '/partners', label: 'Channel partners', Icon: IconUsers })}
          {navItem({ to: '/analytics', label: 'Analytics', Icon: IconReport })}
        </nav>

        <div className="sidebar-foot">
          <button type="button" className="sidebar-user" onClick={() => { nav('/profile'); setMobileOpen(false); }} title="My profile">
            <span className="avatar">{initials(user?.name, user?.email)}</span>
            <div className="su-text">
              <div className="su-name">{user?.name || user?.email}</div>
              <div className="su-role">{user?.role}</div>
            </div>
          </button>
        </div>
      </aside>

      {mobileOpen && <div className="modal-backdrop" style={{ zIndex: 400 }} onClick={() => setMobileOpen(false)} />}
      <div className="main-col">
        <header className="topbar">
          <button className="icon-btn topbar-menu" onClick={() => setMobileOpen(true)} aria-label="Menu"><IconMenu /></button>
          <h1>{title}{isFestive() && <img className="festive-diya" src="/festive/diya.png" alt="" aria-hidden="true" />}</h1>
          <div className="topbar-spacer" />
          {/* Portal target for page-owned topbar actions (Analytics' view toggle). */}
          <div id="topbar-slot" className="topbar-slot" />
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
    </div>
  );
}
