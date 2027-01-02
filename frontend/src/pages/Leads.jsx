import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { api } from '../api/client.js';
import RecordingPlayer from '../direct/components/RecordingPlayer.jsx';
import { formatPrice } from '../utils/format.js';
import useGet from '../utils/useGet.js';
import '../leads.css';

// The Leads page (docs/leads-section-plan.md, step 1: read-only). Direct, scraper and CP leads in one list, in the lead stages of the
// Supply OS prototype; the server maps each portal's stage (backend/services/leads.py).

const TONE = { lead: 'lead', active: 'lead', cnr: 'lead', follow_up: 'lead', qualified: 'lead', visit_scheduled: 'visit', post_visit: 'post', rejected: 'x', visit_cancelled: 'x' };
const NEXT = { lead: 'Log first call', active: 'Qualify lead', cnr: 'Call again', follow_up: 'Qualify lead', qualified: 'Schedule visit', visit_scheduled: 'Visit', post_visit: 'In closure', rejected: 'Closed', visit_cancelled: 'Reschedule or close' };
const LABEL = { lead: 'Lead', active: 'Active lead', qualified: 'Qualified', cnr: 'Call not received', follow_up: 'Follow up', visit_scheduled: 'Visit scheduled', post_visit: 'Post visit', rejected: 'Rejected', visit_cancelled: 'Visit cancelled' };
const QUESTIONS = [
  ['ask', 'Asking price (₹ L)', 'num'],
  ['loc', 'Where the seller lives', ['In the property', 'Same city', 'Other city', 'NRI']],
  ['urg', 'Urgency to sell', ['Immediate · within 30 days', '1–3 months', '3–6 months', 'Just exploring']],
  ['occ', 'Occupancy', ['Self-occupied', 'Tenant', 'Vacant']],
  ['loan', 'Loan on property', ['No loan', 'Loan · closure needed']],
  ['why', 'Reason for selling', ['Upgrading', 'Relocating', 'Investment exit', 'Financial need', 'Other']],
];
const NOT_YET = 'Saving comes in the next step of the build: this page is read-only for now.';

const IST = { timeZone: 'Asia/Kolkata' };
const day0 = (t) => new Date(new Date(t).toLocaleDateString('en-CA', IST)).getTime();
const fd = (t) => (t ? new Date(t).toLocaleDateString('en-IN', { ...IST, day: 'numeric', month: 'short' }) : '—');
const fdw = (t) => new Date(t).toLocaleDateString('en-IN', { ...IST, weekday: 'short', day: 'numeric', month: 'short' }).toUpperCase();
const tm = (t) => new Date(t).toLocaleTimeString('en-IN', { ...IST, hour: 'numeric', minute: '2-digit' });
const rel = (t) => {
  const d = Math.round((day0(t) - day0(Date.now())) / 864e5);
  return d === 0 ? 'Today' : d === -1 ? 'Yesterday' : d === 1 ? 'Tomorrow' : fd(t);
};
const mmss = (s) => `${Math.floor((s || 0) / 60)}:${String((s || 0) % 60).padStart(2, '0')}`;
const lakhs = (r) => (r ? +(r / 1e5).toFixed(2) : '');

function nextLabel(x) {
  if (x.follow_up && ['lead', 'active', 'cnr', 'follow_up', 'qualified'].includes(x.stage)) {
    return `${day0(x.follow_up) < day0(Date.now()) ? 'Overdue · ' : ''}Follow-up ${rel(x.follow_up)}`;
  }
  if (x.stage === 'visit_scheduled' && x.visit_date) return `Visit ${rel(x.visit_date)}`;
  return NEXT[x.stage];
}

const Chip = ({ stage }) => <span className={`ld-chip ld-${TONE[stage]}`}>{LABEL[stage]}</span>;
const Src = ({ x }) => <><span className={`ld-src ld-src-${x.kind === 'C' ? 'cp' : x.source === 'Scraper' ? 'scr' : 'dir'}`}>{x.source}</span>{x.cp_name && <span className="ld-note"> {x.cp_name}</span>}</>;
const Tier = ({ t }) => (t ? <span className={`ld-tier ld-tier-${String(t).slice(0, 1)}`}>Tier {t}</span> : <span className="ld-note">—</span>);

