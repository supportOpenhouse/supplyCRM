import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client.js';
import SlideTabs from '../components/SlideTabs.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import PageState from '../components/PageState.jsx';
import VisitCalendar from '../components/VisitCalendar.jsx';
import { Bars, fmtP } from '../components/analytics/ui.jsx';
import Pager from '../components/units/Pager.jsx';
import SortHead from '../components/units/SortHead.jsx';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import { flatName } from '../components/units/bits.jsx';
import useGet from '../utils/useGet.js';
import { STAGE_DOT_COLOR as DOT } from '../utils/format.js';

const STATUS = {
  scheduled: ['Scheduled', DOT.visit_scheduled], overdue: ['Overdue', DOT.follow_up],
  done: ['Done', DOT.qualified], cancelled: ['Cancelled', DOT.rejected],
};
const FILTERS = {
  optionsUrl: '/api/visits/options',
  fields: [
    { type: 'pills', key: 'range', label: 'Date', fallback: 'week', options: [['today', 'Today'], ['tomorrow', 'Tomorrow'], ['yesterday', 'Yesterday'], ['week', 'This week'],
      ['next_week', 'Next week'], ['last_week', 'Last week'], ['month', 'This month'], ['all', 'Any date'], ['custom', 'Custom']] },
    { type: 'pills', key: 'on', label: 'Date applies to', fallback: 'visit', options: [['visit', 'Visit day'], ['booked', 'Booking day']] },
    { type: 'range', keys: ['from', 'to'], label: 'Custom dates', input: 'date', when: (f) => f.range === 'custom' },
    { type: 'pick', key: 'exec', label: 'Field exec', options: 'execs', placeholder: 'Pick field execs…' },
    { type: 'pick', key: 'owner', label: 'POC', options: 'owners', placeholder: 'Pick POCs…' },
    { type: 'pick', key: 'mm', label: 'Micro market', options: 'micro_markets', placeholder: 'Pick micro markets…' },
    { type: 'pills', key: 'source', label: 'Source', options: 'sources', many: true },
    { type: 'pills', key: 'moved', label: 'Rescheduled', options: [['1', 'Moved at least once']] },
  ],
};
const CALENDAR_FILTERS = { ...FILTERS, fields: FILTERS.fields.filter((f) => ['exec', 'owner', 'mm', 'source'].includes(f.key)) };      // the month is picked on the calendar

// Calendar dates are handled as plain 'YYYY-MM-DD' in UTC, so no timezone can shift the day.
const utc = (iso) => new Date(`${iso}T00:00:00Z`);
const fmt = (iso, opts) => utc(iso).toLocaleDateString('en-GB', { timeZone: 'UTC', ...opts });
const shift = (iso, days) => new Date(utc(iso).getTime() + days * 864e5).toISOString().slice(0, 10);
const year = (iso) => (iso.startsWith(String(new Date().getFullYear())) ? {} : { year: 'numeric' });   // only when it isn't this year
const dayLabel = (iso) => fmt(iso, { weekday: 'short', day: 'numeric', month: 'short', ...year(iso) });

function Completion({ c }) {
  return (
    <div className="card-block vs-done">
      <h3>Completion this month</h3>
      <div><span className="st-num">{fmtP(c.pct)}</span><span className="un-sub">{c.done} of {c.due} visits due were done</span></div>
      <div><span className="st-num">{fmtP(c.token.pct)}</span><span className="un-sub">visit → token in 30 days ({c.token.tokens} of {c.token.visits})</span></div>
      <div className="vs-bars">
        {/* Cities first, then weekday | weekend on a row of their own. */}
        {[false, true].map((week) => (
          <Bars key={String(week)} max={100} tone={week ? 1 : 0} items={c.split.filter((s) => s.label.startsWith('Week') === week)
            .map((s) => ({ label: s.label, value: s.pct, text: fmtP(s.pct), title: `${s.done} of ${s.due} visits` }))} />
        ))}
      </div>
    </div>
  );
}

