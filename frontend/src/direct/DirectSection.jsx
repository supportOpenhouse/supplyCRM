// Parent route of every /direct/* page: provides Direct's signed-in user and stays mounted between them,
// so anything here lives as long as it did in Direct's Layout.
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Outlet, useLocation } from 'react-router-dom';
import PageState from '../components/PageState.jsx';
import { useAuth as useAppAuth } from '../contexts/AuthContext.jsx';
import { AuthProvider, useAuth } from './contexts/AuthContext.jsx';
import NotificationBell from './components/NotificationBell.jsx';
import IncomingCallBell from './components/IncomingCallBell.jsx';
import CpScanButton from './components/CpScanButton.jsx';
import ReassignLeadsButton from './components/ReassignLeadsButton.jsx';
import AddInventoryButton from './components/AddInventoryButton.jsx';

function Screens() {
  const { user, error } = useAuth();
  const { pathname } = useLocation();
  // Our Layout's topbar anchors: #topbar-actions sits before #topbar-slot, #topbar-bells after it (as in Direct's topbar).
  const [slots, setSlots] = useState(null);
  useEffect(() => {
    setSlots({ actions: document.getElementById('topbar-actions'), bells: document.getElementById('topbar-bells') });
  }, []);
  // Copied screens expect a user, so none is drawn before there is one.
  if (!user) return <PageState error={error} />;
  // Direct's Layout keyed its topbar buttons on the first path segment; here it is the one after /direct.
  const seg = pathname.split('/')[2] || '';
  const isAdmin = user.role === 'admin';
  return (
    <>
      {slots?.actions && createPortal(
        <>
          {seg === 'leads' && <CpScanButton />}
          {(seg === 'qualified-leads' || seg === 'follow-ups') && <AddInventoryButton defaultStage="follow_up" />}
          {seg === 'lead-areas' && isAdmin && <ReassignLeadsButton />}
        </>,
        slots.actions,
      )}
      {slots?.bells && createPortal(
        <>
          <IncomingCallBell />
          <NotificationBell role={user?.role} />
        </>,
        slots.bells,
      )}
      <div key={pathname} className="page-anim page-none"><Outlet /></div>
    </>
  );
}

export default function DirectSection() {
  const { user } = useAppAuth();
  // No Direct page at all: don't ask Direct who this is (403), let each route's own guard redirect.
  if (!user.pages.some((p) => p.startsWith('direct_'))) return <Outlet />;
  return <AuthProvider><Screens /></AuthProvider>;
}
