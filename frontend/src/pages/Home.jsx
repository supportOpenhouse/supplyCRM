import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import PageState from '../components/PageState.jsx';
import SlideTabs from '../components/SlideTabs.jsx';
import SlideText from '../components/SlideText.jsx';
import { fmtN } from '../components/analytics/ui.jsx';
import CityStrip from '../components/units/CityStrip.jsx';
import StageBoxes from '../components/units/StageBoxes.jsx';
import { useFilters } from '../components/units/Toolbar.jsx';
import { Stage, flatName } from '../components/units/bits.jsx';
import { formatDateCompact } from '../utils/format.js';
import useGet from '../utils/useGet.js';

// key → [tab, date column, person column, the full list]
const QUEUES = {
  visits_today: ['Visits today', 'Visit', 'Field exec', '/visits', { view: 'table', range: 'today' }],
  follow_ups: ['Follow-ups due', 'Follow-up', 'Owner', '/units', { only: 'due', sort: 'stage:desc' }],
  visits_overdue: ['Visits overdue', 'Visit', 'Field exec', '/visits', { view: 'table', range: 'all', status: 'overdue' }],
  tokens: ['Tokens waiting', 'Requested', 'Owner', '/approvals', {}],
};
const ATTENTION = {
  follow_ups: 'Follow-ups overdue', negotiation: 'In negotiation 30+ days', unallocated: 'Open flats with no owner',
  future: 'Future prospects at or below OH price', conflict: 'Asks differ between sources', partial: 'Tower or unit missing',
  sent_back: 'Tokens sent back', matches: 'Possible duplicates to review',
};

const link = (page, filters, city) => {
  const q = new URLSearchParams({ ...filters, ...(city && { city }) }).toString();
  return q ? `${page}?${q}` : page;
};

function Today({ queues, city }) {
  const [tab, setTab] = useState('visits_today');
  const [, when, who, page, filters] = QUEUES[tab];
  const { count, items } = queues[tab];
  return (
    <div className="card-block hm-card">
      <div className="vs-head">
        <h3>Today</h3>
        <span className="toolbar-spacer" />
        <SlideTabs className="city-tabs">
          {Object.entries(QUEUES).map(([k, [label]]) => (
            <button key={k} type="button" className={`tab ${tab === k ? 'tab-active' : ''}`} onClick={() => setTab(k)}>{label} ({fmtN(queues[k].count)})</button>
          ))}
        </SlideTabs>
      </div>
      {!items.length ? <div className="empty-state">Nothing here today.</div> : (
        <div className="an-table-wrap">
          <table className="data-table un-strict hm-today">
            <thead><tr><th>Flat</th><th>{when}</th><th>Stage</th><th>{who}</th></tr></thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.id}>
                  <td>
                    <SlideText><Link className="inv-td-society" to={`/units/${r.id}`}>{r.society} · {flatName(r)}</Link></SlideText>
                    <SlideText className="un-sub">{[r.id, r.city, r.micro_market].filter(Boolean).join(' · ')}</SlideText>
                  </td>
                  <td><SlideText>{[formatDateCompact(r.date), r.time].filter(Boolean).join(', ')}</SlideText></td>
                  <td><Stage stage={r.stage} /></td>
                  <td><SlideText>{r.who || '—'}</SlideText></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {count > items.length && <Link className="btn-link hm-all" to={link(page, filters, city)}>See all {fmtN(count)}</Link>}
    </div>
  );
}

function Month({ rows, today }) {
  const day = Number(today.slice(8));
  const cell = ([now, before]) => <><strong>{fmtN(now)}</strong> <span className="un-sub">vs {fmtN(before)}</span></>;
  return (
    <div className="card-block hm-card">
      <h3>This month vs last month, day 1 to {day}</h3>
      <div className="an-table-wrap">
        <table className="data-table an-table un-strict">
          <thead><tr><th>Source</th><th>New flats</th><th>Visits done</th><th>Tokens requested</th><th>Open now</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.channel} className={r.channel === 'Total' ? 'an-total' : ''}>
                <td>{r.channel}</td><td>{cell(r.new)}</td><td>{cell(r.visits)}</td><td>{cell(r.tokens)}</td><td><strong>{fmtN(r.open)}</strong></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function Home() {
  const [params, set] = useFilters();
  const nav = useNavigate();
  const city = params.get('city') || '';
  const { data, error } = useGet(`/api/home?${new URLSearchParams({ city })}`);
  return (
    <>
      <CityStrip params={params} set={set} />
      {!data || error ? <PageState error={error} label="Loading home" /> : (
        <>
          <StageBoxes data={data} params={params} set={({ stage }) => nav(link('/pipeline', stage ? { stage } : {}, city))} openOnly />
          <div className="un-cols hm-cols">
            <Today queues={data.queues} city={city} />
            <div className="card-block hm-card hm-attention">
              <h3>Needs attention</h3>
              {data.attention.map((a) => (
                <Link key={a.key} className="stat-row hm-row" to={link(`/${a.page}`, a.filters, city)}>
                  <span className="sr-lbl"><SlideText>{ATTENTION[a.key]}</SlideText></span>
                  <span className="sr-num">{fmtN(a.count)}</span>
                </Link>
              ))}
            </div>
          </div>
          <Month rows={data.month} today={data.today} />
        </>
      )}
    </>
  );
}
