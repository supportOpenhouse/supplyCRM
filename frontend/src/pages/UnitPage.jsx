import { useNavigate, useParams } from 'react-router-dom';
import NoteText from '../components/NoteText.jsx';
import SlideText from '../components/SlideText.jsx';
import TokenDecision from '../components/TokenDecision.jsx';
import TruckLoader from '../components/TruckLoader.jsx';
import { IconCheck, IconChevron } from '../components/icons.jsx';
import { Sources, Stage, STAGE_COLOR, flatName } from '../components/units/bits.jsx';
import { LeadTabs, LeadTools } from '../components/units/UnitDropdown.jsx';
import { formatDateCompact, formatDateShort, formatPrice, variation } from '../utils/format.js';
import useGet from '../utils/useGet.js';

const when = (iso) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: '2-digit', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
const pct = (v) => (v == null || v === '' ? '—' : `${v}%`);
const days = (v) => (v == null ? '—' : `${v} days`);

const Field = ({ label, children }) => <div className="field-row"><span className="field-lbl">{label}</span><span className="field-val">{children ?? '—'}</span></div>;
const Tile = ({ label, value, sub }) => (
  <div className="stat-tile an-kpi"><span className="st-lbl">{label}</span><span className="st-num">{value}</span>{sub && <span className="an-kpi-sub">{sub}</span>}</div>
);

function Steps({ items }) {
  return (
    <ol className="un-steps">
      {items.map((s) => (
        <li key={s.label} className={s.state} aria-current={s.state === 'now' ? 'step' : undefined}>
          <strong>{s.label}</strong>{s.sub && <small>{s.sub}</small>}
        </li>
      ))}
    </ol>
  );
}

function Activity({ items }) {
  if (!items.length) return <div className="empty-state">No activity yet.</div>;
  return (
    <ul className="note-list un-activity">
      {items.map((e, i) => (
        <li className="note-item" key={`${e.at}-${i}`}>
          <div className="note-body">
            <div className="note-meta"><strong>{e.title}</strong></div>
            {e.text && <div className="note-text"><NoteText text={e.text} /></div>}
            <div className="note-time">{[when(e.at), e.who, e.source].filter(Boolean).join(' · ')}</div>
          </div>
        </li>
      ))}
    </ul>
  );
}

