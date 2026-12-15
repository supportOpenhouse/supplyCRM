import { useEffect, useState } from 'react';

// "Showing x–y of n" with Prev / page box / Next, as on Direct's boards.
export default function Pager({ data, set, note }) {
  const [v, setV] = useState(String(data.page));
  useEffect(() => { setV(String(data.page)); }, [data.page]);
  const go = (p) => { const n = Math.min(data.pages, Math.max(1, Number(p) || data.page)); setV(String(n)); if (n !== data.page) set({ page: n > 1 ? String(n) : '' }); };
  const from = (data.page - 1) * data.page_size;
  return (
    <div className="filtered-header">
      <span className="muted">Showing {data.items.length ? from + 1 : 0}–{from + data.items.length} of {data.total.toLocaleString('en-IN')}{note && ` · ${note}`}</span>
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
