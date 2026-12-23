import { Link } from 'react-router-dom';
import PageState from '../components/PageState.jsx';
import SlideText from '../components/SlideText.jsx';
import { Kpi, fmtN } from '../components/analytics/ui.jsx';
import CityStrip from '../components/units/CityStrip.jsx';
import SortHead from '../components/units/SortHead.jsx';
import { useFilters } from '../components/units/Toolbar.jsx';
import { formatPrice } from '../utils/format.js';
import useGet from '../utils/useGet.js';

const MONTHS_BACK = 12;
const day = (iso, opts) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { timeZone: 'UTC', ...opts });
const span = (a, b) => `${Number(a.slice(8))}–${day(b, { day: 'numeric', month: 'short' })}`;
// The last 12 months in India, newest first: ['2026-12', 'December 2026'].
const MONTHS = (() => {
  const [y, m] = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }).split('-').map(Number);
  return Array.from({ length: MONTHS_BACK }, (_, i) => {
    const iso = new Date(Date.UTC(y, m - 1 - i, 1)).toISOString().slice(0, 10);
    return [iso.slice(0, 7), day(iso, { month: 'long', year: 'numeric' })];
  });
})();

const MEASURES = [['visits', 'Visits done', fmtN], ['tokens', 'Tokens requested', fmtN], ['signed', 'AMAs signed', fmtN], ['value', 'Token value', (v) => (v ? formatPrice(v) : '—')]];
const Versus = ({ pair: [now, before], fmt }) => <SlideText><strong>{fmt(now)}</strong> <span className="un-sub">vs {fmt(before)}</span></SlideText>;

function Places({ rows, label }) {
  return (
    <div className="card-block hm-card">
      <h3>By {label.toLowerCase()}</h3>
      <div className="an-table-wrap">
        <table className="data-table an-table un-strict">
          <thead><tr><th>{label}</th>{MEASURES.map(([k, l]) => <th key={k}>{l}</th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name}>
                <td><SlideText>{r.name}</SlideText></td>
                {MEASURES.map(([k, , fmt]) => <td key={k}><Versus pair={r[k]} fmt={fmt} /></td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const COLS = [['name', 'Person', null], ['team', 'Source', 84], ['visits', 'Visits done', 116, false, 'desc'], ['tokens', 'Tokens', 100, false, 'desc'], ['signed', 'AMAs signed', 122, false, 'desc'],
  ['value', 'Token value', 190, false, 'desc'], ['open', 'Open flats', 112, false, 'desc'], ['overdue', 'Overdue follow-ups', 168, false, 'desc']];
const sortValue = (r, k) => (Array.isArray(r[k]) ? r[k][0] : r[k]);

function People({ rows, params, set }) {
  const [key, dir] = (params.get('sort') || 'tokens:desc').split(':');
  const sign = dir === 'desc' ? -1 : 1;
  const sorted = [...rows].sort((a, b) => {
    const [x, y] = [sortValue(a, key), sortValue(b, key)];
    return sign * (typeof x === 'string' ? x.localeCompare(y) : x - y) || b.tokens[0] - a.tokens[0] || b.visits[0] - a.visits[0] || a.name.localeCompare(b.name);
  });
  // r.links = the Supply Tracker filters each count was made with (api/performance.py with_links)
  const to = (page, filters) => `${page}?${new URLSearchParams({ ...filters, ...(params.get('city') && { city: params.get('city') }) })}`;
  return (
    <div className="inv-table-wrap">
      <table className="inv-table un-table">
        <SortHead cols={COLS} sort={params.get('sort')} fallback="tokens:desc" onSort={(sort) => set({ sort })} />
        <tbody>
          {sorted.map((r) => (
            <tr key={r.name} className="inv-row pf-row">
              <td><SlideText><strong>{r.name}</strong></SlideText><SlideText className="un-sub">{r.city}</SlideText></td>
              <td><span className={`city-chip ${r.team === 'Direct' ? 'src-manual' : ''}`}>{r.team}</span></td>
              {MEASURES.map(([k, , fmt]) => <td key={k}><Versus pair={r[k]} fmt={fmt} /></td>)}
              <td>{r.open ? <Link className="inv-td-society" to={to('/units', r.links.open)}>{fmtN(r.open)}</Link> : '—'}</td>
              <td>{r.overdue ? <Link className="inv-td-society" to={to('/units', r.links.overdue)}>{fmtN(r.overdue)}</Link> : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Performance() {
  const [params, set] = useFilters();
  const city = params.get('city') || '';
  const month = params.get('month') || '';
  const { data, error } = useGet(`/api/performance?${new URLSearchParams({ city, month })}`);
  const days = (v) => (v == null ? '—' : `${fmtN(Math.round(v))} days`);
  return (
    <>
      <CityStrip params={params} set={set}>
        <select className="an-select pf-month" aria-label="Month" value={month || MONTHS[0][0]} onChange={(e) => set({ month: e.target.value === MONTHS[0][0] ? '' : e.target.value })}>
          {MONTHS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </CityStrip>
      {!data || error ? <PageState error={error} label="Loading performance" /> : (
        <>
          <div className="an-kpis pf-kpis">
            {MEASURES.map(([k, label, fmt]) => <Kpi key={k} label={label} value={fmt(data.total[k][0])} sub={`vs ${fmt(data.total[k][1])}`} />)}
            <Kpi label="Visit to token (median)" value={days(data.lag[0])} sub={`vs ${days(data.lag[1])}`} />
          </div>
          <Places rows={data.places} label={city ? 'Micro market' : 'City'} />
          <div className="vs-head pf-head">
            <h3>By person</h3>
            <span className="toolbar-spacer" />
            <span className="un-sub">{span(data.from, data.to)} vs {span(data.before_from, data.before_to)}</span>
          </div>
          <People rows={data.people} params={params} set={set} />
        </>
      )}
    </>
  );
}