function SourcesTable({ rows, linked }) {
  return (
    <div className="an-table-wrap">
      <table className="data-table un-strict src-table">
        <thead><tr><th aria-label="Linked" /><th>Source</th><th>Record</th><th>Received</th><th>Ask</th><th>RM</th><th>Outcome</th></tr></thead>
        <tbody>
          {rows.map((r) => {
            const on = !!linked?.ref && r.ref === linked.ref;
            return (
              <tr key={r.ref} className={on ? 'src-on' : ''}>
                <td><span className={`src-dot ${on ? 'src-dot-on' : ''}`} role="img" aria-label={on ? 'Linked to this unit' : 'Not linked'}>{on && <IconCheck size={11} />}</span></td>
                <td>{r.cp_code ? <>{r.cp_code}<SlideText className="un-sub">{r.cp_name}</SlideText></> : r.channel}</td>
                <td><SlideText>{r.ref}</SlideText>{r.visits.length > 0 && <SlideText className={on ? 'un-sub src-tag' : 'un-sub'}>{on ? 'Linked' : `Earlier visit ${r.visits.join(', ')}`}</SlideText>}</td>
                <td><SlideText>{formatDateShort(r.at)}</SlideText></td><td>{formatPrice(r.ask)}</td><td><SlideText>{r.owner || '—'}</SlideText></td>
                <td>{r.dup ? <SlideText>Duplicate</SlideText> : <Stage stage={r.stage} detail={r.detail} />}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// One line above the table: which source this unit is attached to right now.
function LinkedSource({ u }) {
  const src = u.sources.find((s) => s.ref === u.linked?.ref);
  if (!u.linked) return <div className="src-banner src-none">No source linked yet: no visit booked</div>;
  if (!src) return <div className="src-banner src-none">Visit {u.linked.visit} has no matching lead or CP submission</div>;
  return (
    <div className="src-banner">
      <span className="src-dot src-dot-on"><IconCheck size={11} /></span>
      <span><strong>{src.cp_code ? `${src.cp_code} · ${src.cp_name}` : 'Direct'}</strong> is the linked source · {src.ref} → {u.linked.visit}</span>
    </div>
  );
}

// The page's own two tabs. The rest are the lead's, shared with the Supply Tracker's dropdown (LeadTabs).
function Overview({ u, open }) {
  const gap = u.ask ? variation(u.ask, u.oh_price) : null;
  const cps = u.sources.filter((s) => s.cp_code);
  return (
    <div className="un-cols">
      <div>
        <div className="card-block">
          <h3>Pricing</h3>
          <div className="an-kpis un-kpis">
            <Tile label="Seller ask" value={formatPrice(u.ask)} />
            <Tile label="OH price" value={formatPrice(u.oh_price)} sub={u.oh_price && u.area ? `₹${Math.round(u.oh_price / u.area).toLocaleString('en-IN')} / sqft` : null} />
            <Tile label="Ask vs OH" value={gap ? gap.label : '—'} />
            <Tile label="Our offer" value={formatPrice(u.offer)} />
          </div>
        </div>
        <div className="card-block">
          <h3>Sources · {u.sources.length}</h3>
          {u.sources.length ? <><LinkedSource u={u} /><SourcesTable rows={u.sources} linked={u.linked} /></> : <div className="empty-state">Booked straight in the Forms app.</div>}
        </div>
      </div>
      <div>
        <div className="card-block">
          <h3>People</h3>
          <Field label="POC">{u.owner}</Field>
          <Field label="Seller">{u.seller || '—'}{u.phone && <> · <a className="inv-link" href={`tel:+91${u.phone}`}>{u.phone}</a></>}</Field>
          {cps[0] && <Field label="First CP">{cps[0].cp_name} ({cps[0].cp_code}){cps[0].cp_phone && <> · <a className="inv-link" href={`tel:+91${cps[0].cp_phone}`}>{cps[0].cp_phone}</a></>}</Field>}
          <Field label="Next follow-up">{formatDateShort(u.follow_up)}</Field>
        </div>
        <div className="card-block">
          <h3>Latest activity</h3>
          <Activity items={u.activity.slice(0, 5)} />
          {u.activity.length > 5 && <button type="button" className="btn-link" onClick={() => open('timeline')}>See all {u.activity.length}</button>}
        </div>
      </div>
    </div>
  );
}

function Closure({ u, onDecided }) {
  const t = u.closure?.terms;
  const decidable = u.tk?.token && u.tk.uid === u.closure?.uid;      // the request mail has gone out: the Tracker's own bucket is set
  return (
    <div className="card-block">
      <h3>Closure{u.closure ? ` · ${u.closure.uid}` : ''}</h3>
      {!u.closure ? <div className="empty-state">No token requested yet.</div> : (
        <>
          <Steps items={u.closure.steps.map((s) => ({ label: s.form, sub: `${s.label}${s.at ? ` · ${formatDateCompact(s.at)}` : ''}`, state: s.at ? 'done' : '' }))} />
          <div className="un-fields">
            <Field label="Token approval">{{ approved: 'Approved', not_approved: 'Not approved' }[u.closure.approval.decision] || 'No decision recorded'}{u.closure.approval.at && ` · ${u.closure.approval.by}, ${formatDateShort(u.closure.approval.at)}`}</Field>
            <Field label="Guaranteed sale price">{formatPrice(t.guaranteed_sale_price)}</Field>
            <Field label="Token">{formatPrice(t.deal_token_amount)}</Field>
            <Field label="Performance guarantee">{formatPrice(t.performance_guarantee)}</Field>
            <Field label="Total deposit">{formatPrice(t.total_deposit)}</Field>
            <Field label="Refundable deposit">{formatPrice(t.refundable_deposit)}</Field>
            <Field label="Initial period">{days(t.initial_period)}</Field>
            <Field label="Grace period">{days(t.grace_period)}</Field>
            <Field label="Registry">{t.registry_status || '—'}</Field>
            <Field label="Occupancy">{t.occupancy_status || '—'}</Field>
            <Field label="Brokerage at AMA">{pct(t.brokerage_ama_signed)}</Field>
            <Field label="Brokerage at registry">{pct(t.brokerage_registry)}</Field>
          </div>
          {decidable && <TokenDecision key={u.closure.approval.decision} uid={u.closure.uid} decision={u.closure.approval.decision} terms={t} onDone={onDecided} />}
        </>
      )}
    </div>
  );
}

function Flat({ id }) {
  const nav = useNavigate();
  const lead = useGet(`/api/units/${encodeURIComponent(id)}`, true);
  const u = lead.data;
  const back = <button type="button" className="btn-link un-back" onClick={() => (window.history.state?.idx > 0 ? nav(-1) : nav('/units'))}><span><IconChevron size={14} /></span> Back</button>;
  if (!u) return lead.error ? <>{back}<div className="banner">{lead.error}</div></> : <div className="loader-block"><TruckLoader label="Loading the flat" /></div>;

  const at = u.stages.indexOf(u.stage);
  return (
    <>
      {back}
      <div className="page-head un-head">
        <div>
          <h2>{u.society} · {flatName(u)}</h2>
          <div className="ph-sub">
            {[u.id, u.city, u.micro_market, u.tier && `L${u.tier}`, u.bhk && `${u.bhk} BHK`, u.area && `${Math.round(u.area).toLocaleString('en-IN')} sqft`, u.floor && `Floor ${u.floor}`].filter(Boolean).join(' · ')}
            {' '}<Sources u={u} />
          </div>
        </div>
        <LeadTools u={u} onChange={lead.reload} />
      </div>

      <div className="card-block">
        <div className="un-stage-line">
          <span><span className="stage-dot stage-dot-lg" style={{ background: STAGE_COLOR[u.stage] }} /><strong>{u.stage}</strong>{u.detail && ` · ${u.detail}`}</span>
          <span className="muted">{u.days} days in stage · opened {formatDateShort(u.opened_at)}</span>
        </div>
        {at >= 0 && <Steps items={u.stages.map((s, i) => ({ label: s, state: i < at ? 'done' : i === at ? 'now' : '' }))} />}
      </div>

      <LeadTabs id={u.id} lead={lead} overview={(open) => <Overview u={u} open={open} />} closure={<Closure u={u} onDecided={lead.reload} />} />
    </>
  );
}

// Another flat starts fresh: its own data, on its first tab.
export default function UnitPage() {
  const { ref } = useParams();
  return <Flat key={ref} id={ref} />;
}
