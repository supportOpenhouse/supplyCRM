import { useAuth } from '../contexts/AuthContext.jsx';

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
      {!['admin', 'manager'].includes(user?.role) && (
        <p className="muted" style={{ marginTop: 16 }}>Analytics is open to leadership (admins and managers) only.</p>
      )}
      <p className="muted" style={{ marginTop: 16 }}>Theme toggle and logout are in the top bar.</p>
    </div>
  );
}
