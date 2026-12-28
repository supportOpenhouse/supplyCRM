import { useEffect, useState } from 'react';
import { api } from '../api/client.js';
import PageState from '../components/PageState.jsx';
import SlideText from '../components/SlideText.jsx';

const LIMIT = 50;
const COLS = [['When', 170], ['App', 100], ['Action', 190], ['Who', 220], ['Ref', 130], ['Details', null]];
const when = (at) => new Date(at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });
const text = (d) => (d == null ? '' : typeof d === 'string' ? d : JSON.stringify(d));

export default function Logs() {
  const [f, setF] = useState({ app: '', action: '', actor: '', dashboard: '' });
  const [rows, setRows] = useState(null);
  const [full, setFull] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const url = (before) => `/api/logs?limit=${LIMIT}${before ? `&before=${encodeURIComponent(before)}` : ''}${Object.entries(f).filter(([, v]) => v).map(([k, v]) => `&${k}=${encodeURIComponent(v)}`).join('')}`;
  const load = (before) => {
    setBusy(true);
    api.get(url(before), { fresh: true })
      .then(({ items }) => { setRows((r) => (before ? [...r, ...items] : items)); setFull(items.length === LIMIT); setError(null); })
      .catch((e) => { if (!before) setRows(null); setError(e.data?.error || e.message); })
      .finally(() => setBusy(false));
  };
  useEffect(() => { load(null); }, [f]); // eslint-disable-line react-hooks/exhaustive-deps

  const on = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }) });
  return (
    <>
      <div className="toolbar log-bar">
        <select aria-label="App" {...on('app')}><option value="">ALL</option><option>Direct</option><option>CP</option><option>Properties</option></select>
        <input type="text" placeholder="Action (exact)" aria-label="Action" {...on('action')} />
        <input type="text" placeholder="Who (exact)" aria-label="Who" {...on('actor')} />
        <input type="text" placeholder="Dashboard (Properties only)" aria-label="Dashboard" {...on('dashboard')} />
      </div>
      {!rows ? <PageState error={error} label="Loading logs" /> : !rows.length ? <div className="card-block"><div className="empty-state">No log rows here.</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table">
            <colgroup>{COLS.map(([l, w]) => <col key={l} style={w ? { width: w } : undefined} />)}</colgroup>
            <thead><tr>{COLS.map(([l]) => <th key={l} className="inv-th">{l}</th>)}</tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} className="inv-row">
                  <td>{when(r.at)}</td><td>{r.app}</td>
                  <td><SlideText>{r.action}</SlideText></td><td><SlideText>{r.actor || '—'}</SlideText></td>
                  <td><SlideText>{r.ref || '—'}</SlideText></td><td><SlideText>{text(r.details) || '—'}</SlideText></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows && error && <div className="banner">{error}</div>}
      {rows && full && <div className="filtered-header"><button type="button" className="btn-ghost" disabled={busy} onClick={() => load(rows[rows.length - 1].at)}>Load older</button></div>}
    </>
  );
}
