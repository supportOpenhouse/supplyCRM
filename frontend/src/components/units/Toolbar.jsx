import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CITIES } from '../../utils/format.js';
import SlideTabs from '../SlideTabs.jsx';
import { IconFilter, IconSearch } from '../icons.jsx';
import FilterModal, { FILTER_KEYS, countFilters } from './FilterModal.jsx';

// Filters live in the URL, so Back from a unit page returns to the same list and a link can be shared.
export function useFilters() {
  const [params, setParams] = useSearchParams();
  const set = (patch) => setParams((prev) => {
    const n = new URLSearchParams(prev);
    if (!('page' in patch)) n.delete('page');
    Object.entries(patch).forEach(([k, v]) => (v ? n.set(k, v) : n.delete(k)));
    return n;
  }, { replace: true });
  return [params, set];
}

// Direct Inventory's board toolbar: city tabs · search · Filters (n) · Reset.
export default function Toolbar({ params, set }) {
  const applied = params.get('q') || '';
  const [q, setQ] = useState(applied);
  const [open, setOpen] = useState(false);
  useEffect(() => { setQ(applied); }, [applied]);
  const city = params.get('city') || '';
  const n = countFilters(params);
  return (
    <div className="toolbar">
      <SlideTabs className="city-tabs">
        {['', ...CITIES].map((c) => (
          <button key={c} type="button" className={city === c ? 'tab tab-active' : 'tab'} onClick={() => set({ city: c })}>{c || 'All'}</button>
        ))}
      </SlideTabs>
      <form className="search-form" onSubmit={(e) => { e.preventDefault(); set({ q: q.trim() }); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search flats" placeholder="Search any field: ID, society, unit, phone, CP code" />
        <button type="submit" className="btn-primary"><IconSearch size={16} /> Search</button>
        {applied && <button type="button" className="btn-ghost" onClick={() => set({ q: '' })}>Clear</button>}
      </form>
      <button type="button" className="btn-ghost" onClick={() => setOpen(true)}><IconFilter size={16} /> Filters{n ? ` (${n})` : ''}</button>
      {n > 0 && <button type="button" className="btn-link" onClick={() => set(Object.fromEntries(FILTER_KEYS.map((k) => [k, ''])))}>Reset</button>}
      {open && <FilterModal params={params} onClose={() => setOpen(false)} onApply={(patch) => { set(patch); setOpen(false); }} />}
    </div>
  );
}
