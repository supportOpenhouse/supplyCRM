import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/client.js';
import SearchableMultiSelect from '../components/SearchableMultiSelect.jsx';
import { formatPrice } from '../utils/format.js';
import { toast } from '../utils/toast.js';
import useGet from '../utils/useGet.js';
import '../visits.css';

// The Visits page, after the Supply OS prototype's Visits view: Board (Scheduled → Completed by the FE → Approved by the POC), List and
// Calendar, a drawer per visit, the Schedule visit modal and the POC's verification. Columns and saves: backend/api/visits.py.
// Booking and cancelling go through Direct's and CP's own endpoints, so the Forms row, the lead's stage and the FE's WhatsApp
// happen exactly as when the portals do it.

const IST = { timeZone: 'Asia/Kolkata' };
const CITIES = ['Gurgaon', 'Noida', 'Ghaziabad'];
const RANGES = [['recent', 'Last 30 days & upcoming'], ['today', 'Today'], ['tomorrow', 'Tomorrow'], ['week', 'This week'], ['next_week', 'Next week'],
  ['last_week', 'Last week'], ['month', 'This month'], ['all', 'Any date'], ['custom', 'Custom']];
const KEYS = ['view', 'q', 'city', 'range', 'from', 'to', 'exec', 'owner', 'status', 'month', 'poc'];
const COLS = [['sched', 'Scheduled', 'calendar', 'var(--vz-visit)'], ['comp', 'Completed', 'check', 'var(--brand)'], ['appr', 'Approved', 'star', 'var(--vz-onb)']];
const HOURS = [9, 10, 11, 12, 13, 14, 15, 16, 17, 18];
const ACCESS = ['Owner present', 'Keys with tenant · call 30 min before', 'Keys with CP', 'Keys with security / society office'];
const CANCEL_REASONS = ['Owner unavailable', 'FE unavailable', 'Owner changed mind', 'Property sold', 'Other'];
const CHECKS = [
  ['unit', 'Unit details', 'home', (d, r) => [d.bhk && `${d.bhk} BHK`, d.area && `${d.area} sqft`, d.flat?.floor && `floor ${d.flat.floor}`, d.tower && d.unit && `${d.tower}-${d.unit}`, d.ask && `ask ${formatPrice(d.ask)}`].filter(Boolean).join(' · ')],
  ['rooms', 'Rooms & extra area', 'bed', (d, r) => [r.bathrooms && `${r.bathrooms} bath`, r.balconies && `${r.balconies} balconies`, list(r.extra_area).join(', ')].filter(Boolean).join(' · ')],
  ['amen', 'Amenities & furnishing', 'sofa', (d, r) => [r.gas_pipeline && `Gas ${r.gas_pipeline}`, r.parking, r.furnishing && `${r.furnishing}${list(r.furnishing_details).length ? ` (${list(r.furnishing_details).join(', ')})` : ''}`].filter(Boolean).join(' · ')],
  ['struct', 'Tower & exit facing', 'compass', (d, r) => [r.total_lifts != null && `${r.total_lifts} lifts`, r.total_floors_tower && `${r.total_floors_tower} floors`, r.total_flats_floor && `${r.total_flats_floor} flats/floor`, r.exit_facing && `door faces ${r.exit_facing}`].filter(Boolean).join(' · ')],
  ['bals', 'Balconies & views', 'balcony', (d, r) => (r.balcony_details || []).map((b, i) => `B${i + 1} ${[b.attached_to, b.facing, b.view].filter(Boolean).join(', ')}`).join(' · ') || 'No balconies recorded'],
  ['photos', 'Photos', 'camera', (d, r) => `${(r.photos || []).length} photos: compass, balconies, parking, lift panel`],
  ['video', 'Walkthrough video watched', 'video', (d, r) => (r.video_link ? 'Matches the flat and the details above' : 'No video link')],
];
const STEP_TONE = { Lead: 'lead', Qualified: 'lead', 'Visit scheduled': 'visit', 'Visit done': 'visit', Negotiation: 'offer', Token: 'onb', AMA: 'onb', Handover: 'onb', Listed: 'onb' };