export default function Leads() {
  const [city, setCity] = useState('All');
  const [q, setQ] = useState('');
  const [typed, setTyped] = useState('');
  const [stage, setStage] = useState('all');
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(null);
  useEffect(() => { const t = setTimeout(() => setQ(typed.trim()), 250); return () => clearTimeout(t); }, [typed]);
  useEffect(() => setPage(1), [city, q, stage]);
  const url = `/api/leads?${new URLSearchParams({ city, q, stage, page })}`;
  const { data, error } = useGet(url);

  return (
    <div className="ld-page">
      <div className="ld-head">
        <div>
          <h1>Leads</h1>
          <p>Qualification stages · direct, CP and scraped leads together, routed to their owner by lead ID</p>
        </div>
      </div>
      <div className="ld-bar">
        <div className="ld-seg" role="group" aria-label="City">
          {['All', ...(data?.cities || [])].map((c) => <button key={c} type="button" aria-pressed={city === c} onClick={() => setCity(c)}>{c}</button>)}
        </div>
        <input className="ld-search" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Search any field, e.g. Gaur City or OHLND5174B" aria-label="Search leads" />
      </div>
      <div className="ld-stages" role="group" aria-label="Stage">
        <button type="button" aria-pressed={stage === 'all'} onClick={() => setStage('all')} className="ld-st ld-st-all"><b>{data?.all ?? '…'}</b><span>All</span></button>
        {(data?.stages || Object.keys(LABEL).map((key) => ({ key, label: LABEL[key], count: null }))).map((s) => (
          <button key={s.key} type="button" aria-pressed={stage === s.key} onClick={() => setStage(s.key)} className={`ld-st ld-${TONE[s.key]}`}>
            <b>{s.count ?? '…'}</b><span>{s.label}</span>
          </button>
        ))}
      </div>
      {error && <div className="ld-error">{error}</div>}
      <div className="ld-note">{data ? `Showing ${data.items.length} of ${data.total}` : 'Loading leads…'}</div>
      <div className="ld-tw">
        <table className="ld-table">
          <thead><tr>
            <th>OH ID</th><th>Source</th><th>City</th><th>Society</th><th>Tier</th><th>BHK</th><th className="num">Floor</th><th className="num">Area</th>
            <th className="num">Asking</th><th className="num">OH price</th><th className="num">Variation</th><th>Stage</th><th>Next</th><th>Seller</th><th>RM</th><th>Created</th>
          </tr></thead>
          <tbody>
            {data?.items.map((x) => {
              const o = open === x.ref;
              return [
                <tr key={x.ref} className={o ? 'ld-open' : ''} aria-expanded={o} onClick={() => setOpen(o ? null : x.ref)}>
                  <td><span className="ld-chev">{o ? '▼' : '▶'}</span><b>{x.ref}</b></td>
                  <td><Src x={x} /></td><td>{x.city}</td><td>{x.society}{x.also.length > 0 && <span className="ld-also" title={`Also: ${x.also.join(', ')}`}>+{x.also.length}</span>}</td>
                  <td><Tier t={x.tier} /></td><td>{x.bhk ? `${x.bhk} BHK` : '—'}</td><td className="num">{x.floor || '—'}</td>
                  <td className="num">{x.area ? `${x.area} sqft` : '—'}</td><td className="num">{formatPrice(x.ask)}</td><td className="num"><b>{formatPrice(x.oh_price)}</b></td>
                  <td className={`num ${x.variation > 8 ? 'ld-dn' : 'ld-up'}`}>{x.variation == null ? '—' : `${x.variation > 0 ? '+' : ''}${x.variation}%`}</td>
                  <td><Chip stage={x.stage} /></td><td>{nextLabel(x)}</td><td>{x.seller || '—'}</td><td>{x.rm}</td><td>{fd(x.created)}</td>
                </tr>,
                o && <tr key={`${x.ref}-x`} className="ld-exp"><td colSpan={16}><Expand lead={x} /></td></tr>,
              ];
            })}
            {data && !data.items.length && <tr><td colSpan={16} className="ld-empty">No leads match these filters</td></tr>}
          </tbody>
        </table>
      </div>
      {data?.pages > 1 && (
        <div className="ld-pager">
          <button type="button" className="btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>← Previous</button>
          <span>Page {page} of {data.pages}</span>
          <button type="button" className="btn-ghost" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>Next →</button>
        </div>
      )}
    </div>
  );
}

