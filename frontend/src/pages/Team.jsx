import { useEffect, useState } from 'react';
import { api } from '../api/client.js';
import PageState from '../components/PageState.jsx';

export default function Team() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [pick, setPick] = useState({});
  const [busy, setBusy] = useState(false);

  const load = () => api.get('/api/team', { fresh: true }).then((d) => { setData(d); setError(null); }).catch((e) => setError(e.data?.error || e.message));
  useEffect(() => { load(); }, []);

  async function change(managerEmail, employee, action) {
    setBusy(true);
    try { await api.patch('/api/team', { managerEmail, employee, action }, { toast: action === 'add' ? 'Added to team' : 'Removed from team' }); await load(); setPick((p) => ({ ...p, [managerEmail]: '' })); }
    catch { /* the client has already shown the error */ } finally { setBusy(false); }
  }

  if (!data) return <PageState error={error} label="Loading team" />;
  if (!data.managers.length) return <div className="card-block"><div className="empty-state">No managers.</div></div>;
  return (
    <>
      {error && <div className="banner">{error}</div>}
      {data.managers.map((m) => (
        <div className="card-block" key={m.email}>
          <h3>{m.name} <span className="muted">{m.email}</span></h3>
          <div className="lc-meta">
            {m.employees.length ? m.employees.map((n) => (
              <span className="chip" key={n}>{n} <button type="button" className="btn-link" disabled={busy} aria-label={`Remove ${n}`} onClick={() => change(m.email, n, 'remove')}>×</button></span>
            )) : <span className="muted">No one on this team.</span>}
          </div>
          <div className="tm-add">
            <select aria-label={`Add to ${m.name}'s team`} value={pick[m.email] || ''} onChange={(e) => setPick({ ...pick, [m.email]: e.target.value })}>
              <option value="">Add a person…</option>
              {data.candidates.filter((c) => !m.employees.some((n) => n.toLowerCase() === c.toLowerCase())).map((c) => <option key={c}>{c}</option>)}
            </select>
            <button type="button" className="btn-primary" disabled={busy || !pick[m.email]} onClick={() => change(m.email, pick[m.email], 'add')}>Add</button>
          </div>
        </div>
      ))}
    </>
  );
}
