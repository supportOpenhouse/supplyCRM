import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { api } from '../api/client.js';
import LogDetails from '../components/LogDetails.jsx';
import PageState from '../components/PageState.jsx';
import SearchableMultiSelect from '../components/SearchableMultiSelect.jsx';
import Pager from '../components/units/Pager.jsx';
import { useFilters } from '../components/units/Toolbar.jsx';
import { IconDownload } from '../components/icons.jsx';
import { toast } from '../utils/toast.js';
import useGet from '../utils/useGet.js';

// Direct Inventory's Logs page (search, Action / Category / Actor, dates, Apply, sortable columns, readable details, CSV) over the
// logs of every app, so with an App box too and more than one pick per box.
const LISTS = ['app', 'action', 'category', 'actor'];
const KEYS = ['q', ...LISTS, 'from', 'to'];
const COLS = [['at', 'Timestamp'], ['app', 'App'], ['uid', 'UID'], ['actor', 'Actor'], ['action', 'Action'], ['category', 'Category']];
const PILL = { auth: 'cat-auth', security: 'cat-auth', inventory: 'cat-inventory', submission: 'cat-inventory', user: 'cat-user', staff_user: 'cat-user', admin: 'cat-user',
  sync: 'cat-sync', cp_match_scan: 'cat-sync', supply_sync: 'cat-sync', ai_call: 'cat-sync', cp_rm: 'cat-sync', email: 'cat-sync', whatsapp: 'cat-sync' };

const inUrl = (params) => Object.fromEntries(KEYS.map((k) => { const v = params.get(k) || ''; return [k, LISTS.includes(k) ? v.split('|').filter(Boolean) : v]; }));
const forUrl = (f) => Object.fromEntries(KEYS.map((k) => [k, LISTS.includes(k) ? f[k].join('|') : f[k].trim()]));
const num = (n) => n.toLocaleString('en-IN');
function when(at) {
  const d = new Date(at), part = (o) => d.toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', ...o });
  return `${part({ day: '2-digit', month: 'short', year: 'numeric' })}, ${part({ hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })}`;
}

