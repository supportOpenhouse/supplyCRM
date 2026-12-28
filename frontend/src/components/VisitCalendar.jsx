import { useState } from 'react';
import { Link } from 'react-router-dom';
import useGet from '../utils/useGet.js';
import { formatDateShort } from '../utils/format.js';
import { flatName } from './units/bits.jsx';
import PageState from './PageState.jsx';
import SlideText from './SlideText.jsx';
import './VisitCalendar.css';

const WORST = ['overdue', 'scheduled', 'done', 'cancelled'];      // the worst one colours a person's day
const KEYS = ['city', 'q', 'month', 'exec', 'owner', 'mm', 'source'];

// The Visits page's Calendar view (Supply Forms' visit calendar): the month by day and field exec; a person opens their day, a visit its flat.
// `status` = the page's { key: [label, colour] }.
export default function VisitCalendar({ params, set, status }) {
  const { data, error } = useGet(`/api/visits/calendar?${new URLSearchParams(KEYS.map((k) => [k, params.get(k) || '']))}`);
  const [day, setDay] = useState(null);       // [date, person]
  if (!data || error) return <PageState error={error} label="Loading the calendar" />;
  const [y, m] = data.month.split('-').map(Number);
  const iso = (d) => `${data.month.slice(0, 8)}${String(d).padStart(2, '0')}`;
  const shift = (n) => { const d = new Date(Date.UTC(y, m - 1 + n, 1)); setDay(null); set({ month: d.toISOString().slice(0, 10) }); };
  const Dot = ({ v }) => <span className="stage-dot" style={{ background: status[v][1] }} />;
  const people = (d) => {
    const on = data.items.filter((v) => v.date === d);
    return [...new Set(on.map((v) => v.exec))].sort().map((name) => [name, on.filter((v) => v.exec === name)]);
  };
  const list = day && data.items.filter((v) => v.date === day[0] && v.exec === day[1]);
  return (
    <div className="card-block">
      {day ? (
        <>
          <div className="vs-cal-nav">
            <button type="button" className="btn-ghost" onClick={() => setDay(null)}>← Back</button>
            <strong>{day[1]} · {formatDateShort(day[0])}</strong>
          </div>
          {!list.length && <div className="empty-state">No visits match these filters.</div>}
          {list.map((v) => (
            <Link key={v.id} className="vs-cal-visit" to={`/units/${v.id}`}>
              <strong>{v.time || 'All day'}</strong>
              <span className="vs-cal-flat"><SlideText>{v.society} · {flatName(v)}</SlideText><SlideText className="un-sub">{[v.id, v.city, v.owner].filter(Boolean).join(' · ')}</SlideText></span>
              <span><Dot v={v.status} />{status[v.status][0]}</span>
            </Link>
          ))}
        </>
      ) : (
        <>
          <div className="vs-cal-nav">
            <button type="button" className="btn-ghost" onClick={() => shift(-1)}>← Prev</button>
            <strong>{new Date(y, m - 1, 1).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</strong>
            <button type="button" className="btn-ghost" onClick={() => shift(1)}>Next →</button>
            <button type="button" className="btn-link" onClick={() => set({ month: '' })}>Today</button>
            <span className="vs-cal-legend">{Object.keys(status).map((k) => <span key={k}><Dot v={k} />{status[k][0]} <b>{data.items.filter((v) => v.status === k).length}</b></span>)}</span>
          </div>
          <div className="vs-cal">
            {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d) => <div key={d} className="vs-cal-dow">{d}</div>)}
            {Array.from({ length: new Date(y, m - 1, 1).getDay() }, (_, i) => <div key={`x${i}`} />)}
            {Array.from({ length: new Date(y, m, 0).getDate() }, (_, i) => iso(i + 1)).map((d) => (
              <div key={d} className={`vs-cal-cell ${d === data.today ? 'vs-cal-today' : ''}`}>
                <div className="muted">{Number(d.slice(8))}</div>
                {people(d).map(([name, v]) => (
                  <button key={name} type="button" title={`${name}: ${v.length} visit${v.length === 1 ? '' : 's'}`} onClick={() => setDay([d, name])}>
                    <Dot v={WORST.find((k) => v.some((x) => x.status === k))} /><span>{name.split(' ')[0]}</span><b>{v.length}</b>
                  </button>
                ))}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
