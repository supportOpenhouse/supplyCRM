import { lazy, Suspense, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import ReadOnly from '../components/ReadOnly.jsx';
import { boxed } from '../components/units/StageBoxes.jsx';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import UnitsList from '../components/units/UnitsList.jsx';
import { UNIT_FILTERS, microMarkets } from '../components/units/unitFilters.js';
import { Tile } from '../components/units/bits.jsx';
import { useAuth } from '../contexts/AuthContext.jsx';
import { formatDateShort } from '../utils/format.js';
import useGet from '../utils/useGet.js';
import { toast } from '../utils/toast.js';

const AddSociety = lazy(() => import('../components/units/EditProperty.jsx').then((m) => ({ default: m.AddSociety })));

// The Supply Tracker list: Supply CRM's layout, the Supply Closure Tracker's words (docs/phase1-tracker-list-spec.md).
// State lives in the URL (lists '|'-separated); the server filters (api/units.py _filter).
export default function Units() {
  const [params, setParams] = useFilters();
  const [data, setData] = useState(null);
  const [slot, setSlot] = useState(null);
  const [busy, setBusy] = useState(false);
  const { user } = useAuth();
  const [refresh, setRefresh] = useState(0);
  const [adding, setAdding] = useState(false);       // Add Society
  const [bulkDate, setBulkDate] = useState(null);   // null = closed; '' = picking
  const { data: opts } = useGet('/api/units/options', true);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);

  // As the Tracker: a new city drops the picked micromarkets it doesn't have ((Blank) stays; not before the city lists are known);
  // unpicking Token Requested clears its boxes.
  const set = (patch) => {
    const p = { ...patch };
    if ('city' in p && opts) p.mm = (p.mm ?? params.get('mm') ?? '').split('|').filter((m) => m && (m === '_blank_' || !p.city || microMarkets(opts, p.city).includes(m))).join('|');
    if ('status' in p && !(p.status || '').split('|').includes('Token Requested')) p.token = '';
    setParams(p);
  };

  async function exportCsv() {
    setBusy(true);
    try {
      const url = URL.createObjectURL(await api.download(`/api/units/export.csv?${params}`));
      const a = document.createElement('a');
      a.href = url; a.download = `supply-closure-tracker-${new Date().toISOString().slice(0, 10)}.csv`; a.click();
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
      if (!rows.length) { toast('No properties match the current filters', 'error'); return; }
      const when = formatDateShort(bulkDate);
      const had = rows.filter((r) => r.tk.followup).length;
      if (!window.confirm(`Are you sure you want to set the Followup Date of ${rows.length} lead(s) to ${when}?${had ? `\n\n⚠️ This overwrites the current followup date on ${had} of these leads.` : ''}`)) return;
      let done = 0, skipped = 0;
      try {
        for (let i = 0; i < rows.length; i += 50) {
          const r = await api.post('/api/followups/bulk', { refs: rows.slice(i, i + 50).map((x) => x.id), date: bulkDate }, { toast: false });
          done += r.updated.length; skipped += r.skipped.length;
        }
      } catch (e) {
        toast(`Update failed: ${e.data?.error || e.message}. ${done} of ${rows.length} leads were updated before the error; the rest are unchanged. Re-apply the filter and try again for the remaining leads.`, 'error');
        return;
      } finally { setRefresh((n) => n + 1); }
      toast(`✅ Followup date set to ${when} for ${done} lead(s)${skipped ? `, ${skipped} skipped` : ''}`);
      setBulkDate(null);
    } catch (e) { toast(e.data?.error || e.message, 'error'); } finally { setBusy(false); }
  }

  const admin = user.role === 'admin';
  const t = data?.tiles;
  const tile = (only, num, label, sub) => (
    <Tile key={only} num={num} label={label} sub={sub} on={params.get('only') === only}
      onClick={() => set({ only: params.get('only') === only ? '' : only, status: '' })} />
  );
  // A status box pick isn't a Filters pick: it stays out of Filters (n), and × Clear leaves it.
  const picked = (params.get('status') || '').split('|').filter(Boolean);
  const inBoxes = boxed(picked);
  const counted = new URLSearchParams(params);
  counted.set('status', picked.filter((s) => !inBoxes.includes(s)).join('|'));
  return (
    <>
      {slot && admin && createPortal(
        <>
          {filtered && (bulkDate === null
            ? <button type="button" className="btn-ghost" onClick={() => setBulkDate('')}>Set Followup</button>
            : (
              <>
                <input type="date" aria-label="Followup Date for the filtered leads" value={bulkDate} onChange={(e) => setBulkDate(e.target.value)} />
                <button type="button" className="btn-primary" disabled={busy || !bulkDate} onClick={applyBulk}>Set Followup</button>
                <button type="button" className="btn-link" onClick={() => setBulkDate(null)}>Cancel</button>
              </>
            ))}
          <ReadOnly page="units"><button type="button" className="btn-ghost" onClick={() => setAdding(true)}>+ Society</button></ReadOnly>
          <button type="button" className="btn-ghost" title="Download CSV" onClick={exportCsv} disabled={busy}>{busy ? 'Working…' : '⤓ CSV'}</button>
        </>, slot)}
      {adding && <Suspense fallback={null}><AddSociety onClose={() => setAdding(false)} /></Suspense>}
      <div className="stage-counts">
        <div className="stage-pills">
          {tile('due', t?.due, 'Followups due today')}
          {tile('overdue', t?.overdue, 'Followups overdue', t?.oldest_days && `oldest ${t.oldest_days} days`)}
          {tile('visits', t?.visits, 'Visits to complete', t && `${t.visits_overdue} past their date`)}
          {tile('partial', t?.partial, 'Tower or unit missing')}
        </div>
      </div>
      <Toolbar params={params} set={set} filters={UNIT_FILTERS} placeholder="Search any lead eg: OHGD1709 Sahaj" resetLabel="× Clear"
        counted={counted} keep={{ status: inBoxes.join('|') }} />
      <UnitsList params={params} set={set} onData={setData} refresh={refresh} />
    </>
  );
}
