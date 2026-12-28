import { useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { IconClose } from '../components/icons.jsx';
import PageState from '../components/PageState.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import TokenDecision from '../components/TokenDecision.jsx';
import Pager from '../components/units/Pager.jsx';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import { Sources, Stage, flatName } from '../components/units/bits.jsx';
import { STAGE_DOT_COLOR as DOT, formatDateShort, formatPrice, variation } from '../utils/format.js';
import useGet from '../utils/useGet.js';
import { useModalExit } from '../utils/useModalExit.js';

const QUEUE = {
  waiting: ['Waiting', DOT.follow_up], moved_on: ['Moved on, no decision', DOT.visit_cancelled],
  approved: ['Approved', DOT.qualified], not_approved: ['Sent back', DOT.rejected],
};
const FILTERS = {
  optionsUrl: '/api/approvals/options',
  fields: [
    { type: 'pills', key: 'range', label: 'Requested', fallback: 'all', options: [['today', 'Today'], ['week', 'This week'], ['last_week', 'Last week'], ['month', 'This month'], ['all', 'Any date'], ['custom', 'Custom']] },
    { type: 'pills', key: 'source', label: 'Source', options: 'sources', many: true },
    { type: 'range', keys: ['from', 'to'], label: 'Custom dates', input: 'date', when: (f) => f.range === 'custom' },
    { type: 'pick', key: 'owner', label: 'POC', options: 'owners', placeholder: 'Pick POCs…' },
  ],
};
// 'rahool@openhouse.in' or 'Saransh Khera' (older rows) → a readable name
const person = (v) => (v || '').split('@')[0].split('.').map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
const days = (n) => `${n} day${n === 1 ? '' : 's'}`;
const pct = (v) => (v == null || v === '' ? null : `${v}%`);
const money = (v) => (v == null || v === '' ? null : formatPrice(v));
const Field = ({ label, children }) => <div className="field-row"><span className="field-lbl">{label}</span><span className="field-val"><SlideText>{children || '—'}</SlideText></span></div>;
const Paper = ({ ok, children }) => <span className={`city-chip ${ok ? 'mr-strong' : 'un-warn'}`}>{children}</span>;

function Request({ r, onClose: rawClose, onDecided }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const t = r.terms;
  const gap = t.guaranteed_sale_price ? variation(t.guaranteed_sale_price, r.oh_price) : null;
  return createPortal(
    <div className={backdropClass} onClick={onClose}>
    <div className="modal ap-modal" role="dialog" aria-modal="true" aria-label={`Token request, ${r.society} ${flatName(r)}`} onClick={(e) => e.stopPropagation()}>
      <div className="modal-head-row ap-head">
        <h3>{r.society} · {flatName(r)}</h3>
        <button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
      </div>
      <div className="ap-sub muted">{[r.uid, r.city, r.bhk && `${r.bhk} BHK`, r.area && `${Math.round(r.area).toLocaleString('en-IN')} sqft`, r.floor && `Floor ${r.floor}`].filter(Boolean).join(' · ')}</div>
      <div className="ap-prices">
        <div><span className="field-lbl">Seller ask</span><strong>{formatPrice(r.ask)}</strong></div>
        <div><span className="field-lbl">OH price</span><strong>{formatPrice(r.oh_price)}</strong></div>
        <div><span className="field-lbl">Sale price{gap ? ` · ${gap.label} vs OH` : ''}</span><strong>{formatPrice(t.guaranteed_sale_price)}</strong></div>
      </div>
      <div className="ap-terms">
        <Field label="Token">{money(t.deal_token_amount)}</Field>
        <Field label="Performance guarantee">{money(t.performance_guarantee)}</Field>
        <Field label="Total deposit">{money(t.total_deposit)}</Field>
        <Field label="Refundable deposit">{money(t.refundable_deposit)}</Field>
        <Field label="Initial period">{t.initial_period != null && `${t.initial_period} days`}</Field>
        <Field label="Grace period">{t.grace_period != null && `${t.grace_period} days`}</Field>
        <Field label="Brokerage at AMA">{pct(t.brokerage_ama_signed)}</Field>
        <Field label="Brokerage at registry">{pct(t.brokerage_registry)}</Field>
        <Field label="Registry">{t.registry_status}</Field>
        <Field label="Occupancy">{t.occupancy_status}</Field>
        <Field label="Requested by">{r.requested_by || r.owner}</Field>
        <Field label="Channel partner">{r.cp_code && [r.cp_code, r.cp_name].filter(Boolean).join(' · ')}</Field>
      </div>
      <div className="un-chips ap-papers">
        <Paper ok={r.papers.kyc}>{r.papers.kyc ? 'KYC uploaded' : 'No KYC'}</Paper>
        <Paper ok={r.papers.cheque}>{r.papers.cheque ? 'Cheque uploaded' : 'No cheque'}</Paper>
        {r.papers.loan && <span className="city-chip">Loan: {String(r.papers.loan)}</span>}
      </div>
      {r.token_remarks && <Field label="Remarks on the request">{r.token_remarks}</Field>}
      {r.decision && (
        <div className="ap-decided"><strong>{QUEUE[r.decision][0]}</strong> by {person(r.decided_by)}, {formatDateShort(r.decided_at)}{r.remark && <div className="note-text">{r.remark}</div>}</div>
      )}
      <TokenDecision key={r.decision} uid={r.uid} decision={r.decision} terms={t} onDone={onDecided} />
      <Link className="btn-link ap-open" to={`/units/${r.uid}`}>Open the unit page</Link>
    </div>
    </div>, document.body);
}

const COLS = [['Flat', null], ['Source', 140], ['Seller ask', 98, true], ['OH price', 98, true], ['Sale price', 98, true], ['vs OH', 78, true], ['POC', 126], ['Requested', 122], ['Now at', 136]];

export default function Approvals() {
  const [params, set] = useFilters();
  const { data, error, reload } = useGet(`/api/approvals?${params}`);
  const [open, setOpen] = useState(null);
  const queue = params.get('queue') || 'waiting';

  if (!data || error) return <PageState error={error} label="Loading token requests" />;
  const current = data.items.find((r) => r.uid === open);
  return (
    <>
      <Toolbar params={params} set={set} filters={FILTERS} placeholder="Search society, unit, ID, phone, CP code" />
      <div className="stage-counts un-boxes">
        <div className="stage-pills">
          {data.boxes.map((b) => (
            <button key={b.queue} type="button" aria-pressed={queue === b.queue} className={queue === b.queue ? 'count-pill count-pill-active' : 'count-pill'} onClick={() => set({ queue: b.queue === 'waiting' ? '' : b.queue })} {...slideOnHover}>
              <div className="num" style={{ color: QUEUE[b.queue][1] }}>{b.count.toLocaleString('en-IN')}</div><SlideText passive className="lbl">{QUEUE[b.queue][0].toUpperCase()}</SlideText>
            </button>
          ))}
        </div>
      </div>
      <Pager data={data} set={set} />
      {!data.items.length ? <div className="card-block"><div className="empty-state">No token requests here.</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table">
            <colgroup>{COLS.map(([l, w]) => <col key={l} style={w ? { width: w } : undefined} />)}</colgroup>
            <thead><tr>{COLS.map(([l, , right]) => <th key={l} className={`inv-th ${right ? 'inv-th-right' : ''}`}>{l}</th>)}</tr></thead>
            <tbody>
              {data.items.map((r) => {
                const gap = r.terms.guaranteed_sale_price ? variation(r.terms.guaranteed_sale_price, r.oh_price) : null;
                return (
                  <tr key={r.uid} className="inv-row" tabIndex={0} onClick={() => setOpen(r.uid)} onKeyDown={(e) => { if (e.key === 'Enter') setOpen(r.uid); }}>
                    <td><SlideText className="inv-td-society">{r.society} · {flatName(r)}</SlideText><SlideText className="un-sub">{[r.uid, r.city, r.bhk && `${r.bhk} BHK`].filter(Boolean).join(' · ')}</SlideText></td>
                    <td><SlideText><Sources u={r} /></SlideText></td>
                    <td className="inv-td-num">{formatPrice(r.ask)}</td><td className="inv-td-num">{formatPrice(r.oh_price)}</td>
                    <td className="inv-td-num"><strong>{formatPrice(r.terms.guaranteed_sale_price)}</strong></td>
                    <td className={`inv-td-num ${gap?.sign === 'pos' ? 'an-bad' : gap?.sign === 'neg' ? 'an-good' : ''}`}>{gap ? gap.label : '—'}</td>
                    <td><SlideText>{r.owner || '—'}</SlideText></td>
                    <td><SlideText>{formatDateShort(r.requested_at)}</SlideText><SlideText className="un-sub">{r.queue === 'waiting' ? `waiting ${days(r.days)}` : r.decided_at ? `after ${days(r.days)}` : 'no decision'}</SlideText></td>
                    <td><Stage stage={r.stage} detail={r.detail} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {current && <Request key={current.uid} r={current} onClose={() => setOpen(null)} onDecided={reload} />}
    </>
  );
}
