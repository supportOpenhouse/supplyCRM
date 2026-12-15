import { useEffect, useState } from 'react';
import { api } from '../../api/client.js';
import TruckLoader from '../TruckLoader.jsx';
import StageBoxes from './StageBoxes.jsx';
import UnitsTable from './UnitsTable.jsx';

function Pager({ data, set }) {
  const [v, setV] = useState(String(data.page));
  useEffect(() => { setV(String(data.page)); }, [data.page]);
  const go = (p) => { const n = Math.min(data.pages, Math.max(1, Number(p) || data.page)); setV(String(n)); if (n !== data.page) set({ page: n > 1 ? String(n) : '' }); };
  const from = (data.page - 1) * data.page_size;
  return (
    <div className="filtered-header">
      <span className="muted">Showing {data.items.length ? from + 1 : 0}–{from + data.items.length} of {data.total.toLocaleString('en-IN')}</span>
      <span className="toolbar-spacer" />
      <button type="button" className="btn-ghost" disabled={data.page <= 1} onClick={() => go(data.page - 1)}>← Prev</button>
      <span className="page-num">
        <span className="page-of">Page</span>
        <input className="page-input" type="text" inputMode="numeric" aria-label="Go to page" value={v} onChange={(e) => setV(e.target.value.replace(/\D/g, ''))}
          onKeyDown={(e) => { if (e.key === 'Enter') go(v); }} onBlur={() => go(v)} />
        <span className="page-of">/ {data.pages}</span>
      </span>
      <button type="button" className="btn-ghost" disabled={data.page >= data.pages} onClick={() => go(data.page + 1)}>Next →</button>
    </div>
  );
}

// Stage boxes + paged flats table. `onData` hands the tile counts to the page around it.
export default function UnitsList({ params, set, onData, openOnly = false }) {
  const query = params.toString();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    setError(null);
    api.get(`/api/units?${query}`)
      .then((r) => { if (live) { setData(r); onData?.(r); } })
      .catch((e) => { if (live) setError(e.data?.error || e.message); });
    return () => { live = false; };
  }, [query]); // onData is a state setter
  return (
    <>
      <StageBoxes data={data} params={params} set={set} openOnly={openOnly} />
      {error ? <div className="banner">{error}</div>
        : !data ? <div className="loader-block"><TruckLoader label="Loading flats" /></div>
          : (
            <>
              <Pager data={data} set={set} />
              <UnitsTable items={data.items} sort={params.get('sort')} onSort={(sort) => set({ sort })} />
            </>
          )}
    </>
  );
}