function Expand({ lead }) {
  const { data: d, error } = useGet(`/api/leads/${encodeURIComponent(lead.ref)}`);
  const [tab, setTab] = useState('tl');
  const x = d || lead;
  const answered = qDone(x, d);
  const tabs = [['tl', 'Timeline'], ['details', 'Lead details'], ['qual', 'Qualification', `${answered}/6`], ['calls', 'Call trail', d ? d.calls.length : null],
    ['pricing', 'Society & pricing'], ['notes', 'Notes', d ? notesOf(d).length : null]];
  return (
    <div className="ld-xp" onClick={(e) => e.stopPropagation()}>
      <div className="ld-xtabs" role="tablist">
        {tabs.map(([k, l, n]) => <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}{n != null && <i>{n}</i>}</button>)}
      </div>
      <section className="ld-sec">
        {error && <div className="ld-error">{error}</div>}
        {!d && !error && <div className="ld-note">Loading…</div>}
        {d && tab === 'tl' && <Timeline d={d} />}
        {d && tab === 'details' && <Details d={d} />}
        {d && tab === 'qual' && <Qualification d={d} answered={answered} />}
        {d && tab === 'calls' && <CallTrail d={d} />}
        {d && tab === 'pricing' && <Pricing d={d} />}
        {d && tab === 'notes' && <Notes d={d} />}
      </section>
    </div>
  );
}

const notesOf = (d) => d.activity.filter((e) => e.kind === 'note');
const kindOf = (e) => (e.kind === 'call' ? 'call' : e.kind === 'note' ? 'note' : /^Assigned to/.test(e.title) ? 'alloc' : /created|Submitted/i.test(e.title) ? 'create' : 'stage');
const KIND = { call: ['Call', 'var(--ld-visit)'], note: ['Comment', 'var(--ld-onb)'], alloc: ['Allocation', 'var(--ld-closure)'], create: ['Lead created', 'var(--text)'], stage: ['Stage', 'var(--brand)'] };

function Timeline({ d }) {
  const [f, setF] = useState('all');
  const items = useMemo(() => d.activity.map((e) => ({ ...e, k: kindOf(e) })), [d]);
  const calls = d.calls.length;
  const ok = d.calls.filter((c) => c.ok).length;
  const F = [['all', 'Everything', items.length], ['call', 'Calls', items.filter((e) => e.k === 'call').length], ['note', 'Comments', items.filter((e) => e.k === 'note').length],
    ['stage', 'Stages & updates', items.filter((e) => !['call', 'note'].includes(e.k)).length]];
  const shown = items.filter((e) => f === 'all' || (f === 'stage' ? !['call', 'note'].includes(e.k) : e.k === f));
  let last = '';
  return (
    <>
      <h3 className="ld-h3">Timeline <span className="ld-note">{items.length} entries since {fd(d.created)} · {calls} calls ({ok} connected) · {notesOf(d).length} comments · RM {d.rm}</span></h3>
      <div className="ld-tlbar">
        <div className="ld-pills" role="group" aria-label="Filter timeline">
          {F.map(([k, l, n]) => <button key={k} type="button" aria-pressed={f === k} onClick={() => setF(k)}>{l}<i>{n}</i></button>)}
        </div>
        <form className="ld-addn" onSubmit={(e) => e.preventDefault()} title={NOT_YET}>
          <input placeholder="Add a comment…" aria-label="Add a comment" disabled /><button type="submit" className="btn-primary" disabled>Add</button>
        </form>
        <button type="button" className="btn-ghost" disabled title={NOT_YET}>Log call</button>
      </div>
      <ol className="ld-tl">
        {shown.map((e, i) => {
          const dd = fdw(e.at);
          const head = dd !== last ? <li key={`h${i}`} className="ld-tld">{dd}</li> : null;
          last = dd;
          return [head, (
            <li key={i} style={{ '--k': KIND[e.k][1] }}>
              <span className="ld-tlt">{tm(e.at)}</span><span className="ld-tlk">{KIND[e.k][0]}</span>
              <span className="ld-tlx">{e.k === 'call' ? <b className={e.ok ? 'ld-up' : 'ld-dn'}>{e.text}</b> : <>{e.title}{e.text && <span className="ld-note"> · {e.text}</span>}</>}</span>
              <span className="ld-tlb">{e.who || ''}</span>
            </li>
          )];
        })}
        {!shown.length && <li className="ld-note">Nothing here yet</li>}
      </ol>
    </>
  );
}

