import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import PageState from '../components/PageState.jsx';
import SlideTabs from '../components/SlideTabs.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import Pager from '../components/units/Pager.jsx';
import SortHead from '../components/units/SortHead.jsx';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import { STAGE_DOT_COLOR as DOT, formatDateShort, formatPrice } from '../utils/format.js';
import useGet from '../utils/useGet.js';

// Read-only: paying and approving bills happen in Transaction Management. Steps are explained in backend/services/payouts.py.
const STATUS = {
  ready: ['To pay', DOT.rejected], approval: ['Bill in approval', DOT.follow_up], bill: ['Bill awaited', DOT.call_not_received], keys: ['Keys pending', DOT.visit_scheduled],
  upcoming: ['Upcoming', DOT.pipeline], paid: ['Paid', DOT.qualified], offline: ['Before 18 Sep', DOT.cancelled_post_token],
};
const SINCE = { ready: 'approved', approval: 'sent', bill: 'can bill', keys: 'AMA', offline: 'reached' };
const MILESTONE = { ama: 'AMA', registry: 'Registry' };
const FILTERS = {
  fields: [
    { type: 'pills', key: 'milestone', label: 'Payable at', many: true, options: Object.entries(MILESTONE) },
    { type: 'pills', key: 'range', label: 'Payment date', fallback: 'all', options: [['all', 'Any'], ['week', 'This week'], ['last_week', 'Last week'], ['month', 'This month'], ['custom', 'Custom']] },
    { type: 'range', keys: ['from', 'to'], label: 'Custom dates', input: 'date', when: (f) => f.range === 'custom' },
  ],
};
const rupees = (n) => (n ? `₹${Math.round(n).toLocaleString('en-IN')}` : '—');

function Partner({ r }) {
  return (
    <>
      <SlideText>{r.cp_code ? <Link className="inv-td-society" to={`/partners/${r.cp_code}`}>{r.cp_name}</Link> : r.cp_name}</SlideText>
      <SlideText className="un-sub">{r.cp_code || r.cp_phone}</SlideText>
    </>
  );
}

const DEAL_COLS = [['flat', 'Flat', null], ['cp', 'Partner', 170], [null, 'Payable at', 104], ['amount', 'After TDS', 116, true, 'desc'], [null, 'Status', 150], ['since', 'Since', 116], [null, 'Bill', 142], ['paid', 'Payment', 168, false, 'desc']];
function Deals({ rows }) {
  return rows.map((r) => (
    <tr key={`${r.id}-${r.milestone}`} className="inv-row pf-row">
      <td>
        <SlideText>{r.unit_id ? <Link className="inv-td-society" to={`/units/${r.unit_id}`}>{r.society} · {r.unit}</Link> : `${r.society} · ${r.unit}`}</SlideText>
        <SlideText className="un-sub">{[r.id, r.city].filter(Boolean).join(' · ')}</SlideText>
      </td>
      <td><Partner r={r} /></td>
      <td>{MILESTONE[r.milestone]}</td>
      <td className="inv-td-num"><strong>{rupees(r.amount)}</strong></td>
      <td>
        <SlideText><span className="stage-dot" style={{ background: STATUS[r.status][1] }} />{r.status === 'offline' ? 'Billed offline' : STATUS[r.status][0]}</SlideText>
        {r.days != null && r.status !== 'offline' && <SlideText className="un-sub">{r.days === 0 ? 'today' : `${r.days} day${r.days === 1 ? '' : 's'}`}</SlideText>}
      </td>
      <td>{r.since ? <><SlideText>{formatDateShort(r.since)}</SlideText><SlideText className="un-sub">{r.milestone === 'registry' && r.status !== 'ready' && r.status !== 'approval' ? 'registry' : SINCE[r.status]}</SlideText></> : '—'}</td>
      <td>{r.invoice_no ? <SlideText>{r.invoice_no}</SlideText> : r.rejected ? <SlideText className="an-bad">Rejected</SlideText> : r.form8 ? 'Form 8' : '—'}</td>
      <td>{r.status === 'paid' ? <><SlideText>{r.paid_on ? formatDateShort(r.paid_on) : 'No date'}</SlideText>{r.reference && <SlideText className="un-sub">{r.reference}</SlideText>}</> : '—'}</td>
    </tr>
  ));
}

const CP_STEPS = Object.keys(STATUS).filter((k) => k !== 'offline');
const CP_COLS = [['cp', 'Partner', null], ['deals', 'Deals', 86, true, 'desc'], ...CP_STEPS.map((k) => [k, STATUS[k][0], k === 'approval' ? 146 : 124, true, 'desc']), ['last_paid', 'Last payment', 132, false, 'desc']];
function Partners({ rows }) {
  return rows.map((r) => (
    <tr key={r.cp_phone} className="inv-row pf-row">
      <td><Partner r={r} /></td>
      <td className="inv-td-num">{r.deals}</td>
      {CP_STEPS.map((s) => <td key={s} className="inv-td-num">{rupees(r[s])}</td>)}
      <td>{r.last_paid ? formatDateShort(r.last_paid) : '—'}</td>
    </tr>
  ));
}

export default function Payouts() {
  const [params, set] = useFilters();
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);
  const view = params.get('view') === 'partners' ? 'partners' : 'deals';
  const { data, error } = useGet(`/api/payouts?${params}`);
  const picked = (params.get('status') || '').split('|').filter(Boolean);
  const box = (key, label, b, on, onClick, color) => (
    <button key={key} type="button" aria-pressed={on} className={`count-pill po-box ${on ? 'count-pill-active' : ''}`} onClick={onClick} {...slideOnHover}>
      <div className="num" style={{ color }}>{b.amount ? formatPrice(b.amount) : '₹0'}</div><SlideText passive className="lbl">{`${label.toUpperCase()} · ${b.count.toLocaleString('en-IN')}`}</SlideText>
    </button>
  );
  return (
    <>
      {slot && createPortal(
        <SlideTabs className="view-toggle">
          <button type="button" className={view === 'deals' ? 'on' : ''} onClick={() => set({ view: '', sort: '' })}>Deals</button>
          <button type="button" className={view === 'partners' ? 'on' : ''} onClick={() => set({ view: 'partners', sort: '', status: picked.filter((x) => x !== 'offline').join('|') })}>Partners</button>
        </SlideTabs>, slot)}
      {error || !data ? <PageState error={error} label="Loading CP payouts" /> : (
        <>
          <Toolbar params={params} set={set} filters={FILTERS} placeholder="Search society, unit, ID, partner, CP code, bill, UTR" />
          <div className="stage-counts un-boxes">
            <div className="stage-pills">
              {data.boxes.filter((b) => view === 'deals' || b.status !== 'offline').map((b) => box(b.status, STATUS[b.status][0], b, picked.includes(b.status),
                () => set({ status: (picked.includes(b.status) ? picked.filter((x) => x !== b.status) : [...picked, b.status]).join('|') }), STATUS[b.status][1]))}
            </div>
          </div>
          <Pager data={data} set={set} />
          {!data.items.length ? <div className="card-block"><div className="empty-state">No payouts match these filters.</div></div> : (
            <div className="inv-table-wrap">
              <table className="inv-table un-table">
                <SortHead cols={data.view === 'partners' ? CP_COLS : DEAL_COLS} sort={params.get('sort')} fallback=":" onSort={(sort) => set({ sort })} />
                <tbody>{data.view === 'partners' ? <Partners rows={data.items} /> : <Deals rows={data.items} />}</tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
