import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import PageState from '../components/PageState.jsx';
import SlideTabs from '../components/SlideTabs.jsx';
import SlideText from '../components/SlideText.jsx';
import { IconCheck, IconChevron } from '../components/icons.jsx';
import Pager from '../components/units/Pager.jsx';
import { Stage, flatName } from '../components/units/bits.jsx';
import { formatDateShort, formatPrice } from '../utils/format.js';
import useGet from '../utils/useGet.js';
import { PARTNER_STATUS } from './Partners.jsx';

const SIZE = 50;
const CALL = { out: 'Outgoing', in: 'Incoming', missed: 'Missed', rejected: 'Declined', blocked: 'Blocked', other: 'Other' };
const when = (iso) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
const talk = (s) => (s > 0 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` : '—');

const SHOW = [['all', 'ALL', () => true], ['open', 'Flat open', (s) => s.state === 'open'], ['linked', 'Linked to them', (s) => s.linked], ['dup', 'Repeats', (s) => s.dup]];

function Submissions({ rows }) {
  const [show, setShow] = useState('all');
  const [page, setPage] = useState(1);
  const list = useMemo(() => rows.filter(SHOW.find(([k]) => k === show)[2]), [rows, show]);
  const pages = Math.max(1, Math.ceil(list.length / SIZE));
  const items = list.slice((page - 1) * SIZE, page * SIZE);
  return (
    <>
      <div className="toolbar">
        {SHOW.map(([k, l, test]) => (
          <button key={k} type="button" aria-pressed={show === k} className={show === k ? 'pill pill-on' : 'pill'} onClick={() => { setShow(k); setPage(1); }}>{l} {rows.filter(test).length.toLocaleString('en-IN')}</button>
        ))}
      </div>
      <Pager data={{ items, total: list.length, page, pages, page_size: SIZE }} set={({ page: p }) => setPage(Number(p) || 1)} />
      {!items.length ? <div className="card-block"><div className="empty-state">Nothing here.</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table">
            <colgroup><col /><col style={{ width: 120 }} /><col style={{ width: 100 }} /><col style={{ width: 130 }} /><col style={{ width: 170 }} /><col style={{ width: 160 }} /><col style={{ width: 150 }} /></colgroup>
            <thead><tr>{['Flat', 'Sent', 'Ask', 'RM', 'Their submission', 'Flat is now', 'Linked source'].map((h) => <th key={h} className="inv-th">{h}</th>)}</tr></thead>
            <tbody>
              {items.map((s) => (
                <tr key={s.ref} className="mr-done">
                  <td><SlideText><Link className="inv-td-society" to={`/units/${s.id}`}>{s.society} · {flatName(s)}</Link></SlideText><SlideText className="un-sub">{[s.ref, s.city, s.bhk && `${s.bhk} BHK`].filter(Boolean).join(' · ')}</SlideText></td>
                  <td>{formatDateShort(s.at)}</td><td>{formatPrice(s.ask)}</td><td><SlideText>{s.rm || '—'}</SlideText></td>
                  <td>{s.dup ? <SlideText>Repeat of a known flat</SlideText> : <Stage stage={s.outcome} detail={s.outcome_detail} />}</td>
                  <td><Stage stage={s.stage} detail={s.detail} /></td>
                  <td>{s.linked ? <span className="city-chip src-linked"><IconCheck size={11} />This one</span> : <span className="muted">{s.other_linked ? 'Another source' : '—'}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function Calls({ rows }) {
  if (!rows.length) return <div className="card-block"><div className="empty-state">No calls with the supply team yet.</div></div>;
  return (
    <div className="inv-table-wrap">
      <table className="inv-table un-table pt-calls">
        <thead><tr>{['When', 'Call', 'RM', 'Talk time'].map((h) => <th key={h} className="inv-th">{h}</th>)}</tr></thead>
        <tbody>{rows.map((c, i) => <tr key={`${c.started_at}-${i}`} className="mr-done"><td>{when(c.started_at)}</td><td>{CALL[c.call_type] || c.call_type}</td><td><SlideText>{c.rm}</SlideText></td><td>{talk(c.duration_seconds)}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

const Tile = ({ label, value, sub }) => <div className="stat-tile an-kpi"><span className="st-lbl">{label}</span><span className="st-num">{value.toLocaleString('en-IN')}</span>{sub && <span className="an-kpi-sub">{sub}</span>}</div>;

export default function PartnerPage() {
  const { code } = useParams();
  const nav = useNavigate();
  const { data: p, error } = useGet(`/api/partners/${encodeURIComponent(code)}`);
  const [tab, setTab] = useState('subs');
  const back = <button type="button" className="btn-link un-back" onClick={() => (window.history.state?.idx > 0 ? nav(-1) : nav('/partners'))}><span><IconChevron size={14} /></span> Back</button>;
  if (!p || error) return <>{error && back}<PageState error={error} label="Loading the partner" /></>;
  const pct = (a, b) => (b ? `${Math.round((a / b) * 100)}%` : null);
  return (
    <>
      {back}
      <div className="page-head">
        <div>
          <h2>{p.name || p.code}</h2>
          <div className="ph-sub">
            {[p.code, p.company, p.city, p.rm ? `RM ${p.rm}` : 'No active RM', p.kyc === 'approved' && 'KYC approved', `registered ${formatDateShort(p.registered_at)}`].filter(Boolean).join(' · ')}
            {p.phone && <> · <a className="inv-link" href={`tel:+91${p.phone}`}>{p.phone}</a></>}
          </div>
        </div>
        <div className="page-head-spacer" />
        <span className="stage-inline-main"><span className="stage-dot stage-dot-lg" style={{ background: PARTNER_STATUS[p.status][1] }} />{PARTNER_STATUS[p.status][0]}</span>
      </div>
      <div className="an-kpis pt-kpis">
        <Tile label="Submitted" value={p.subs} sub={`${p.flats.toLocaleString('en-IN')} flats · ${p.subs_30d} in 30d`} />
        <Tile label="Repeats" value={p.dups} sub={p.subs ? `${pct(p.dups, p.subs)} of submissions` : null} />
        <Tile label="In play" value={p.in_play} sub="open flats" />
        <Tile label="Visits done" value={p.visits} sub={pct(p.visits, p.flats) && `${pct(p.visits, p.flats)} of flats`} />
        <Tile label="Tokens" value={p.tokens} sub={pct(p.tokens, p.visits) && `${pct(p.tokens, p.visits)} of visits`} />
        <Tile label="Won" value={p.won} sub="AMA signed or later" />
        <Tile label="Calls, 30 days" value={p.calls_30d} sub={p.last_call ? `last ${formatDateShort(p.last_call)}` : 'none yet'} />
      </div>
      <div className="toolbar">
        <SlideTabs className="city-tabs">
          {[['subs', `Submissions · ${p.subs.toLocaleString('en-IN')}`], ['calls', 'Calls']].map(([k, l]) => <button key={k} type="button" className={`tab ${tab === k ? 'tab-active' : ''}`} onClick={() => setTab(k)}>{l}</button>)}
        </SlideTabs>
      </div>
      {tab === 'subs' ? <Submissions key={p.code} rows={p.submissions} /> : <Calls rows={p.calls} />}
    </>
  );
}