function Kv({ rows }) {
  return <div className="ld-kv">{rows.map(([k, v]) => <div key={k}><small>{k}</small><b>{v ?? '—'}</b></div>)}</div>;
}

function Details({ d }) {
  return (
    <>
      <h3 className="ld-h3">Lead details</h3>
      <div className="ld-stage-row"><Chip stage={d.stage} /><span className="ld-note">In {d.kind === 'C' ? 'the CP portal' : 'Direct'}: {d.portal_stage?.replace(/_/g, ' ') || '—'}{d.reason ? ` · ${d.reason.replace(/_/g, ' ')}` : ''}</span></div>
      <Kv rows={[['Seller', d.seller], ['Phone', d.phone], [d.kind === 'C' ? 'Channel partner' : 'Source', d.kind === 'C' ? `${d.cp_name || '—'}${d.cp_code ? ` · ${d.cp_code}` : ''}` : d.source],
        ['Assigned RM', d.rm], ['Society', d.society], ['Tower · unit', `${d.tower || '—'} · ${d.unit || '—'}`], ['Config', `${d.bhk ? `${d.bhk} BHK` : '—'} · ${d.area ? `${d.area} sqft` : '—'}`],
        ['Floor', d.floor], ['Asking', formatPrice(d.ask)], ['OH price', formatPrice(d.oh_price)], ['Variation', d.variation == null ? '—' : `${d.variation > 0 ? '+' : ''}${d.variation}%`],
        ['Follow-up', d.follow_up ? rel(d.follow_up) : '—'], ['Locality', [d.micro_market, d.city].filter(Boolean).join(', ')], ['Created', fd(d.created)],
        ['Occupancy', d.occupancy], ['Also listed as', d.also.length ? d.also.join(', ') : '—']]} />
      <div className="ld-acts"><Link className="btn-ghost" to={`/units/${encodeURIComponent(d.unit_id)}`}>Open in Supply Tracker ↗</Link></div>
    </>
  );
}

function qDone(x, d) {
  let n = x.ask ? 1 : 0;
  if (d?.occupancy) n += 1;
  if (d?.seller_lives) n += 1;
  return n;
}

function Qualification({ d, answered }) {
  const pre = { ask: lakhs(d.ask), occ: QUESTIONS[3][2].find((o) => (d.occupancy || '').toLowerCase().startsWith(o.toLowerCase().slice(0, 4))) || '' };
  return (
    <>
      <h3 className="ld-h3">Qualification <span className="ld-note">{answered} of 6 answered</span></h3>
      <div className="ld-qbar"><span style={{ width: `${(answered / 6) * 100}%` }} /></div>
      <div className="ld-qf">
        {QUESTIONS.map(([k, l, o]) => (
          <label key={k} className="ld-f">{l}
            {o === 'num'
              ? <input type="number" step="0.5" defaultValue={pre.ask} />
              : <select defaultValue={pre[k] || ''}><option value="">Not asked yet</option>{o.map((v) => <option key={v}>{v}</option>)}</select>}
          </label>
        ))}
      </div>
      {d.seller_lives && <p className="ld-note">From the visit form: seller lives {d.seller_lives}</p>}
      <div className="ld-acts">
        <button type="button" className="btn-ghost" disabled title={NOT_YET}>Save</button>
        {!['qualified', 'visit_scheduled', 'post_visit'].includes(d.stage) && <button type="button" className="btn-primary" disabled title={NOT_YET}>Save &amp; mark qualified</button>}
        <span className="ld-note">{NOT_YET}</span>
      </div>
    </>
  );
}

