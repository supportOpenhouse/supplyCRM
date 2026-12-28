import { TITLES } from '../components/Layout.jsx';
import { canOpen, useAuth } from '../contexts/AuthContext.jsx';

const LEVEL = { read: 'Read', full: 'Full' };

// What they may open, one line per sidebar entry, with their own level there. The screens of a copied app share one level
// (backend/services/access.py SETTINGS). Home is open to everyone and has nothing to change: no level.
function Access({ user }) {
  const app = (prefix) => user.pages.find((p) => p.startsWith(prefix));
  const pages = [...Object.entries(TITLES).map(([seg, title]) => [seg.replaceAll('-', '_'), title]), [app('cp_'), 'CP Inventory'], [app('direct_'), 'Direct Inventory']];
  return (
    <div style={{ marginTop: 16 }}>
      <div className="field-lbl">Access</div>
      {pages.filter(([page]) => canOpen(user, page)).map(([page, title]) => (
        <div key={title} className="field-val">{[title, page !== 'home' && LEVEL[user.access?.[page]]].filter(Boolean).join(': ')}</div>
      ))}
    </div>
  );
}

// ponytail: identity only; Direct's coverage map comes back when RM modules are ported.
export default function Profile() {
  const { user } = useAuth();
  return (
    <div className="card-block">
      <h3>{user?.name || user?.email}</h3>
      <div className="field-grid-2">
        <div><div className="field-lbl">Email</div><div className="field-val">{user?.email}</div></div>
        <div><div className="field-lbl">Role</div><div className="field-val">{user?.role}</div></div>
        <div><div className="field-lbl">Cities</div><div className="field-val">{(user?.cities || []).join(', ') || '—'}</div></div>
      </div>
      <Access user={user} />
      <p className="muted" style={{ marginTop: 16 }}>Theme toggle and logout are in the top bar.</p>
    </div>
  );
}
