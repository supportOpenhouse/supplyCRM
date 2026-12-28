import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api, setViewAs } from '../api/client.js';
import { IconClose } from './icons.jsx';
import { useModalExit } from '../utils/useModalExit.js';

// A super admin picks someone to view the whole app as (read only): everyone active in any app, GET /api/auth/people.
export default function ViewAs({ onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [people, setPeople] = useState(null);
  const [q, setQ] = useState('');
  useEffect(() => { api.get('/api/auth/people', { silent: true }).then((r) => setPeople(r.people)).catch(() => setPeople([])); }, []);
  const s = q.trim().toLowerCase();
  const shown = (people || []).filter((p) => !s || `${p.name} ${p.email} ${p.apps.join(" ")}`.toLowerCase().includes(s)).slice(0, 60);
  return createPortal(
    <div className={backdropClass} onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-label="View as" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3>View as</h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        <input type="search" autoFocus placeholder="Name, email or app (e.g. CP rm)" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="view-as-list">
          {people === null ? <p className="muted">Loading…</p> : shown.length === 0 ? <p className="muted">No one found</p> : shown.map((p) => (
            <button key={p.email} type="button" className="view-as-row" onClick={() => setViewAs(p.email)}>
              <span className="su-name">{p.name || p.email}</span>
              <span className="muted">{p.email} · {p.apps.join(', ')}</span>
            </button>
          ))}
        </div>
      </div>
    </div>, document.body);
}