function CallTrail({ d }) {
  const [show, setShow] = useState(null);
  const ok = d.calls.filter((c) => c.ok).length;
  const last = d.calls[0]?.at;
  const journey = d.activity.filter((e) => e.kind !== 'call' && e.kind !== 'note');
  const rows = [...d.calls.map((c) => ({ at: c.at, c })), ...journey.map((e) => ({ at: e.at, e }))].sort((a, b) => new Date(b.at) - new Date(a.at));
  return (
    <>
      <h3 className="ld-h3">Call trail &amp; journey</h3>
      <div className="ld-cs"><span><b>{d.calls.length}</b> calls</span><span className="ld-up">{ok} connected</span><span className="ld-dn">{d.calls.length - ok} not connected</span>{last && <span className="ld-note">Last {fd(last)}</span>}</div>
      {d.kind === 'C' && !d.calls.length && <p className="ld-note">CP leads have the partner's number, not the seller's, so only calls on a Direct lead for the same flat show here.</p>}
      <div className="ld-trail">
        {rows.map((r, i) => (
          <div key={i}>
            <small>{fd(r.at)}<br />{tm(r.at)}</small>
            {r.c ? (
              <span className="ld-call">
                <span><span className="ld-ck">{r.c.incoming ? '↙ Incoming call' : '↗ Call'}</span> <b className={r.c.ok ? 'ld-up' : 'ld-dn'}>{r.c.ok ? 'Connected' : 'Not connected'}</b>
                  {r.c.ok && r.c.secs ? <span className="ld-note"> · {mmss(r.c.secs)}</span> : null}
                  <span className={`ld-csrc ld-csrc-${r.c.source}`}>{r.c.source === 'meeting_app' ? 'Meetings app' : 'Bonvoice'}</span>
                  <br /><small>{r.c.who}</small></span>
                <span className="ld-call-acts">
                  {r.c.recording_url && <RecordingPlayer src={r.c.recording_url} total={r.c.secs} />}
                  {r.c.source === 'meeting_app' && (r.c.has_transcript || r.c.has_summary) && <button type="button" className="btn-ghost ld-btn-sm" onClick={() => setShow(r.c.id)}>See call transcript</button>}
                </span>
              </span>
            ) : <span><Chip stage={d.stage} /> {r.e.title}{r.e.text && ` · ${r.e.text}`}<br /><small>{r.e.who || 'System'}</small></span>}
          </div>
        ))}
        {!rows.length && <p className="ld-note">No calls or events yet.</p>}
      </div>
      <div className="ld-acts"><button type="button" className="btn-ghost" disabled title={NOT_YET}>Log call</button></div>
      {show && <Transcript lead={d.ref} id={show} onClose={() => setShow(null)} />}
    </>
  );
}

