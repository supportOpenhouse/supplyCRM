import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import UnitsList from '../components/units/UnitsList.jsx';
import { UNIT_FILTERS } from '../components/units/unitFilters.js';
import { Tile } from '../components/units/bits.jsx';
import { IconDownload } from '../components/icons.jsx';
import { useAuth } from '../contexts/AuthContext.jsx';
import { toast } from '../utils/toast.js';

export default function Units() {
  const [params, set] = useFilters();
  const [data, setData] = useState(null);
  const [slot, setSlot] = useState(null);
  const [busy, setBusy] = useState(false);
  const { user } = useAuth();
  const [refresh, setRefresh] = useState(0);
  const [bulkDate, setBulkDate] = useState(null);   // null = closed; '' = picking
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);

  async function exportCsv() {
    setBusy(true);
    try {
      const url = URL.createObjectURL(await api.download(`/api/units/export.csv?${params}`));
      const a = document.createElement('a');
      a.href = url; a.download = 'units.csv'; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { toast(e.data?.error || e.message, 'error'); } finally { setBusy(false); }
  }

  // Admins, while a filter is on: one follow-up date on every filtered flat, 50 a time (the Tracker's bulk follow-up).
  const filtered = [...params.keys()].some((k) => !['page', 'sort'].includes(k));
  async function applyBulk() {
    const q = new URLSearchParams(params);
    const rows = [];
    setBusy(true);
    try {
      for (let page = 1, pages = 1; page <= pages; page += 1) {
        q.set('page', page);
        const r = await api.get(`/api/units?${q}`);
        pages = r.pages; rows.push(...r.items);
      }
      // only flats with a Forms record can take a date; the rest would be skipped by the server
      const todo = rows.filter((r) => r.linked);
      const had = todo.filter((r) => r.follow_up).length;
      if (!todo.length) { toast('None of these flats has a Forms record yet', 'error'); return; }
      if (!window.confirm(`Set the follow-up to ${bulkDate} on ${todo.length} flats (${rows.length - todo.length} without a Forms record are left out)? ${had} already have a date, and it will be overwritten.`)) return;
      let done = 0, skipped = 0;
      try {
        for (let i = 0; i < todo.length; i += 50) {
          const r = await api.post('/api/followups/bulk', { refs: todo.slice(i, i + 50).map((x) => x.id), date: bulkDate }, { toast: false });
          done += r.updated.length; skipped += r.skipped.length;
        }
      } finally { setRefresh((n) => n + 1); }
      toast(`Follow-up set on ${done} flats${skipped ? `, ${skipped} skipped` : ''}`);
      setBulkDate(null);
    } catch (e) { toast(e.data?.error || e.message, 'error'); } finally { setBusy(false); }
  }

  const t = data?.tiles;
  const tile = (only, num, label, sub) => (
    <Tile key={only} num={num} label={label} sub={sub} on={params.get('only') === only}
      onClick={() => set({ only: params.get('only') === only ? '' : only, stage: '' })} />
  );
  return (
    <>
      {slot && createPortal(
        <>
          {user.role === 'admin' && filtered && (bulkDate === null
            ? <button type="button" className="btn-ghost" onClick={() => setBulkDate('')}>Set follow-up for these</button>
            : (
              <>
                <input type="date" aria-label="Follow-up date for the filtered flats" value={bulkDate} onChange={(e) => setBulkDate(e.target.value)} />
                <button type="button" className="btn-primary" disabled={busy || !bulkDate} onClick={applyBulk}>Apply</button>
                <button type="button" className="btn-link" onClick={() => setBulkDate(null)}>Cancel</button>
              </>
            ))}
          <button type="button" className="btn-ghost" onClick={exportCsv} disabled={busy}><IconDownload size={15} /> {busy ? 'Working…' : 'Export CSV'}</button>
        </>, slot)}
      <div className="stage-counts">
        <div className="stage-pills">
          {tile('due', t?.due, 'Follow-ups due today')}
          {tile('overdue', t?.overdue, 'Follow-ups overdue', t?.oldest_days && `oldest ${t.oldest_days} days`)}
          {tile('visits', t?.visits, 'Visits to complete', t && `${t.visits_overdue} past their date`)}
          {tile('partial', t?.partial, 'Tower or unit missing')}
        </div>
      </div>
      <Toolbar params={params} set={set} filters={UNIT_FILTERS} />
      <UnitsList params={params} set={set} onData={setData} refresh={refresh} />
    </>
  );
}