// ── small helpers ──
const list = (v) => {
  if (Array.isArray(v)) return v.filter(Boolean).map(String);
  if (typeof v === 'string' && v.trim().startsWith('[')) { try { return list(JSON.parse(v)); } catch { return []; } }
  return v ? [String(v)] : [];
};
const todayIso = () => new Date().toLocaleDateString('en-CA', IST);
const addDays = (iso, n) => new Date(new Date(`${iso}T00:00:00Z`).getTime() + n * 864e5).toISOString().slice(0, 10);
const dayDiff = (iso) => Math.round((new Date(`${iso}T00:00:00Z`) - new Date(`${todayIso()}T00:00:00Z`)) / 864e5);
const fdIso = (iso, opts = { day: 'numeric', month: 'short' }) => (iso ? new Date(`${String(iso).slice(0, 10)}T00:00:00Z`).toLocaleDateString('en-GB', { timeZone: 'UTC', ...opts }) : '—');
const fdwIso = (iso) => fdIso(iso, { weekday: 'short', day: 'numeric', month: 'short' });
const fd = (t) => (t ? new Date(t).toLocaleDateString('en-IN', { ...IST, day: 'numeric', month: 'short' }) : '—');
const fdt = (t) => (t ? new Date(t).toLocaleString('en-IN', { ...IST, day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : '—');
const relIso = (iso) => { const d = dayDiff(iso); return d === 0 ? 'Today' : d === 1 ? 'Tomorrow' : d === -1 ? 'Yesterday' : fdIso(iso); };
const hLabel = (h) => (h === 0 ? '12 AM' : h < 12 ? `${h} AM` : h === 12 ? '12 PM' : `${h - 12} PM`);
const slotLabel = (h) => `${hLabel(h)}–${hLabel(h + 1)}`;
const toMin = (t) => { const m = /^(\d{1,2}):(\d{2})/.exec(String(t || '')); return m ? +m[1] * 60 + +m[2] : null; };
const timeLabel = (t) => { const m = toMin(t); if (m == null) return t || '—'; const h = Math.floor(m / 60), mm = m % 60; return `${h % 12 || 12}${mm ? `:${String(mm).padStart(2, '0')}` : ''} ${h < 12 ? 'AM' : 'PM'}`; };
const ini = (n) => String(n || '').replace(/^(Mr|Mrs|Ms)\.?\s+/i, '').split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase();
const flat = (x) => [x.tower, x.unit].filter(Boolean).join('-') || 'Unit not set';
async function send(method, url, body) {
  try {
    return await api[method](url, body) ?? true;
  } catch (e) {
    const d = e.data || {};
    toast(d.error === 'forms app rejected request' ? d.forms_response?.message || d.forms_response?.error || d.error : d.message || d.error || e.message, 'error');
    return null;
  }
}

function useVisitFilters() {
  const [params, setParams] = useSearchParams();
  const f = Object.fromEntries(KEYS.map((k) => [k, params.get(k) || '']));
  const set = (patch) => setParams((p) => {
    const n = new URLSearchParams(p);
    Object.entries(patch).forEach(([k, v]) => (v ? n.set(k, v) : n.delete(k)));
    return n;
  }, { replace: true });
  return [f, set, params.get('open'), (uid) => set({ open: uid || '' })];
}

// ── icons (the prototype's line icons) ──
const ICON = {
  calendar: 'M4 6h16v15H4zM4 10h16M8 3v4M16 3v4', check: 'M5 12l5 5 9-10', star: 'M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9z',
  layers: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5', note: 'M5 4h14v16H5zM8 9h8M8 13h8M8 17h5', user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  home: 'M3 11l9-7 9 7M5 10v10h14V10', bed: 'M3 18v-7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v7M3 14h18M7 9V6h4v3', sofa: 'M4 11V8a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v3M3 11h18v6H3zM5 17v2M19 17v2',
  compass: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM15.5 8.5l-2 5-5 2 2-5z', balcony: 'M3 11h18M5 11v9M9 11v9M15 11v9M19 11v9M3 20h18M7 11V4h10v7',
  camera: 'M4 8h3l2-3h6l2 3h3v11H4zM12 17a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z', video: 'M3 7h12v10H3zM15 10l6-3v10l-6-3z', alert: 'M12 3l10 18H2zM12 10v5M12 18h.01',
  ruler: 'M3 17l14-14 4 4L7 21zM7 13l2 2M10 10l2 2M13 7l2 2', bath: 'M4 12h16v3a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4zM6 12V5a2 2 0 0 1 4 0M7 19l-1 2M17 19l1 2',
  car: 'M5 16h14M5 16v2M19 16v2M4 16l2-6h12l2 6M7 13h.01M17 13h.01', flame: 'M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-3 2-4 2-6 1 1 2 2 3 2 0-2-1-4 0-6z',
  lift: 'M5 3h14v18H5zM9 9l3-3 3 3M9 15l3 3 3-3', rupee: 'M7 4h10M7 8h10M7 4c6 0 6 8 0 8l8 8', link: 'M10 14a4 4 0 0 0 5.6 0l3-3a4 4 0 0 0-5.6-5.6l-1 1M14 10a4 4 0 0 0-5.6 0l-3 3a4 4 0 0 0 5.6 5.6l1-1',
  arrowL: 'M15 18l-6-6 6-6', arrowR: 'M9 18l6-6-6-6', eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', upload: 'M12 16V4M7 9l5-5 5 5M4 20h16',
};
const Ic = ({ n, s = 18 }) => (
  <svg className="vz-ic" width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICON[n]} /></svg>
);
const tierKey = (t) => ({ 1: 'A', 2: 'B', 3: 'C' }[String(t).slice(-1)] || String(t).slice(-1).toUpperCase());
const Tier = ({ t }) => (t ? <span className={`vz-tt vz-t${tierKey(t)}`}>Tier {tierKey(t)}</span> : null);

// The card's status pill: [label, tone]
function pill(v) {
  if (v.column === 'sched') {
    if (v.review?.action === 'visit_sent_back') return ['Sent back to FE', 'ret'];
    if (v.status === 'overdue') return ['Audit due', 'ret'];
    return dayDiff(v.date) === 0 ? ['Today', 'wip'] : ['Not started', ''];
  }
  if (v.column === 'comp') return ['Awaiting POC', 'rev'];
  if (v.column === 'appr') return v.review?.action === 'visit_approved' ? ['Approved', 'done'] : [`Moved to ${v.stage}`, 'done'];
  return ['Cancelled', 'x'];
}

export default function Visits() {
  const [f, set, open, setOpen] = useVisitFilters();
  const [typed, setTyped] = useState(f.q);
  const [booking, setBooking] = useState(null);     // a qualified lead, or 'pick'
  useEffect(() => { const t = setTimeout(() => typed.trim() !== f.q && set({ q: typed.trim() }), 300); return () => clearTimeout(t); }, [typed]); // eslint-disable-line react-hooks/exhaustive-deps
  const view = f.view || 'board';
  const month = f.month || todayIso().slice(0, 7);
  const monthEnd = addDays(`${addDays(`${month}-28`, 5).slice(0, 7)}-01`, -1);
  const query = new URLSearchParams(Object.entries({
    q: f.q, city: f.city, exec: f.exec, owner: view === 'cal' ? f.poc : f.owner,
    ...(view === 'cal' ? { range: 'custom', from: `${month}-01`, to: monthEnd } : { range: f.range || 'recent', from: f.from, to: f.to }),
  }).filter(([, v]) => v));
  const { data, error, reload } = useGet(`/api/visits/board?${query}`);
  const { data: opts } = useGet('/api/visits/options', true);
  const active = ['q', 'city', 'exec', 'owner'].filter((k) => f[k]).length + (f.range && f.range !== 'recent' ? 1 : 0);

  return (
    <div className="vz-page">
      <div className="vz-vhead">
        <p className="vz-sub">Scheduled → completed by the FE → approved by the POC</p>
        <div className="vz-vha">
          <div className="vz-modes" role="group" aria-label="View">
            {[['board', 'Board', 'layers'], ['list', 'List', 'note'], ['cal', 'Calendar', 'calendar']].map(([k, l, i]) => (
              <button key={k} type="button" aria-pressed={view === k} onClick={() => set({ view: k === 'board' ? '' : k })}><Ic n={i} s={16} /> {l}</button>
            ))}
          </div>
          <button type="button" className="vz-btn vz-pri" disabled={!data?.can_save} title={data && !data.can_save ? 'You can look at visits but not book them' : ''} onClick={() => setBooking('pick')}>Schedule visit</button>
        </div>
      </div>

      <div className="vz-filters" role="search" aria-label="Filters">
        <div className="vz-seg" role="group" aria-label="City">
          {['', ...CITIES].map((c) => <button key={c || 'all'} type="button" aria-pressed={f.city === c} onClick={() => set({ city: c })}>{c || 'All'}</button>)}
        </div>
        <input className="vz-search" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Search society, unit, OH ID, phone, field exec" aria-label="Search visits" />
        {view !== 'cal' && (
          <select value={f.range || 'recent'} onChange={(e) => set({ range: e.target.value === 'recent' ? '' : e.target.value, ...(e.target.value !== 'custom' && { from: '', to: '' }) })} aria-label="Visit date">
            {RANGES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        )}
        {view !== 'cal' && f.range === 'custom' && (
          <span className="vz-range"><input type="date" value={f.from} onChange={(e) => set({ from: e.target.value })} aria-label="From" /><span>to</span>
            <input type="date" value={f.to} onChange={(e) => set({ to: e.target.value })} aria-label="To" /></span>
        )}
        <div className="vz-ms"><SearchableMultiSelect options={opts?.execs || []} value={f.exec ? f.exec.split('|') : []} onChange={(v) => set({ exec: v.join('|') })} placeholder="Field exec" chips={false} clearLabel="Any field exec" /></div>
        {view !== 'cal' && <div className="vz-ms"><SearchableMultiSelect options={opts?.owners || []} value={f.owner ? f.owner.split('|') : []} onChange={(v) => set({ owner: v.join('|') })} placeholder="POC" chips={false} clearLabel="Any POC" /></div>}
        {active > 0 && <button type="button" className="btn-link" onClick={() => { setTyped(''); set({ q: '', city: '', exec: '', owner: '', range: '', from: '', to: '' }); }}>Clear all</button>}
      </div>

      {error && <div className="vz-error">{error}</div>}
      {!data ? <div className="vz-note">Loading visits…</div>
        : view === 'list' ? <ListView data={data} f={f} set={set} onOpen={setOpen} />
          : view === 'cal' ? <CalendarView data={data} f={f} set={set} month={month} onOpen={setOpen} opts={opts} />
            : <Board data={data} onOpen={setOpen} onBook={setBooking} />}

      {open && <Drawer uid={open} onClose={() => setOpen(null)} onChanged={reload} />}
      {booking && data && <ScheduleModal lead={booking === 'pick' ? null : booking} leads={data.to_schedule} onClose={() => setBooking(null)} onDone={() => { setBooking(null); reload(); }} />}
    </div>
  );
}

// ── Board ──

function Card({ v, onOpen }) {
  const [label, tone] = pill(v);
  const color = COLS.find((c) => c[0] === v.column)?.[3];
  return (
    <button type="button" className="vz-kc" style={{ '--kc': color }} onClick={() => onOpen(v.id)}>
      <div className="vz-kct"><b>{v.society}</b><Tier t={v.tier} /></div>
      <small>{[flat(v), v.bhk && `${v.bhk} BHK`, v.area && `${v.area} sqft`, v.ask && formatPrice(v.ask)].filter(Boolean).join(' · ')}</small>
      <div className="vz-kcm"><span><Ic n="calendar" s={14} /> {fdIso(v.date)} · {timeLabel(v.time)}</span><span className={`vz-avs ${tone}`}>{label}</span></div>
      {v.column === 'comp' && v.submitted_at && <div className="vz-kcm"><span>Submitted {fdt(v.submitted_at)}</span></div>}
      {v.note && v.column === 'sched' && <div className="vz-kinfo"><Ic n="note" s={13} /> {v.note.length > 70 ? `${v.note.slice(0, 70)}…` : v.note}</div>}
      <div className="vz-kcf"><span className="vz-av">{ini(v.exec)}</span><span>{v.exec}</span>
        {v.review?.action === 'visit_approved' && v.column === 'appr' && <span className="vz-kok">✓ {v.review.who} · {fd(v.review.at)}</span>}</div>
    </button>
  );
}

function Board({ data, onOpen, onBook }) {
  const [more, setMore] = useState(false);
  const by = (k) => data.items.filter((v) => v.column === k);
  const due = (v) => v.status === 'overdue' || v.review?.action === 'visit_sent_back';
  const cols = {
    sched: [...by('sched').filter(due), ...by('sched').filter((v) => !due(v))],
    comp: by('comp').sort((a, b) => String(a.submitted_at).localeCompare(String(b.submitted_at))),
    appr: by('appr').sort((a, b) => String(b.review?.at || b.submitted_at).localeCompare(String(a.review?.at || a.submitted_at))),
  };
  const q = data.to_schedule;
  return (
    <div className="vz-kb">
      {COLS.map(([k, label, icon, color]) => (
        <section key={k} className="vz-kcol" style={{ '--kc': color }} aria-label={label}>
          <header><span className="vz-kdot" /><Ic n={icon} s={16} /> <b>{label}</b><i>{cols[k].length}</i></header>
          <div className="vz-kcards">
            {k === 'sched' && q.length > 0 && (
              <div className="vz-kq">
                <small>Qualified, not yet scheduled · {q.length}</small>
                {(more ? q : q.slice(0, 6)).map((l) => (
                  <div key={l.ref} className="vz-kqi">
                    <span title={`${l.ref} · ${l.rm}`}>{l.society} · {flat(l)}</span>
                    <button type="button" className="vz-btn vz-sm" disabled={!data.can_save} onClick={() => onBook(l)}>Schedule</button>
                  </div>
                ))}
                {q.length > 6 && <button type="button" className="vz-lnk" onClick={() => setMore(!more)}>{more ? 'Show fewer' : `Show all ${q.length}`}</button>}
              </div>
            )}
            {cols[k].map((v) => <Card key={v.id} v={v} onOpen={onOpen} />)}
            {!cols[k].length && <div className="vz-empty">Nothing here</div>}
          </div>
        </section>
      ))}
    </div>
  );
}

// ── List ──

function ListView({ data, f, set, onOpen }) {
  const st = f.status || 'all';
  const items = data.items;
  const F = [['all', 'All', items.filter((v) => v.column).length], ['sched', 'Scheduled'], ['comp', 'Completed'], ['appr', 'Approved'], ['x', 'Cancelled', items.filter((v) => !v.column).length]]
    .map(([k, l, n]) => [k, l, n ?? items.filter((v) => v.column === k).length]);
  const rows = items.filter((v) => (st === 'all' ? v.column : st === 'x' ? !v.column : v.column === st));
  return (
    <>
      <div className="vz-stg" role="group" aria-label="Filter">
        {F.map(([k, l, n]) => <button key={k} type="button" aria-pressed={st === k} onClick={() => set({ status: k === 'all' ? '' : k })}><b>{n}</b><span>{l}</span></button>)}
      </div>
      <div className="vz-note">Showing {rows.length} · click a row to open the visit</div>
      <div className="vz-tw">
        <table className="vz-table">
          <colgroup><col style={{ width: '11%' }} /><col style={{ width: '21%' }} /><col style={{ width: '10%' }} /><col style={{ width: '9%' }} /><col style={{ width: '12%' }} />
            <col style={{ width: '12%' }} /><col style={{ width: '11%' }} /><col style={{ width: '14%' }} /></colgroup>
          <thead><tr><th>OH ID</th><th>Society</th><th>Config</th><th className="num">Ask</th><th>Visit</th><th>Field executive</th><th>POC</th><th>Audit</th></tr></thead>
          <tbody>
            {rows.map((v) => {
              const [label, tone] = pill(v);
              return (
                <tr key={v.id} onClick={() => onOpen(v.id)}>
                  <td><b title={v.id}>{v.id}</b><div className="vz-sub2">{v.channel}</div></td>
                  <td><div className="vz-soc"><span title={v.society}>{v.society}</span><Tier t={v.tier} /></div><div className="vz-sub2">{[flat(v), v.city, v.micro_market].filter(Boolean).join(' · ')}</div></td>
                  <td>{v.bhk ? `${v.bhk} BHK` : '—'}<div className="vz-sub2">{v.area ? `${v.area} sqft` : '—'}</div></td>
                  <td className="num">{formatPrice(v.ask)}</td>
                  <td>{fdIso(v.date)}<div className="vz-sub2">{timeLabel(v.time)}</div></td>
                  <td title={v.exec}>{v.exec}</td>
                  <td title={v.owner}>{v.owner}</td>
                  <td><span className={`vz-avs ${tone}`} title={v.detail || ''}>{label}</span></td>
                </tr>
              );
            })}
            {!rows.length && <tr><td colSpan={8} className="vz-empty">No visits match these filters</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ── Calendar ──

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const kindOf = (v) => (!v.column ? ['x', 'Cancelled'] : v.column === 'appr' ? ['ap', 'Approved'] : v.column === 'comp' ? ['cp', 'Completed'] : ['sc', 'Scheduled']);

function CalendarView({ data, f, set, month, onOpen, opts }) {
  const first = `${month}-01`;
  const lead = (new Date(`${first}T00:00:00Z`).getUTCDay() + 6) % 7;
  const start = addDays(first, -lead);
  const cells = Array.from({ length: 42 }, (_, i) => addDays(start, i));
  const weeks = [];
  for (let i = 0; i < 42; i += 7) if (i < 35 || cells[i].startsWith(month)) weeks.push(cells.slice(i, i + 7));
  const byDay = {};
  data.items.forEach((v) => { (byDay[String(v.date).slice(0, 10)] ||= []).push(v); });
  const shift = (n) => { const d = new Date(`${first}T00:00:00Z`); d.setUTCMonth(d.getUTCMonth() + n); const m = d.toISOString().slice(0, 7); set({ month: m === todayIso().slice(0, 7) ? '' : m }); };
  const [y, m] = month.split('-').map(Number);
  const today = todayIso();
  return (
    <>
      <div className="vz-mcal-h">
        <div className="vz-mcal-nav">
          <button type="button" className="vz-btn vz-sm" onClick={() => shift(-1)} aria-label="Previous month"><Ic n="arrowL" s={16} /></button>
          <b>{MONTHS[m - 1]} {y}</b>
          <button type="button" className="vz-btn vz-sm" onClick={() => shift(1)} aria-label="Next month"><Ic n="arrowR" s={16} /></button>
          {f.month && <button type="button" className="vz-btn vz-sm vz-ghost" onClick={() => set({ month: '' })}>Today</button>}
        </div>
        <label className="vz-f vz-mcal-poc">POC
          <select value={f.poc} onChange={(e) => set({ poc: e.target.value })}><option value="">All POCs</option>{(opts?.owners || []).map((o) => <option key={o}>{o}</option>)}</select>
        </label>
        <div className="vz-mcal-leg">{[['sc', 'Scheduled'], ['cp', 'Completed'], ['ap', 'Approved'], ['x', 'Cancelled']].map(([k, l]) => (
          <span key={k}><i className={`vz-mk-${k}`} />{l} · {data.items.filter((v) => kindOf(v)[0] === k).length}</span>
        ))}</div>
      </div>
      <div className="vz-mcal" role="grid" aria-label={`${MONTHS[m - 1]} ${y} visits`}>
        <div className="vz-mcal-wd" role="row">{['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <div key={d} role="columnheader">{d}</div>)}</div>
        {weeks.map((wk) => (
          <div key={wk[0]} className="vz-mcal-wk" role="row">
            {wk.map((d) => {
              const vs = (byDay[d] || []).sort((a, b) => (toMin(a.time) ?? 0) - (toMin(b.time) ?? 0));
              return (
                <div key={d} role="gridcell" className={`vz-mcal-d${d.startsWith(month) ? '' : ' out'}${d === today ? ' today' : ''}`}>
                  <span className="vz-mcal-n">{+d.slice(8)}</span>
                  {vs.slice(0, 4).map((v) => { const [k, l] = kindOf(v); return (
                    <button key={v.id} type="button" className={`vz-mk vz-mk-${k}`} onClick={() => onOpen(v.id)} title={`${l} · ${v.society} ${flat(v)} · ${v.exec} · POC ${v.owner}`}><b>{timeLabel(v.time)}</b> {v.society}</button>
                  ); })}
                  {vs.length > 4 && <span className="vz-mcal-more">+{vs.length - 4} more</span>}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </>
  );
}

// ── Drawer ──

function Drawer({ uid, onClose, onChanged }) {
  const { data: d, error, reload } = useGet(`/api/visits/${encodeURIComponent(uid)}`);
  const [tab, setTab] = useState('visit');
  const [cancelling, setCancelling] = useState(false);
  useEffect(() => {
    const esc = (e) => e.key === 'Escape' && !cancelling && onClose();
    document.addEventListener('keydown', esc);
    document.body.style.overflow = 'hidden';
    return () => { document.removeEventListener('keydown', esc); document.body.style.overflow = ''; };
  }, [cancelling, onClose]);
  const changed = () => { reload(); onChanged(); };
  return createPortal(
    <>
      <div className="vz-scrim" onClick={onClose} />
      <aside className="vz-drawer" role="dialog" aria-modal="true" aria-label={d?.society || uid}>
        {!d ? <div className="vz-db"><button type="button" className="vz-x" onClick={onClose} aria-label="Close">×</button><div className="vz-note">{error || 'Loading visit…'}</div></div> : (
          <>
            <div className="vz-dh">
              <div className="vz-r"><b>{d.id}</b><span className={`vz-tag ${d.channel === 'CP' ? 'cp' : 'dir'}`}>{d.channel}</span>
                <span className={`vz-chip vz-c-${STEP_TONE[d.stage_label] || (d.closed ? 'x' : 'lead')}`}>{d.stage_label}{d.stage_detail ? ` · ${d.stage_detail}` : ''}</span>
                <button type="button" className="vz-x" onClick={onClose} aria-label="Close">×</button></div>
              <h2>{d.society}</h2>
              <div className="vz-m">{[d.tower && `Tower ${d.tower}`, d.unit && `Unit ${d.unit}`, d.bhk && `${d.bhk} BHK`, d.area && `${d.area} sqft`, [d.micro_market || d.locality, d.city].filter(Boolean).join(', '), d.rm && `RM ${d.rm}`].filter(Boolean).join(' · ')}</div>
              <div className="vz-steps">{d.steps.map((s, i) => {
                const done = i < d.step || (d.step === d.steps.length - 1 && i === d.step);
                const now = i === d.step && !done;
                return <div key={s} className={`vz-step${done ? ' done' : now ? ' now' : ''}`}><i>{done ? '✓' : i + 1}</i>{s}</div>;
              })}</div>
            </div>
            <div className="vz-db">
              <NextBox d={d} onReport={() => setTab('visit')} onCancel={() => setCancelling(true)} />
              <div className="vz-tabs" role="tablist">
                {[['visit', 'Visit report'], ['overview', 'Overview'], ['timeline', 'Timeline']].map(([k, l]) => <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}
              </div>
              {tab === 'visit' ? <VisitPanel d={d} onSaved={changed} /> : tab === 'overview' ? <Overview d={d} /> : <Timeline d={d} />}
            </div>
            <div className="vz-df">Open in Supply CRM: <Link to={`/units/${encodeURIComponent(d.id)}`}>Flat page ↗</Link>{d.lead && <> · <Link to={`/leads?open=${encodeURIComponent(d.lead.ref)}`}>Lead {d.lead.ref} ↗</Link></>}</div>
          </>
        )}
      </aside>
      {cancelling && d && <CancelModal d={d} onClose={() => setCancelling(false)} onDone={() => { setCancelling(false); changed(); }} />}
    </>,
    document.body,
  );
}

function NextBox({ d, onReport, onCancel }) {
  const open = d.status === 'scheduled' || d.status === 'overdue';
  if (d.status === 'cancelled') return <div className="vz-nextbox vz-closed"><div className="vz-x1"><small>Visit cancelled</small><b>{(d.detail || 'Cancelled').replace(/^Cancelled\s*:\s*/i, '')}</b></div></div>;
  if (d.column === 'appr') {
    return <div className="vz-nextbox vz-done-box"><div className="vz-x1"><small>Visit approved</small>
      <b>{d.review?.action === 'visit_approved' ? `Approved by ${d.review.who} · ${fd(d.review.at)}` : `The flat has moved on to ${d.stage_label}`}</b></div></div>;
  }
  const label = d.column === 'comp' ? 'Approve visit audit' : d.review?.action === 'visit_sent_back' ? `Sent back to ${d.exec} · waiting for the resubmission`
    : d.status === 'overdue' ? 'Visit report due' : `Visit ${relIso(d.date)} · ${timeLabel(d.time)}`;
  return (
    <div className="vz-nextbox">
      <div className="vz-x1"><small>Next action · {d.column === 'comp' ? 'Visit completed' : 'Visit scheduled'}</small><b>{label}</b></div>
      {open && d.can_save && <button type="button" className="vz-btn vz-ghost vz-danger" onClick={onCancel}>Cancel visit</button>}
      <button type="button" className="vz-btn vz-pri" onClick={onReport}>{d.column === 'comp' ? 'Verify & approve' : 'Open visit report'}</button>
    </div>
  );
}

function Overview({ d }) {
  const kv = (rows) => <div className="vz-kv">{rows.map(([k, v]) => <div key={k}><small>{k}</small><b>{v ?? '—'}</b></div>)}</div>;
  const variation = d.ask && d.oh_price ? ((d.ask - d.oh_price) / d.oh_price) * 100 : null;
  return (
    <>
      <div className="vz-sect"><h3>Property</h3>{kv([['Area', d.area ? `${d.area} sqft` : null], ['BHK', d.bhk ? `${d.bhk} BHK` : null], ['Tower / unit', flat(d)], ['Floor', d.flat?.floor || null],
        ['Locality', d.micro_market || d.locality], ['City', d.city], ['Occupancy', d.occupancy]])}</div>
      <div className="vz-sect"><h3>Pricing</h3>{kv([['Asking', formatPrice(d.ask)], ['OH price', formatPrice(d.oh_price)], ['Variation', variation == null ? null : `${variation > 0 ? '+' : ''}${variation.toFixed(1)}%`]])}</div>
      <div className="vz-sect"><h3>Seller &amp; source</h3>{kv([['Seller', d.seller], ['Phone', d.phone], ['Source', d.channel], ['POC', d.owner], ['Lead', d.lead ? `${d.lead.ref}${d.lead.raw_stage ? ` · ${d.lead.raw_stage}` : ''}` : null]])}</div>
      <div className="vz-sect"><h3>Visit</h3>{kv([['Slot', `${fdwIso(d.date)} · ${timeLabel(d.time)}`], ['Field exec', d.exec], ['Access', d.access], ['Rescheduled', d.moved ? `${d.moved}×` : 'Never'], ['Form submitted', d.submitted_at ? fdt(d.submitted_at) : 'Not yet']])}</div>
    </>
  );
}

function Timeline({ d }) {
  const items = [...d.activity, ...d.history.map((h) => ({ at: h.at, title: h.action === 'visit_approved' ? 'Visit audit approved' : 'Visit audit sent back to the FE', who: h.who, source: 'Visits',
    text: Object.entries(h.notes || {}).map(([k, v]) => `${CHECKS.find((c) => c[0] === k)?.[1] || k}: ${v}`).join(' · ') }))].sort((a, b) => String(b.at).localeCompare(String(a.at)));
  return (
    <div className="vz-sect"><h3>Journey timeline · {items.length}</h3>
      <div className="vz-tl">{items.map((e, i) => (
        <div key={`${e.at}-${i}`}><small>{fdt(e.at)}</small><span><b>{e.title}</b>{e.text ? ` · ${e.text}` : ''}<br /><span className="vz-who">{[e.who, e.source].filter(Boolean).join(' · ')}</span></span></div>
      ))}{!items.length && <div className="vz-note">Nothing yet</div>}</div>
    </div>
  );
}

function VisitPanel({ d, onSaved }) {
  const r = d.report;
  const [label, tone] = pill(d);
  const back = d.history[0]?.action === 'visit_sent_back' && d.column === 'sched' ? d.history[0] : null;
  return (
    <div className="vz-sect">
      <div className="vz-avh">
        <div><Ic n="calendar" /><span><small>Visit</small><b>{fdwIso(d.date)} · {timeLabel(d.time)}</b></span></div>
        <div><Ic n="user" /><span><small>Field executive</small><b>{d.exec}</b></span></div>
        <div><Ic n="note" /><span><small>Status</small><b><span className={`vz-avs ${tone}`}>{label}</span></b></span></div>
        {(d.note || d.access) && <div className="vz-avinfo"><Ic n="note" /><span><small>Notes for the FE{d.access ? ` · ${d.access}` : ''}</small><b>{d.note || d.access}</b></span></div>}
      </div>
      {back && (
        <div className="vz-acard vz-rret"><Ic n="alert" /><div><b>Sent back to {d.exec} by {back.who} on {fd(back.at)}</b>
          <ul>{Object.entries(back.notes).map(([k, v]) => <li key={k}>{CHECKS.find((c) => c[0] === k)?.[1] || k}: {v}</li>)}</ul>
          <div className="vz-note">The FE resubmits the visit form in the Forms app; it comes back to Completed when they do.</div></div></div>
      )}
      {r && d.column === 'comp' && <Review d={d} onSaved={onSaved} />}
      {r && d.review?.action === 'visit_approved' && d.column === 'appr' && <div className="vz-acard vz-aok"><Ic n="check" /> <b>Approved by {d.review.who} on {fd(d.review.at)}</b></div>}
      {r ? <Report d={d} r={r} /> : <p className="vz-note">The report appears here once {d.exec} submits the visit form in the Forms app.</p>}
    </div>
  );
}

function insights(d, r) {
  const out = [];
  if (d.ask && d.oh_price) { const v = ((d.ask - d.oh_price) / d.oh_price) * 100; out.push([v > 8 ? 'warn' : 'good', 'rupee', `Owner asks ${formatPrice(d.ask)}, ${v >= 0 ? '+' : ''}${v.toFixed(1)}% vs OH price ${formatPrice(d.oh_price)}`]); }
  const fl = parseInt(d.flat?.floor, 10), tot = parseInt(r.total_floors_tower, 10);
  if (fl && tot) out.push([fl >= tot ? 'warn' : 'good', 'layers', fl >= tot ? `Top floor of ${tot}: usually trades below the mid-floor price` : `Floor ${fl} of ${tot}`]);
  const lifts = parseInt(r.total_lifts, 10), flats = parseInt(r.total_flats_floor, 10);
  if (lifts >= 0 && flats) out.push([lifts && flats / lifts <= 3 ? 'good' : 'warn', 'lift', `${flats} flats per floor share ${lifts} lift${lifts === 1 ? '' : 's'}`]);
  if (r.exit_facing) { const good = ['North', 'East', 'North-East'].includes(r.exit_facing); out.push([good ? 'good' : 'neutral', 'compass', `Main door faces ${r.exit_facing}${good ? ': a facing buyers often ask for' : ''}`]); }
  const views = (r.balcony_details || []).map((b) => b.view);
  if (views.some((x) => ['Park/Playground', 'Swimming Pool', 'Garden', 'Club'].includes(x))) out.push(['good', 'eye', 'Green or amenity view from a balcony']);
  if (views.includes('Road')) out.push(['warn', 'car', 'Road-facing balcony: check noise']);
  if (r.gas_pipeline === 'No') out.push(['warn', 'flame', 'No piped gas']);
  if (r.parking === 'No Parking') out.push(['warn', 'car', 'No parking']);
  return out;
}

const DIRS = ['North', 'North-East', 'East', 'South-East', 'South', 'South-West', 'West', 'North-West'];
function Compass({ r }) {
  const pt = (dir, rad) => { const t = ((DIRS.indexOf(dir) * 45) - 90) * (Math.PI / 180); return [100 + rad * Math.cos(t), 100 + rad * Math.sin(t)]; };
  const bals = (r.balcony_details || []).filter((b) => DIRS.includes(b.facing));
  return (
    <svg viewBox="0 0 200 200" className="vz-csvg" role="img" aria-label={`Exit facing ${r.exit_facing || 'not captured'}`}>
      <circle cx="100" cy="100" r="78" fill="none" stroke="var(--border)" strokeWidth="1.5" /><circle cx="100" cy="100" r="52" fill="none" stroke="var(--border)" strokeDasharray="3 4" />
      {['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'].map((l, i) => { const t = ((i * 45) - 90) * (Math.PI / 180); return <text key={l} x={100 + 93 * Math.cos(t)} y={100 + 93 * Math.sin(t) + 4} textAnchor="middle" fontSize={i % 2 ? 9 : 11} fontWeight={i % 2 ? 500 : 700} fill="var(--text-muted)">{l}</text>; })}
      {DIRS.includes(r.exit_facing) && (() => { const [x, y] = pt(r.exit_facing, 70); return <><line x1="100" y1="100" x2={x} y2={y} stroke="var(--brand)" strokeWidth="4" strokeLinecap="round" /><circle cx={x} cy={y} r="7" fill="var(--brand)" /><text x={x} y={y + 3.5} textAnchor="middle" fontSize="8" fontWeight="700" fill="#fff">D</text></>; })()}
      {bals.map((b, i) => { const [x, y] = pt(b.facing, 52 - (i % 2 ? 14 : 0)); return <g key={i}><circle cx={x} cy={y} r="8" fill="var(--vz-visit)" /><text x={x} y={y + 3.5} textAnchor="middle" fontSize="8.5" fontWeight="700" fill="#fff">B{i + 1}</text></g>; })}
      <circle cx="100" cy="100" r="4" fill="var(--text)" />
    </svg>
  );
}

const FURNISH = ['Lights', 'Fans', 'Modular Kitchen', 'Chimney', 'Almirahs', 'ACs', 'Geysers'];
function Report({ d, r }) {
  const ins = insights(d, r);
  const tiles = [['bed', 'Configuration', d.bhk ? `${d.bhk} BHK` : null], ['ruler', 'Area', d.area ? `${d.area} sqft` : null], ['layers', 'Floor', d.flat?.floor ? `${d.flat.floor}${r.total_floors_tower ? ` of ${r.total_floors_tower}` : ''}` : null],
    ['bath', 'Bathrooms', r.bathrooms], ['balcony', 'Balconies', r.balconies], ['car', 'Parking', r.parking], ['sofa', 'Furnishing', r.furnishing], ['flame', 'Piped gas', r.gas_pipeline],
    ['lift', 'Lifts', r.total_lifts], ['home', 'Flats per floor', r.total_flats_floor]];
  const extra = list(r.extra_area), fdet = list(r.furnishing_details);
  return (
    <div className="vz-arep">
      {ins.length > 0 && <div className="vz-ains">{ins.map(([k, i, t]) => <div key={t} className={`vz-ain ${k}`}><Ic n={i} s={16} /><span>{t}</span></div>)}</div>}
      <div className="vz-atg">{tiles.map(([i, k, v]) => <div key={k} className={`vz-at${v == null || v === '' ? ' miss' : ''}`}><Ic n={i} s={20} /><small>{k}</small><b>{v == null || v === '' ? '—' : String(v)}</b></div>)}</div>
      <div className="vz-arg">
        <div className="vz-acard"><h3><Ic n="compass" /> Facing</h3>
          <div className="vz-acmp2"><Compass r={r} /><ul className="vz-aleg"><li><i style={{ background: 'var(--brand)' }} />Main door · <b>{r.exit_facing || '—'}</b></li>
            {(r.balcony_details || []).map((b, i) => <li key={i}><i style={{ background: 'var(--vz-visit)' }} />B{i + 1} {b.attached_to || 'Balcony'} · <b>{b.facing || '—'}</b> · {b.view || '—'} view</li>)}</ul></div></div>
        <div className="vz-acard"><h3><Ic n="sofa" /> Rooms &amp; fittings</h3>
          <div className="vz-aflab">Extra area</div><div className="vz-achs">{extra.length ? extra.map((x) => <span key={x} className="vz-ach on">{x}</span>) : <span className="vz-note">—</span>}</div>
          <div className="vz-aflab" style={{ marginTop: 12 }}>Furnishing {r.furnishing ? `· ${r.furnishing}` : ''}</div>
          <div className="vz-achs">{[...new Set([...FURNISH, ...fdet])].map((x) => <span key={x} className={`vz-ach ${fdet.includes(x) ? 'on' : 'off'}`}>{x}</span>)}</div></div>
      </div>
      <div className="vz-acard"><h3><Ic n="camera" /> Photos &amp; video <span className="vz-note">{(r.photos || []).length} photos</span></h3>
        {(r.photos || []).length > 0 ? <div className="vz-agal">{r.photos.map((p) => <figure key={p.url}><a href={p.url} target="_blank" rel="noopener noreferrer"><img src={p.url} alt={p.label} loading="lazy" /></a><figcaption>{p.label}</figcaption></figure>)}</div>
          : <div className="vz-note">No photos on the form</div>}
        <VideoEmbed url={r.video_link} />
      </div>
      {r.visit_remarks && <div className="vz-acard"><h3><Ic n="note" /> FE remarks</h3><blockquote className="vz-arem">{r.visit_remarks}<cite>{d.exec}{r.at ? ` · ${fd(r.at)}` : ''}</cite></blockquote></div>}
    </div>
  );
}

function VideoEmbed({ url }) {
  if (!url) return <div className="vz-note" style={{ marginTop: 8 }}>No walkthrough video link</div>;
  let m = url.match(/(?:youtu\.be\/|youtube\.com\/(?:watch\?v=|shorts\/|embed\/))([\w-]{6,})/);
  if (m) return <iframe className="vz-vpl" src={`https://www.youtube-nocookie.com/embed/${m[1]}`} title="Walkthrough video" allow="fullscreen; picture-in-picture" allowFullScreen />;
  m = url.match(/drive\.google\.com\/file\/d\/([\w-]+)/);
  if (m) return <iframe className="vz-vpl" src={`https://drive.google.com/file/d/${m[1]}/preview`} title="Walkthrough video" allow="fullscreen" allowFullScreen />;
  if (/\.(mp4|webm|mov|m4v)(\?|#|$)/i.test(url)) return <video className="vz-vpl" controls preload="metadata" playsInline src={url} />;
  const gp = /photos\.app\.goo\.gl|photos\.google\.com/.test(url);
  return (
    <div className="vz-vph"><Ic n="video" s={28} /><b>{gp ? "Google Photos links can't play inside the CRM" : "This link can't play here"}</b>
      <small>{gp ? 'Google Photos blocks embedding. A Google Drive or YouTube link plays here.' : 'Open it in a new tab to watch.'}</small>
      <a className="vz-btn vz-sm" href={url} target="_blank" rel="noopener noreferrer"><Ic n="link" s={14} /> Open video ↗</a></div>
  );
}

function Review({ d, onSaved }) {
  const [checks, setChecks] = useState({});
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(false);
  const ok = CHECKS.filter(([k]) => checks[k] === 'ok').length;
  const issues = CHECKS.filter(([k]) => checks[k] === 'issue');
  const toggle = (k, v) => setChecks((c) => ({ ...c, [k]: c[k] === v ? null : v }));
  const decide = async (decision) => {
    setBusy(true);
    const res = await send('post', `/api/visits/${encodeURIComponent(d.id)}/review`, { decision, checks, notes });
    setBusy(false);
    if (res) { toast(decision === 'approve' ? 'Visit approved' : `Sent back to ${d.exec}`); onSaved(); }
  };
  return (
    <div className="vz-acard vz-rvw">
      <h3><Ic n="check" /> POC verification <span className="vz-note">{ok} of {CHECKS.length} verified{issues.length ? ` · ${issues.length} issue${issues.length > 1 ? 's' : ''}` : ''}</span></h3>
      <p className="vz-note">Watch the walkthrough, check each part against the photos and video, then approve or send it back to {d.exec}.</p>
      <div className="vz-rvg">
        <div className="vz-rvv"><VideoEmbed url={d.report.video_link} />{d.report.video_link && <a className="vz-rvlink" href={d.report.video_link} target="_blank" rel="noopener noreferrer"><Ic n="link" s={14} /> {d.report.video_link.length > 48 ? `${d.report.video_link.slice(0, 48)}…` : d.report.video_link}</a>}</div>
        <ol className="vz-rvl">{CHECKS.map(([k, l, i, sum]) => (
          <li key={k} className={checks[k] || ''}>
            <div className="vz-rvh"><Ic n={i} /><span><b>{l}</b><small>{sum(d, d.report) || '—'}</small></span>
              <div className="vz-rvb">
                <button type="button" data-rv="ok" aria-pressed={checks[k] === 'ok'} aria-label={`${l} verified`} disabled={!d.can_save} onClick={() => toggle(k, 'ok')}><Ic n="check" s={16} /></button>
                <button type="button" data-rv="issue" aria-pressed={checks[k] === 'issue'} aria-label={`${l} has an issue`} disabled={!d.can_save} onClick={() => toggle(k, 'issue')}><Ic n="alert" s={16} /></button>
              </div></div>
            {checks[k] === 'issue' && <textarea rows={2} value={notes[k] || ''} onChange={(e) => setNotes((n) => ({ ...n, [k]: e.target.value }))} placeholder="What's wrong? The FE will see this note." />}
          </li>
        ))}</ol>
      </div>
      <div className="vz-rvf">
        <button type="button" className="vz-btn" disabled={!issues.length || busy || !d.can_save} onClick={() => decide('send_back')}>Send back to FE</button>
        <button type="button" className="vz-btn vz-pri" disabled={ok !== CHECKS.length || busy || !d.can_save} onClick={() => decide('approve')}>Approve visit</button>
      </div>
      {!d.can_save ? <p className="vz-note vz-rvhint">You can look at this visit but not approve it.</p>
        : ok < CHECKS.length && !issues.length && <p className="vz-note vz-rvhint">Mark all {CHECKS.length} parts as verified to approve, or flag an issue to send it back.</p>}
    </div>
  );
}

// ── Modals ──

function Modal({ title, sub, children, foot, onClose }) {
  useEffect(() => { const esc = (e) => e.key === 'Escape' && onClose(); document.addEventListener('keydown', esc); return () => document.removeEventListener('keydown', esc); }, [onClose]);
  return createPortal(
    <div className="vz-mscrim" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="vz-dialog" role="dialog" aria-modal="true" aria-label={title}>
        <div className="vz-mh"><h2>{title}</h2>{sub && <p>{sub}</p>}</div>
        <div className="vz-mb">{children}</div>
        <div className="vz-mf">{foot}</div>
      </div>
    </div>,
    document.body,
  );
}

function ScheduleModal({ lead: given, leads, onClose, onDone }) {
  const [lead, setLead] = useState(given);
  const { data: people } = useGet('/api/visits/people');
  const startDay = new Date().toLocaleString('en-GB', { ...IST, hour: 'numeric', hour12: false }) >= 17 ? 1 : 0;
  const [st, setSt] = useState({ exec: '', day: startDay, h: null, access: ACCESS[0], info: '', poc: '' });
  const date = addDays(todayIso(), st.day);
  const execs = useMemo(() => {
    const all = people?.execs || [];
    const here = lead ? all.filter((e) => e.cities.includes(lead.city)) : [];
    return [...here, ...all.filter((e) => !here.includes(e))];
  }, [people, lead]);
  const exec = execs.find((e) => e.name === st.exec);
  useEffect(() => { if (!st.exec && execs.length) setSt((s) => ({ ...s, exec: execs[0].name })); }, [execs]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!lead || !people) return;
    const m = people.assignees.find((a) => a.name.toLowerCase() === String(lead.rm).toLowerCase());
    setSt((s) => ({ ...s, poc: m?.email || '' }));
  }, [lead, people]);
  const { data: busy } = useGet(st.exec ? `/api/visits/slots?exec=${encodeURIComponent(st.exec)}&date=${date}` : null);
  const nowH = +new Date().toLocaleString('en-GB', { ...IST, hour: 'numeric', hour12: false });
  const taken = (h) => (busy?.busy || []).find((b) => Math.abs(toMin(b.time) - h * 60) < 30);
  const [err, setErr] = useState('');
  const [saving, setSaving] = useState(false);
  const direct = lead?.kind === 'D';

  const submit = async () => {
    if (!lead) return setErr('Pick a property');
    if (!exec) return setErr('Pick a field executive');
    if (st.h == null) return setErr('Pick a free slot');
    if (direct && !exec.phone) return setErr(`${exec.name} has no phone in the Forms app, so Direct can't book them`);
    if (!direct && !lead.sub_id) return setErr('This CP lead has no submission id');
    setErr(''); setSaving(true);
    const time = `${String(st.h).padStart(2, '0')}:00`;
    const res = direct
      ? await send('post', '/api/direct/visits/schedule', { oh_id: lead.ref, schedule_date: date, schedule_time: time, field_exec_phone: exec.phone, assigned_by_email: st.poc || undefined })
      : await send('post', `/api/cp/admin/submissions/${lead.sub_id}/schedule-visit`, { schedule_date: date, schedule_time: time, field_exec_id: exec.id });
    if (res && (st.info.trim() || st.access !== ACCESS[0])) await send('post', '/api/visits/notes', { lead: lead.ref, access: st.access, info: st.info.trim() });
    setSaving(false);
    if (res) { toast(`Visit booked · ${exec.name}, ${fdwIso(date)} ${hLabel(st.h)}`); onDone(); }
  };

  return (
    <Modal title="Schedule visit" sub={lead ? `${lead.society} · ${flat(lead)} · ${lead.ref}` : 'Choose a qualified property'} onClose={onClose}
      foot={<>{err && <span className="vz-err">{err}</span>}<button type="button" className="vz-btn vz-ghost" onClick={onClose}>Cancel</button>
        <button type="button" className="vz-btn vz-pri" disabled={saving} onClick={submit}>{saving ? 'Booking…' : 'Schedule & notify FE'}</button></>}>
      {!given && (
        <label className="vz-f">Property
          <select value={lead?.ref || ''} onChange={(e) => { setLead(leads.find((l) => l.ref === e.target.value) || null); setSt((s) => ({ ...s, exec: '', h: null })); }}>
            <option value="">Choose a qualified lead…</option>
            {leads.map((l) => <option key={l.ref} value={l.ref}>{l.society} · {flat(l)} ({l.ref} · {l.rm})</option>)}
          </select>
          {!leads.length && <span className="vz-note">No qualified lead is waiting for a visit.</span>}
        </label>
      )}
      <div className="vz-fr">
        <label className="vz-f">Field executive
          <select value={st.exec} onChange={(e) => setSt({ ...st, exec: e.target.value, h: null })}>
            {!people && <option>Loading…</option>}
            {execs.map((e) => <option key={e.id} value={e.name}>{e.name}{e.cities.length ? ` · ${e.cities.slice(0, 2).join(', ')}` : ''}{direct && !e.phone ? ' (no phone)' : ''}</option>)}
          </select>
        </label>
        <label className="vz-f">Date
          <select value={st.day} onChange={(e) => setSt({ ...st, day: +e.target.value, h: null })}>
            {[0, 1, 2, 3, 4, 5, 6].map((o) => { const iso = addDays(todayIso(), o); return <option key={o} value={o}>{o === 0 ? 'Today, ' : o === 1 ? 'Tomorrow, ' : ''}{fdwIso(iso)}</option>; })}
          </select>
        </label>
      </div>
      <div>
        <div className="vz-note" style={{ marginBottom: 6 }}>Free one-hour slots on the FE's calendar</div>
        <div className="vz-slots">{HOURS.map((h) => {
          const t = taken(h), past = st.day === 0 && h <= nowH;
          return <button key={h} type="button" disabled={!!t || past} aria-pressed={st.h === h} title={t ? `Taken: ${t.society || ''} ${[t.tower, t.unit].filter(Boolean).join('-')} at ${timeLabel(t.time)}` : ''}
            onClick={() => setSt({ ...st, h })}>{slotLabel(h)}</button>;
        })}</div>
      </div>
      {direct && (
        <label className="vz-f">POC (assigned by)
          <select value={st.poc} onChange={(e) => setSt({ ...st, poc: e.target.value })}>
            <option value="">Me</option>{(people?.assignees || []).map((a) => <option key={a.email} value={a.email}>{a.name}</option>)}
          </select>
        </label>
      )}
      <label className="vz-f">Access<select value={st.access} onChange={(e) => setSt({ ...st, access: e.target.value })}>{ACCESS.map((a) => <option key={a}>{a}</option>)}</select></label>
      <label className="vz-f">Notes for the FE <span className="vz-note">optional</span>
        <textarea rows={3} value={st.info} onChange={(e) => setSt({ ...st, info: e.target.value })} placeholder="e.g. Tenant Rahul: 98xxxxxx10, call before reaching. Keys with guard at Tower B gate." /></label>
      <div className="vz-checks"><Ic n="check" s={16} /> The FE and the POC get the visit on WhatsApp, as when it is booked in {!lead ? 'the portals' : direct ? 'Direct' : 'the CP portal'}.</div>
    </Modal>
  );
}

function CancelModal({ d, onClose, onDone }) {
  const [reason, setReason] = useState(CANCEL_REASONS[0]);
  const [other, setOther] = useState('');
  const [target, setTarget] = useState('qualified');
  const [follow, setFollow] = useState(addDays(todayIso(), 1));
  const [saving, setSaving] = useState(false);
  const kind = d.lead?.kind;
  const submit = async () => {
    const why = reason === 'Other' ? other.trim() : reason;
    if (!why) return toast('Say why the visit is cancelled', 'error');
    setSaving(true);
    const res = kind === 'D' ? await send('post', '/api/direct/visits/cancel', { oh_id: d.lead.ref, reason: why, target_stage: target, ...(target === 'follow_up' && { follow_up_at: follow }),
      ...(target === 'rejected_post_visit' && { stage_reason: 'visit_cancelled' }) })
      : kind === 'C' ? await send('post', `/api/cp/admin/submissions/${d.lead.sub_id}/cancel-visit`, { reason: why })
        : await send('post', `/api/forms/visit/dead/${encodeURIComponent(d.id)}`, { reason: why });
    setSaving(false);
    if (res) { toast('Visit cancelled'); onDone(); }
  };
  return (
    <Modal title="Cancel visit" sub={`${d.society} · ${flat(d)} · ${d.id}`} onClose={onClose}
      foot={<><button type="button" className="vz-btn vz-ghost" onClick={onClose}>Keep visit</button><button type="button" className="vz-btn vz-pri vz-dangerbg" disabled={saving} onClick={submit}>{saving ? 'Cancelling…' : 'Cancel visit'}</button></>}>
      <label className="vz-f">Reason<select value={reason} onChange={(e) => setReason(e.target.value)}>{CANCEL_REASONS.map((r) => <option key={r}>{r}</option>)}</select></label>
      {reason === 'Other' && <label className="vz-f">What happened<input value={other} onChange={(e) => setOther(e.target.value)} /></label>}
      {kind === 'D' && (
        <div className="vz-fr">
          <label className="vz-f">Move the Direct lead to
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="qualified">Qualified (book again later)</option><option value="follow_up">Follow up</option><option value="rejected_post_visit">Rejected after visit</option>
            </select></label>
          {target === 'follow_up' && <label className="vz-f">Follow-up on<input type="date" value={follow} min={todayIso()} onChange={(e) => setFollow(e.target.value)} /></label>}
        </div>
      )}
      <div className="vz-note">{kind === 'D' ? 'Cancelled through Direct, as its Cancel visit does.' : kind === 'C' ? 'Cancelled through the CP portal; the CP lead moves to Visit cancelled.' : 'Cancelled in the Forms app.'} The FE and the POC get the usual WhatsApp.</div>
    </Modal>
  );
}
