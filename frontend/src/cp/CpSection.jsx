// Parent route of every /cp/* page: provides CP's signed-in staff user and the `.cp-scope` wrapper that CP's styles (./cp.css,
// made by scripts/build-cp-css.mjs) are scoped to, so they can't change our pages. It stays mounted between CP pages, and also
// carries what CP's Layout gave the screens: its Toast and the topbar's Add Inventory button on Submissions.
// The button sits outside the page, in our topbar, so it gets its own .cp-scope wrapper (./cp-shell.css), as CP's portalled
// elements do.
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Outlet, useLocation } from 'react-router-dom';
import PageState from '../components/PageState.jsx';
import { useAuth as useAppAuth } from '../contexts/AuthContext.jsx';
import { AuthProvider, useAuth } from './contexts/AuthContext.jsx';
import Toast from './components/Toast.jsx';
import { IconPlus } from './components/icons.jsx';
import './cp.css';
import './cp-shell.css';

function Screens() {
  const { user, error } = useAuth();
  const { pathname } = useLocation();
  // Our Layout's #topbar-slot sits after #topbar-actions (where Submissions portals Select / CSV), as in CP's topbar.
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);
  // Copied screens expect a user, so none is drawn before there is one.
  if (!user) return <PageState error={error} />;
  // CP's Layout: admin / manager / rm can act (Add Inventory on behalf of a CP); a viewer can't.
  const canAct = user.role === 'admin' || user.role === 'manager' || user.role === 'rm';
  return (
    <div className="cp-scope">
      {slot && pathname === '/cp/submissions' && canAct && createPortal(
        <div className="cp-scope cp-portal">
          <button
            type="button"
            className="btn-primary"
            onClick={() => window.dispatchEvent(new Event('submissions:add-inventory'))}
          >
            <IconPlus size={15} /> Add Inventory
          </button>
        </div>,
        slot,
      )}
      <div key={pathname} className="page-anim page-none"><Outlet /></div>
      <Toast />
    </div>
  );
}

export default function CpSection() {
  const { user } = useAppAuth();
  // No CP page at all: don't ask CP who this is (403), let each route's own guard redirect.
  if (!user.pages.some((p) => p.startsWith('cp_'))) return <Outlet />;
  return <AuthProvider><Screens /></AuthProvider>;
}
