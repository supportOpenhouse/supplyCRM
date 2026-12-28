import { useState } from 'react';
import { api } from '../api/client.js';
import ReadOnly from './ReadOnly.jsx';
import SearchableMultiSelect from './SearchableMultiSelect.jsx';

const fold = (n) => n.trim().toLowerCase();
const plural = (n) => `${n} ${n === 1 ? 'person' : 'people'}`;

// Teams hold names. Say when nobody active has a name any more: the person left, or was never a user here.
const label = (people, n) => (people.some((x) => x.is_active && fold(x.name) === fold(n)) ? n : `${n} (not active)`);

// Who can be on p's team, as { value, label } for the picker: whoever is on it now, then RMs and managers, people who left too (their
// flats still need someone who sees them).
export function teamOptions(people, p) {
  const on = new Set(p.team.map(fold));
  const free = people.filter((x) => x.id !== p.id && x.name && (x.role === 'rm' || x.role === 'manager') && !on.has(fold(x.name))).map((x) => x.name);
  return [...p.team, ...new Set(free)].map((n) => ({ value: n, label: label(people, n) }));
}

// The Users page's Teams view: every manager and their people. Same list and same save as the popup (backend/services/users.py, `team`).
export default function Teams({ people, needle, onSaved, onReload }) {
  const [pick, setPick] = useState({});      // manager's id -> names picked, not added yet
  const [busy, setBusy] = useState(false);
  const leads = people.filter((p) => p.can_lead && [p.name, p.email, ...p.team].join('\n').toLowerCase().includes(needle));

  async function save(m, team) {
    setBusy(true);
    try {
      onSaved(await api.patch(`/api/users/${m.id}`, { changes: { team }, seen: { team: m.team } }, { toast: 'Team saved' }));
      setPick((x) => ({ ...x, [m.id]: [] }));
    } catch (e) { if (e.status === 409) onReload(); /* the client has already shown the error */ } finally { setBusy(false); }
  }

  if (!leads.length) return <div className="card-block"><div className="empty-state">No teams match.</div></div>;
  return leads.map((m) => {
    const picked = pick[m.id] || [];
    return (
      <div className="card-block" key={m.id}>
        <h3 className="us-team-h">{m.name || m.email} <span className="muted">{m.email} · {plural(m.team.length)}</span></h3>
        <ReadOnly page="users">
          <div className="lc-meta" style={{ marginTop: 0 }}>{/* the h3's margin is the gap: inside ReadOnly's fieldset the two would add up */}
            {m.team.length ? m.team.map((n) => (
              <span className="chip" key={n}>{label(people, n)} <button type="button" className="btn-link" disabled={busy} aria-label={`Remove ${n}`} onClick={() => save(m, m.team.filter((x) => x !== n))}>×</button></span>
            )) : <span className="muted">No one on this team.</span>}
          </div>
          <div className="tm-add">
            <SearchableMultiSelect options={teamOptions(people, m).slice(m.team.length)} value={picked} onChange={(v) => setPick({ ...pick, [m.id]: v })} placeholder="Add people…" disabled={busy} />
            <button type="button" className="btn-primary" disabled={busy || !picked.length} onClick={() => save(m, [...m.team, ...picked])}>Add</button>
          </div>
        </ReadOnly>
      </div>
    );
  });
}