function Transcript({ lead, id, onClose }) {
  const [c, setC] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    api.get(`/api/leads/${encodeURIComponent(lead)}/calls/${encodeURIComponent(id)}`, { silent: true }).then(setC).catch((e) => setErr(e.data?.error || e.message));
  }, [lead, id]);
  useEffect(() => { const k = (e) => e.key === 'Escape' && onClose(); addEventListener('keydown', k); return () => removeEventListener('keydown', k); }, [onClose]);
  const sum = c?.summary?.engagement || c?.summary?.call || (typeof c?.summary === 'object' ? c?.summary : null);
  return createPortal(
    <div className="ld-scrim" onClick={onClose}>
      <div className="ld-modal" role="dialog" aria-modal="true" aria-label="Call transcript" onClick={(e) => e.stopPropagation()}>
        <div className="ld-mh"><h3>Call transcript</h3><button type="button" className="ld-x" onClick={onClose} aria-label="Close">×</button></div>
        {err && <div className="ld-error">{err}</div>}
        {!c && !err && <p className="ld-note">Loading call…</p>}
        {c && (
          <>
            <p className="ld-note">{[c.call_type === 'out' ? 'Outgoing' : 'Incoming', fd(c.started_at), tm(c.started_at), mmss(c.duration_seconds), c.rm_name, c.contact_name].filter(Boolean).join(' · ')}</p>
            {c.recording_url && <div className="ld-player"><RecordingPlayer src={c.recording_url} total={c.duration_seconds} /></div>}
            {sum && (
              <>
                <h4>Summary</h4>
                <dl className="ld-sum">
                  {Object.entries(sum).filter(([, v]) => v && v !== 'Not discussed' && (!Array.isArray(v) || v.length)).map(([k, v]) => (
                    <div key={k}><dt>{k.replace(/_/g, ' ')}</dt><dd>{Array.isArray(v) ? v.map((y) => (typeof y === 'string' ? y : JSON.stringify(y))).join(' · ') : typeof v === 'object' ? JSON.stringify(v) : String(v)}</dd></div>
                  ))}
                </dl>
              </>
            )}
            <h4>Transcript</h4>
            {c.transcript_turns?.length
              ? <div className="ld-turns">{c.transcript_turns.map((t, i) => <div key={i} className={`ld-turn ld-turn-${t.role}`}><b>{t.role === 'rm' ? c.rm_name || 'RM' : t.role === 'seller' ? c.contact_name || 'Seller' : 'Other'}</b><span>{t.text}</span></div>)}</div>
              : c.transcript ? <div className="ld-turns ld-plain">{c.transcript}</div> : <p className="ld-note">No transcript for this call yet.</p>}
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}

function Pricing({ d }) {
  const [pt, setPt] = useState('price');
  const s = d.society_info || {};
  const sizes = (s.sizes || []).filter((z) => !d.bhk || String(z.bhk) === String(d.bhk));
  const lo = d.area ? Math.round(d.area * 0.9) : null;
  const hi = d.area ? Math.round(d.area * 1.1) : null;
  const same = (a) => lo != null && a >= lo && a <= hi;
  const sel = d.area && sizes.length ? sizes.reduce((m, z) => (Math.abs(z.area - d.area) < Math.abs(m.area - d.area) ? z : m), sizes[0]) : null;
  const rate = sel?.price && sel.area ? sel.price / sel.area : null;
  const est = rate && d.area ? rate * d.area : null;
  const acq = sel?.acq_price && sel.area ? (sel.acq_price / sel.area) * d.area : d.oh_price;
  const pct = (a, b) => (a && b ? `${a >= b ? '+' : ''}${(((a - b) / b) * 100).toFixed(1)}%` : '—');
  const homes = s.homes || [];
  const PT = [['price', 'Pricing'], ['sizes', 'Sizes in society', (s.sizes || []).length], ['ours', 'Our inventory', homes.length], ['comp', 'Competitor inventory'], ['reg', 'Registry']];
  const Wait = ({ what }) => <div className="ld-wait"><b>{what} will show here once the pricing app is connected.</b><span>Supply CRM doesn't have this data yet.</span></div>;
  return (
    <>
      <h3 className="ld-h3">Society &amp; pricing <span className="ld-note">{d.bhk ? `${d.bhk} BHK · ` : ''}{lo ? `${lo}–${hi} sqft` : 'no area yet'}</span></h3>
      <div className="ld-cs">
        {d.tier ? <span className="ld-up"><b>Tier {d.tier}</b></span> : <span className="ld-note">No tier yet</span>}
        <span className="ld-note">{[d.micro_market, s.locality, d.city].filter(Boolean).join(' · ')}</span>
      </div>
      <div className="ld-cs"><span>Possession <b>{s.possession_year || '—'}</b></span><span>Developer <b>—</b></span><span>Towers <b>—</b></span><span>Units <b>—</b></span><span>RERA <b>—</b></span></div>
      <div className="ld-pills" role="group" aria-label="Pricing sections">
        {PT.map(([k, l, n]) => <button key={k} type="button" aria-pressed={pt === k} onClick={() => setPt(k)}>{l}{n != null && <i>{n}</i>}</button>)}
      </div>
      {pt === 'price' && (
        <>
          <div className="ld-ib">
            <div><small>Model selling rate{sel ? ` · ${sel.area} sqft row` : ''}</small><b>{rate ? `₹${Math.round(rate).toLocaleString('en-IN')}/sqft` : '—'}</b></div>
            <div className="ld-hot"><small>Selling price{d.area ? ` for ${d.area} sqft` : ''}</small><b>{formatPrice(est)}</b></div>
            <div><small>Acquisition price (OH price)</small><b>{formatPrice(acq)}</b></div>
            <div><small>Seller asking</small><b>{formatPrice(d.ask)}</b></div>
            <div><small>Asking vs acquisition</small><b className={d.ask > acq * 1.05 ? 'ld-dn' : 'ld-up'}>{pct(d.ask, acq)}</b></div>
            <div><small>Confidence · listings</small><b className="ld-faint">Pricing app</b></div>
            <div><small>Asking vs selling</small><b className={d.ask > est ? 'ld-dn' : 'ld-up'}>{pct(d.ask, est)}</b></div>
            <div><small>Rent / month · yield</small><b className="ld-faint">Pricing app</b></div>
          </div>
          <p className="ld-note">Unit {d.tower || '—'}-{d.unit || '—'} isn't field-verified yet: capture facing and view on the visit.</p>
          <div className="ld-note">OH price sheet rows near this size</div>
          <SizeTable rows={sizes.filter((z) => same(z.area) || z === sel)} sel={sel} />
        </>
      )}
      {pt === 'sizes' && (
        <>
          <div className="ld-note">Every size in {d.society} on the OH price sheet · this lead's size band is highlighted</div>
          <SizeTable rows={s.sizes || []} sel={null} hl={same} />
        </>
      )}
      {pt === 'ours' && (
        <table className="ld-mini">
          <thead><tr><th>Unit</th><th>Config</th><th className="num">Sqft</th><th className="num">Floor</th><th className="num">Price</th><th className="num">₹/sqft</th><th>Facing</th><th>Status</th><th>Listed</th></tr></thead>
          <tbody>
            {[...homes].sort((a, b) => same(b.area) - same(a.area)).map((h) => (
              <tr key={h.uid} className={same(h.area) ? 'ld-sel' : ''}><td>{h.tower}-{h.unit}</td><td>{h.bhk ? `${h.bhk} BHK` : '—'}</td><td className="num">{h.area || '—'}</td><td className="num">{h.floor || '—'}</td>
                <td className="num">{formatPrice(h.price)}</td><td className="num">{h.price && h.area ? Math.round(h.price / h.area).toLocaleString('en-IN') : '—'}</td><td>{h.facing || '—'}</td><td>{h.status || '—'}</td><td>{fd(h.listed_at)}</td></tr>
            ))}
            {!homes.length && <tr><td colSpan={9} className="ld-note">No Openhouse homes in this society yet</td></tr>}
          </tbody>
        </table>
      )}
      {pt === 'comp' && <Wait what="Houseeazy and Proho stock in this society" />}
      {pt === 'reg' && <Wait what="Resale deeds from the registry" />}
      <div className="ld-acts"><span className="btn-ghost" aria-disabled="true" title="Link comes with the pricing app connection">Full dossier in pricing app ↗</span></div>
    </>
  );
}

function SizeTable({ rows, sel, hl }) {
  return (
    <table className="ld-mini">
      <thead><tr><th>Config</th><th className="num">Sqft</th><th className="num">Sell ₹/sqft</th><th className="num">Selling</th><th className="num">Acquisition (OH price)</th></tr></thead>
      <tbody>
        {[...rows].sort((a, b) => a.area - b.area).map((z, i) => (
          <tr key={i} className={z === sel || hl?.(z.area) ? 'ld-sel' : ''}><td>{z.bhk ? `${z.bhk} BHK` : '—'}</td><td className="num">{z.area?.toLocaleString('en-IN')}</td>
            <td className="num">{z.price && z.area ? Math.round(z.price / z.area).toLocaleString('en-IN') : '—'}</td><td className="num">{formatPrice(z.price)}</td><td className="num">{formatPrice(z.acq_price)}</td></tr>
        ))}
        {!rows.length && <tr><td colSpan={5} className="ld-note">No rows for this society on the OH price sheet</td></tr>}
      </tbody>
    </table>
  );
}

function Notes({ d }) {
  const notes = notesOf(d);
  return (
    <>
      <h3 className="ld-h3">Notes <span className="ld-note">{notes.length}</span></h3>
      <form className="ld-addn" onSubmit={(e) => e.preventDefault()} title={NOT_YET}><input placeholder="Add a note…" aria-label="Add a note" disabled /><button type="submit" className="btn-primary" disabled>Add</button></form>
      <div className="ld-notes">
        {notes.map((n, i) => (
          <div key={i}><span className="ld-av">{(n.who || '?').split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase()}</span>
            <div><b>{n.who || '—'}</b> <small>{fd(n.at)}, {tm(n.at)}</small><div>{n.text}</div></div></div>
        ))}
        {!notes.length && <p className="ld-note">No notes yet</p>}
      </div>
    </>
  );
}
