import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import { useAuth } from '../contexts/AuthContext.jsx';
import { IconClose } from './icons.jsx';
import SearchableMultiSelect from './SearchableMultiSelect.jsx';
import { toast } from '../utils/toast.js';
import { useModalExit } from '../utils/useModalExit.js';

/**
 * "FIX NAME" tag for a lead whose society isn't a master_societies name (backend sets
 * society_unmatched + society_fix = best match). The popup preselects the suggestion; any
 * master name of the city can be picked instead. Fix one = PATCH this lead; Fix all
 * (admin/manager) = every live lead in the city with the same spelling. The board refetches
 * via 'inventory:added'.
 */
export default function SocietyFixTag({ item }) {
  const [open, setOpen] = useState(false);
  if (!item.society_unmatched) return null;
  return (
    <span onClick={(e) => e.stopPropagation()} style={{ display: 'contents' }}>
      <button type="button" className="soc-cat soc-fix" title={item.society_fix ? `Suggested: ${item.society_fix}` : 'Not a master society'}
        onClick={() => setOpen(true)}>FIX NAME</button>
      {/* portal: inside the <td> the sticky table header paints over the popup */}
      {open && createPortal(<FixModal item={item} onClose={() => setOpen(false)} />, document.body)}
    </span>
  );
}

function FixModal({ item, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const { user } = useAuth();
  const [names, setNames] = useState([]);
  const [to, setTo] = useState(item.society_fix || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const city = item.city === 'Greater Noida' ? 'Noida' : item.city;

  useEffect(() => {
    let alive = true;
    api.get(`/api/inventory/societies?city=${encodeURIComponent(city)}`)
      .then((r) => { if (alive) setNames(r.items || []); })
      .catch(() => {});
    return () => { alive = false; };
  }, [city]);
  const options = useMemo(() => [...new Set(names.map((x) => x.society).filter(Boolean))].sort(), [names]);

  async function fix(all) {
    setError(null);
    setBusy(true);
    try {
      if (all) {
        const r = await api.post('/api/inventory/society-fix', { from: item.society, to, city: item.city });
        toast(`Fixed ${r.updated} lead${r.updated === 1 ? '' : 's'}`, 'success');
      } else {
        await api.patch(`/api/inventory/${encodeURIComponent(item.oh_id)}`, { society: to });
        toast('Society fixed', 'success');
      }
      window.dispatchEvent(new Event('inventory:added'));
      onClose();
    } catch (e) {
      setError(e.data?.error || e.message);
    } finally { setBusy(false); }
  }

  return (
    <div className={backdropClass} onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3>Fix society name</h3>
          <span className="role-chip">{item.oh_id}</span>
          <button className="modal-close" onClick={onClose}><IconClose /></button>
        </div>
        <p className="modal-sub">Current: <strong>{item.society}</strong> · {item.city}</p>

        <label>{item.society_fix ? 'Recommended fix' : 'No close match — pick the right society'}</label>
        <SearchableMultiSelect single options={options} value={to} onChange={setTo} placeholder="Search master societies…" />

        {['admin', 'manager'].includes(user?.role) && <p className="page-hint">Fix all also corrects this spelling on every new lead.</p>}
        {error && <div className="modal-error">{error}</div>}
        <div className="modal-actions">
          <span style={{ flex: 1 }} />
          <button className="btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
          {['admin', 'manager'].includes(user?.role) && (
            <button className="btn-ghost" onClick={() => fix(true)} disabled={busy || !to}
              title={`Every lead in ${item.city} named "${item.society}"`}>Fix all</button>
          )}
          <button className="btn-primary" onClick={() => fix(false)} disabled={busy || !to}>Fix one</button>
        </div>
      </div>
    </div>
  );
}