function WeekGrid({ grid, today }) {
  const cell = (n) => <span className={`vs-cell ${n ? 'vs-cell-on' : ''}`}>{n || '·'}</span>;
  return (
    <div className="an-table-wrap">
      <table className="data-table vs-grid">
        <thead>
          <tr>
            <th>Field exec</th>
            {grid.days.map((d) => <th key={d} className={d === today ? 'vs-today' : ''}>{fmt(d, { weekday: 'short' })} {fmt(d, { day: 'numeric' })}</th>)}
            <th>Week</th>
          </tr>
        </thead>
        <tbody>
          <tr className="an-total">
            <td>Everyone</td>
            {grid.totals.map((n, i) => <td key={grid.days[i]}>{cell(n)}</td>)}
            <td>{cell(grid.totals.reduce((a, b) => a + b, 0))}</td>
          </tr>
          {grid.rows.map((r) => (
            <tr key={r.exec}>
              <td><SlideText>{r.exec} <small className="un-sub">{r.city}</small></SlideText></td>
              {r.counts.map((n, i) => <td key={grid.days[i]}>{cell(n)}</td>)}
              <td>{cell(r.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Summary({ params, set }) {
  const q = new URLSearchParams(['city', 'q', 'week', 'by'].map((k) => [k, params.get(k) || '']));
  const { data, error } = useGet(`/api/visits/summary?${q}`);
  if (!data || error) return <PageState error={error} label="Loading visits" />;
  const start = data.grid.days[0];
  const thisWeek = data.today >= start && data.today <= data.grid.days[6];
  const booked = params.get('by') === 'booked';
  return (
    <>
      <Completion c={data.completion} />
      <div className="card-block vs-week">
        <div className="vs-head">
          <h3>Week of {fmt(start, { day: 'numeric', month: 'short', year: 'numeric' })}</h3>
          <span className="toolbar-spacer" />
          <SlideTabs className="city-tabs">
            <button type="button" className={`tab ${booked ? '' : 'tab-active'}`} onClick={() => set({ by: '' })}>Visit day</button>
            <button type="button" className={`tab ${booked ? 'tab-active' : ''}`} onClick={() => set({ by: 'booked' })}>Booked on</button>
          </SlideTabs>
          <button type="button" className="btn-ghost btn-xs" aria-label="Previous week" onClick={() => set({ week: shift(start, -7) })}>←</button>
          <button type="button" className="btn-ghost btn-xs" disabled={thisWeek} onClick={() => set({ week: '' })}>This week</button>
          <button type="button" className="btn-ghost btn-xs" aria-label="Next week" onClick={() => set({ week: shift(start, 7) })}>→</button>
        </div>
        <WeekGrid grid={data.grid} today={data.today} />
      </div>
    </>
  );
}

const COLS = [['when', 'When', 128], ['flat', 'Flat', null], ['exec', 'Field exec', 130], ['owner', 'POC', 130], [null, 'Source', 84],
  [null, 'Status', 150], ['booked', 'Booked on', 112, false, 'desc'], ['moved', 'Moved', 84, false, 'desc']];

function VisitTable({ items, sort, onSort }) {
  const nav = useNavigate();
  if (!items.length) return <div className="card-block"><div className="empty-state">No visits match these filters.</div></div>;
  return (
    <div className="inv-table-wrap">
      <table className="inv-table un-table">
        <SortHead cols={COLS} sort={sort} fallback="when:asc" onSort={onSort} />
        <tbody>
          {items.map((v) => (
            <tr key={v.id} className="inv-row" onClick={(e) => { if (!e.target.closest('a')) nav(`/units/${v.id}`); }}>
              <td><strong>{v.time || '—'}</strong><SlideText className="un-sub">{dayLabel(v.date)}</SlideText></td>
              <td>
                <SlideText><Link className="inv-td-society" to={`/units/${v.id}`}>{v.society} · {flatName(v)}</Link></SlideText>
                <SlideText className="un-sub">{[v.id, v.city, v.micro_market].filter(Boolean).join(' · ')}</SlideText>
              </td>
              <td><SlideText>{v.exec}</SlideText></td>
              <td><SlideText>{v.owner}</SlideText></td>
              <td><span className={`city-chip ${v.channel === 'Direct' ? 'src-manual' : ''}`}>{v.channel}</span></td>
              <td>
                <SlideText><span className="stage-dot" style={{ background: STATUS[v.status][1] }} />{STATUS[v.status][0]}</SlideText>
                {(v.detail || v.status === 'done') && <SlideText className="un-sub">{v.detail ? v.detail.replace(/^Cancelled\s*:\s*/i, '') : `Now: ${v.stage}`}</SlideText>}
              </td>
              <td>{fmt(v.booked_on, { day: 'numeric', month: 'short', ...year(v.booked_on) })}</td>
              <td className="inv-td-muted">{v.moved ? `${v.moved}×` : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function List({ params, set }) {
  const { data, error } = useGet(`/api/visits?${params}`);
  if (!data || error) return <PageState error={error} label="Loading visits" />;
  const picked = (params.get('status') || '').split('|').filter(Boolean);
  const box = (key, label, n, on, onClick, color) => (
    <button key={key} type="button" aria-pressed={on} className={on ? 'count-pill count-pill-active' : 'count-pill'} onClick={onClick} {...slideOnHover}>
      <div className="num" style={{ color }}>{n.toLocaleString('en-IN')}</div>
      <SlideText passive className="lbl">{label.toUpperCase()}</SlideText>
    </button>
  );
  const { start, end } = data;
  const dates = !start && !end ? 'Any date' : start === end ? dayLabel(start) : [start ? dayLabel(start) : 'Start', end ? dayLabel(end) : 'onwards'].join(' – ');
  return (
    <>
      <div className="stage-counts un-boxes">
        <div className="stage-pills">
          {box('all', 'All', data.active, !picked.length, () => set({ status: '' }))}
          {data.boxes.map((b) => box(b.status, STATUS[b.status][0], b.count, picked.includes(b.status),
            () => set({ status: (picked.includes(b.status) ? picked.filter((x) => x !== b.status) : [...picked, b.status]).join('|') }), STATUS[b.status][1]))}
        </div>
      </div>
      <Pager data={data} set={set} note={`${params.get('on') === 'booked' ? 'booked ' : ''}${dates}`} />
      <VisitTable items={data.items} sort={params.get('sort')} onSort={(sort) => set({ sort })} />
    </>
  );
}

export default function Visits() {
  const [params, set] = useFilters();
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);
  const view = params.get('view') || '';
  return (
    <>
      {slot && createPortal(
        <SlideTabs className="view-toggle">
          {[['', 'Summary'], ['table', 'Table'], ['calendar', 'Calendar']].map(([k, l]) => <button key={k} type="button" className={view === k ? 'on' : ''} onClick={() => set({ view: k })}>{l}</button>)}
        </SlideTabs>, slot)}
      <Toolbar params={params} set={set} filters={{ table: FILTERS, calendar: CALENDAR_FILTERS }[view]} placeholder="Search society, unit, ID, phone, field exec" />
      {view === 'table' ? <List params={params} set={set} /> : view === 'calendar' ? <VisitCalendar params={params} set={set} status={STATUS} /> : <Summary params={params} set={set} />}
    </>
  );
}