export default function Logs() {
  const [params, set] = useFilters();
  const { data, error, reload } = useGet(`/api/logs?${params}`);
  const { data: opts } = useGet('/api/logs/options', true);
  const applied = JSON.stringify(inUrl(params));
  const [f, setF] = useState(() => inUrl(params));          // what the bar shows; Apply puts it in the address
  useEffect(() => { setF(JSON.parse(applied)); }, [applied]);
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);
  const [saving, setSaving] = useState(false);

  const apply = (extra) => (extra || JSON.stringify(f) !== applied ? set({ ...forUrl(f), ...extra }) : reload());
  const field = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }) });
  // The boxes offer what the picked apps have.
  const apps = (opts?.apps || []).filter((a) => !f.app.length || f.app.includes(a.app));
  const offered = (k) => [...new Set(apps.flatMap((a) => a[k]))].sort();
  const people = new Set(apps.flatMap((a) => a.actors));
  const boxes = [['app', 'App', (opts?.apps || []).map((a) => a.app)], ['action', 'Action', offered('actions')], ['category', 'Category', offered('categories')],
    ['actor', 'Actor', (opts?.people || []).filter(([who]) => people.has(who)).map(([value, label]) => ({ value, label }))]];

  // Some apps log only the email: the name then comes from the people list ("Name · email").
  const names = new Map((opts?.people || []).filter(([, label]) => label.includes(' · ')).map(([who, label]) => [who, label.split(' · ')[0]]));
  const nameOf = (r) => r.actor || (r.email ? names.get(r.email.toLowerCase()) || '—' : 'System');

  const [sort, way] = (params.get('sort') || 'at:desc').split(':');
  const sortBy = (k) => apply({ sort: `${k}:${k === sort ? (way === 'asc' ? 'desc' : 'asc') : k === 'at' ? 'desc' : 'asc'}` });

  async function csv() {
    const n = Math.min(data.total, data.max_csv);
    if (!window.confirm(`Download ${num(n)} rows${n < data.total ? ` of ${num(data.total)}: the first ones as sorted now. Narrow the filters to get the others` : ''}?`)) return;
    setSaving(true);
    try {
      const url = URL.createObjectURL(await api.download(`/api/logs/export.csv?${params}`));
      const a = document.createElement('a');
      a.href = url; a.download = `activity_logs_${new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })}.csv`; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { toast(`Download failed: ${e.data?.error || e.message}`, 'error'); } finally { setSaving(false); }
  }

  return (
    <>
      {slot && createPortal(<button type="button" className="btn-primary" onClick={csv} disabled={saving || !data?.total}><IconDownload size={16} /> {saving ? 'Preparing…' : 'Download CSV'}</button>, slot)}
      <form className="al-filters log-bar" onSubmit={(e) => { e.preventDefault(); apply(); }}>
        <input className="al-filter-input" placeholder="Search actor, action, UID, details…" aria-label="Search the logs" {...field('q')} />
        {boxes.map(([k, label, options]) => (
          <div key={k} className={`log-pick ${f[k].length ? 'on' : ''}`}><SearchableMultiSelect chips={false} placeholder={`${label}: ALL`} options={options} value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} /></div>
        ))}
        <div className="al-date-range">
          <span className="al-date-lbl">DATE</span><input type="date" className="al-date" aria-label="From" max={f.to || undefined} {...field('from')} />
          <span className="al-date-sep">to</span><input type="date" className="al-date" aria-label="To" min={f.from || undefined} {...field('to')} />
        </div>
        <button type="submit" className="btn-primary">Apply</button>
        {(params.size > 0 || JSON.stringify(f) !== applied) && <button type="button" className="btn-ghost" onClick={() => { setF(inUrl(new URLSearchParams())); set({ ...Object.fromEntries(KEYS.map((k) => [k, ''])), sort: '' }); }}>Reset</button>}
      </form>
      {error && data && <div className="banner">{error}</div>}
      {!data ? <PageState error={error} label="Loading logs" /> : (
        <>
          <Pager data={data} set={set} note={data.total > data.max_rows ? `the pages cover the first ${num(data.max_rows)}, narrow the filters for the rest` : ''} />
          <div className="al-table-wrap">
            <table className="al-table log-table">
              <thead><tr>
                {COLS.map(([k, label]) => (
                  <th key={k} className={`al-th-sortable ${k === sort ? 'al-th-active' : ''}`} aria-sort={k !== sort ? undefined : way === 'asc' ? 'ascending' : 'descending'} onClick={() => sortBy(k)}>
                    {label} <span>{k !== sort ? '↕' : way === 'asc' ? '▲' : '▼'}</span>
                  </th>
                ))}
                <th>Details</th>
              </tr></thead>
              <tbody>
                {!data.items.length && <tr><td colSpan={7} className="al-empty">No matching activity.</td></tr>}
                {data.items.map((r) => (
                  <tr key={r.id}>
                    <td className="al-ts">{when(r.at)}</td>
                    <td>{r.app}</td>
                    <td className="al-uid">{r.unit ? <Link className="al-uid-link" to={`/units/${encodeURIComponent(r.uid)}`}>{r.uid}</Link> : r.uid || '—'}</td>
                    <td><div className="al-actor-name">{nameOf(r)}</div><div className="al-actor-email">{r.email}</div></td>
                    <td className="al-action"><code>{r.action.split('_').flatMap((w, i) => (i ? ['_', <wbr key={i} />, w] : [w]))}</code></td>
                    <td><span className={`cat-pill ${PILL[r.category] || 'cat-default'}`}>{(r.category || '—').replaceAll('_', ' ')}</span></td>
                    <td><LogDetails row={r} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
