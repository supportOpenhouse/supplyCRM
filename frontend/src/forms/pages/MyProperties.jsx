import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../../api/client.js';
import { IconCalendar, IconChevronDown, IconClose, IconSearch } from '../../components/icons.jsx';
import PageState from '../../components/PageState.jsx';
import ReadOnly from '../../components/ReadOnly.jsx';
import SlideText, { slideOnHover } from '../../components/SlideText.jsx';
import SearchableMultiSelect from '../../components/SearchableMultiSelect.jsx';
import Pager from '../../components/units/Pager.jsx';
import { useFilters } from '../../components/units/Toolbar.jsx';
import { STAGE_COLOR } from '../../components/units/bits.jsx';
import { formatDateShort, todayISO } from '../../utils/format.js';
import { toast } from '../../utils/toast.js';
import useGet from '../../utils/useGet.js';
import { useModalExit } from '../../utils/useModalExit.js';
import { useOptions } from '../kit.jsx';
import './MyProperties.css';

// Forms' own stages, the latest form sent wins. Shared with the admin panel, which has "Got Replicated" too.
export const STAGES = {
  scheduled: ['Scheduled', 'Visit scheduled'], visited: ['Visited', 'Visit done'], token: ['Token Req', 'Token'], deal: ['Deal Terms', 'Token'], ama: ['AMA Req', 'AMA'],
  amasigned: ['AMA Signed', 'AMA'], listed: ['Listed', 'Listed'], cpbill: ['CP Bill', 'Listed'], final: ['Key Handover', 'Handover'],
  refunded: ['Cancelled Post Token', 'Lost'], dead: ['Cancelled', 'Lost'],
};
export const STEPS = [['Schedule', 'schedule_submitted_at'], ['Visit', 'visit_submitted_at'], ['Token Req', 'token_submitted_at'], ['Deal Terms', 'token_deal_submitted_at'],
  ['AMA Req', 'ama_submitted_at'], ['AMA Signed', 'pending_request_submitted_at'], ['Listing', 'listing_submitted_at'], ['CP Bill', 'cp_bill_submitted_at'], ['Key Handover', 'final_submitted_at']];
export function stageOf(p) {
  if (p.replicated) return 'replicated';
  if (p.is_dead) return 'dead';
  if (p.is_token_refunded) return 'refunded';
  if (p.final_submitted_at) return 'final';
  if (p.cp_bill_submitted_at) return 'cpbill';
  if (p.listing_submitted_at) return 'listed';
  if (p.pending_request_submitted_at) return 'amasigned';
  if (p.ama_submitted_at) return 'ama';
  if (p.token_deal_submitted_at) return 'deal';
  if (p.token_submitted_at || p.token_is_draft) return 'token';
  if (p.visit_submitted_at) return 'visited';
  return p.schedule_submitted_at ? 'scheduled' : '';
}
export function Stage({ p }) {
  const key = stageOf(p);
  const [label, color] = key === 'replicated' ? ['Got Replicated', 'Future prospect'] : STAGES[key] || ['—'];
  return <SlideText>{color && <span className="stage-dot" style={{ background: STAGE_COLOR[color] }} />}{key === 'token' && p.token_is_draft ? 'Token (Draft)' : label}</SlideText>;
}
export const unitOf = (p) => [p.tower_no, p.unit_no].filter(Boolean).join('-');
export const Tier = ({ p }) => (p.society_category ? <span className="city-chip un-tier">L{p.society_category}</span> : null);

// Count boxes on the stages. The counts are of `rows` (what the search leaves).
export function Boxes({ rows, stages, picked, onPick }) {
  const counts = {};
  rows.forEach((p) => { const k = stageOf(p); counts[k] = (counts[k] || 0) + 1; });
  const box = (key, label, n, on, onClick, color) => (
    <button key={key} type="button" aria-pressed={on} className={on ? 'count-pill count-pill-active' : 'count-pill'} onClick={onClick} {...slideOnHover}>
      <div className="num" style={color ? { color } : undefined}>{n.toLocaleString('en-IN')}</div><SlideText passive className="lbl">{label.toUpperCase()}</SlideText>
    </button>
  );
  return (
    <div className="stage-counts un-boxes un-boxes-fill">
      <div className="stage-pills">
        {box('all', 'ALL', rows.length, !picked.length, () => onPick([]))}
        {Object.entries(stages).map(([k, [label, color]]) => box(k, label, counts[k] || 0, picked.includes(k), () => onPick(picked.includes(k) ? picked.filter((x) => x !== k) : [...picked, k]), STAGE_COLOR[color]))}
      </div>
    </div>
  );
}
export const PAGE = 50;
export function paged(rows, params) {
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const page = Math.min(pages, Math.max(1, Number(params.get('page')) || 1));
  return { page, pages, page_size: PAGE, total: rows.length, items: rows.slice((page - 1) * PAGE, page * PAGE) };
}

const time12 = (t) => { if (!t) return ''; const [h, m] = t.split(':'); const n = Number(h); return `${n % 12 || 12}:${m} ${n >= 12 ? 'PM' : 'AM'}`; };
const VISIT = { overdue: ['Overdue', 'var(--red)'], pending: ['Pending', 'var(--amber)'], done: ['Done', 'var(--green)'], cancelled: ['Cancelled', 'var(--text-faint)'] };      // the worst one colours a person's day
function visitOf(p) {
  if (p.is_dead) return 'cancelled';
  if (p.visit_submitted_at) return 'done';
  return p.schedule_date && p.schedule_date < todayISO() ? 'overdue' : 'pending';
}
const Dot = ({ v }) => <span className="stage-dot" style={{ background: VISIT[v][1] }} />;
const iso = (y, m, d) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;

// The month's visits, by day and person; a person opens their day, a visit there goes to onPick.
export function VisitCalendar({ rows, onPick, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [month, setMonth] = useState(() => new Date(new Date().getFullYear(), new Date().getMonth(), 1));
  const [day, setDay] = useState(null);       // [date, person]
  const [y, m] = [month.getFullYear(), month.getMonth()];
  const shift = (n) => setMonth(new Date(y, m + n, 1));
  const visits = rows.filter((p) => p.schedule_date?.startsWith(iso(y, m, 1).slice(0, 8)));
  const who = (p) => p.field_exec || 'Unassigned';
  const worst = (list) => Object.keys(VISIT).find((v) => list.some((p) => visitOf(p) === v));
  const people = (d) => {
    const on = visits.filter((p) => p.schedule_date === d);
    return [...new Set(on.map(who))].sort().map((name) => [name, on.filter((p) => who(p) === name)]);
  };
  const list = day && visits.filter((p) => p.schedule_date === day[0] && who(p) === day[1]).sort((a, b) => (a.schedule_time || '').localeCompare(b.schedule_time || ''));
  return createPortal(
    <div className={backdropClass} onClick={onClose}>
      <div className="modal modal-detail" role="dialog" aria-modal="true" aria-label="Visit Calendar" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row"><h3>Visit Calendar</h3><button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button></div>
        {day ? (
          <>
            <div className="fm-cal-nav">
              <button type="button" className="btn-ghost" onClick={() => setDay(null)}>← Back</button>
              <strong>{day[1]} · {formatDateShort(day[0])}</strong>
            </div>
            {list.map((p) => (
              <button key={p.uid} type="button" className="fm-cal-visit" onClick={() => { onPick(p.uid); onClose(); }}>
                <strong>{time12(p.schedule_time) || 'All day'}</strong>
                <span className="fm-cal-flat"><SlideText><Tier p={p} />{[unitOf(p), p.society_name].filter(Boolean).join(' · ') || p.uid}</SlideText>
                  <SlideText className="un-sub">{[p.uid, p.owner_broker_name].filter(Boolean).join(' · ')}</SlideText></span>
                <span><Dot v={visitOf(p)} />{VISIT[visitOf(p)][0]}</span>
              </button>
            ))}
          </>
        ) : (
          <>
            <div className="fm-cal-nav">
              <button type="button" className="btn-ghost" onClick={() => shift(-1)}>← Prev</button>
              <strong>{month.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</strong>
              <button type="button" className="btn-ghost" onClick={() => shift(1)}>Next →</button>
              <button type="button" className="btn-link" onClick={() => setMonth(new Date(new Date().getFullYear(), new Date().getMonth(), 1))}>Today</button>
              <span className="fm-cal-legend">{['done', 'pending', 'overdue', 'cancelled'].map((v) => <span key={v}><Dot v={v} />{VISIT[v][0]} <b>{visits.filter((p) => visitOf(p) === v).length}</b></span>)}</span>
            </div>
            <div className="fm-cal">
              {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d) => <div key={d} className="fm-cal-dow">{d}</div>)}
              {Array.from({ length: month.getDay() }, (_, i) => <div key={`x${i}`} />)}
              {Array.from({ length: new Date(y, m + 1, 0).getDate() }, (_, i) => iso(y, m, i + 1)).map((d) => (
                <div key={d} className={`fm-cal-cell ${d === todayISO() ? 'fm-cal-today' : ''}`}>
                  <div className="muted">{Number(d.slice(8))}</div>
                  {people(d).map(([name, v]) => (
                    <button key={name} type="button" title={`${name}: ${v.length} visit${v.length === 1 ? '' : 's'}`} onClick={() => setDay([d, name])}>
                      <Dot v={worst(v)} /><span>{name.split(' ')[0]}</span><b>{v.length}</b>
                    </button>
                  ))}
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </div>, document.body);
}

const Item = ({ label, children }) => <div className="field-row"><span className="field-lbl">{label}</span><span className="field-val">{children || children === 0 ? children : '—'}</span></div>;

// Re-assign / reschedule a visit that isn't done yet. Forms' own box: the date and time go along as shown.
function Move({ p, onSaved }) {
  const names = useOptions()?.options.assignedToList;
  const [exec, setExec] = useState('');
  const [date, setDate] = useState(p.schedule_date || '');
  const [time, setTime] = useState(p.schedule_time || '');
  async function save() {
    if (!exec && !date && !time) { toast('Change at least one field', 'error'); return; }
    if (date && date < todayISO()) { toast('Cannot schedule in the past', 'error'); return; }
    const say = [exec && `Re-assign to ${exec}`, (date || time) && `Reschedule to ${date ? formatDateShort(date) : '(same)'} at ${time12(time) || '(same)'}`].filter(Boolean);
    if (!window.confirm(`${p.uid}:\n${say.join('\n')}\n\nProceed?`)) return;
    const id = encodeURIComponent(p.uid);
    try {
      await api.post(`/api/forms/visit/update/${id}`, { ...(exec && { field_exec: exec }), ...(date && { schedule_date: date }), ...(time && { schedule_time: time }) }, { toast: 'Updated successfully' });
    } catch { return; }       // the client has shown why
    if (!exec) api.post(`/api/forms/visit/notify/${id}`, undefined, { silent: true }).catch(() => {});       // a re-assign sends its own WhatsApp
    onSaved();
  }
  return (
    <ReadOnly page="forms_my_properties">
      <div className="fm-move">
        <label>Re-assign To<SearchableMultiSelect single options={names || []} value={exec} onChange={(v) => setExec(v || '')} placeholder="Select…" disabled={!names} /></label>
        <label>Reschedule<input type="date" value={date} min={todayISO()} onChange={(e) => setDate(e.target.value)} /></label>
        <label>Time<input type="time" value={time} onChange={(e) => setTime(e.target.value)} /></label>
        <button type="button" className="btn-primary" onClick={save}>Update</button>
      </div>
    </ReadOnly>
  );
}

function Card({ p, open, onOpen, onSaved }) {
  const v = p.is_dead ? null : visitOf(p);
  return (
    <div className={`card-block fm-prop ${p.is_dead || p.is_token_refunded ? 'usr-inactive' : ''}`}>
      <button type="button" className="fm-prop-head" aria-expanded={open} onClick={onOpen}>
        <span className="fm-prop-name"><SlideText className="inv-td-society"><Tier p={p} />{[unitOf(p), p.society_name].filter(Boolean).join(' | ') || p.uid}</SlideText><span className="un-sub">{p.uid}</span></span>
        <span className="fm-prop-stage"><Stage p={p} /></span>
        <IconChevronDown size={16} />
      </button>
      {p.schedule_date && <div className="muted fm-prop-visit">Visit Scheduled: {formatDateShort(p.schedule_date)}{p.schedule_time && ` · ${time12(p.schedule_time)}`}{v && <span className="chip"><Dot v={v} />{VISIT[v][0]}</span>}</div>}
      {!p.is_dead && !p.is_token_refunded && (
        <ol className="un-steps">
          {STEPS.map(([label, col]) => {
            const draft = col === 'token_submitted_at' && p.token_is_draft;
            return <li key={col} className={draft ? 'now' : p[col] ? 'done' : ''}><strong>{label}</strong>{draft && <small>Draft</small>}</li>;
          })}
        </ol>
      )}
      {open && (
        <>
          <div className="un-fields">
            <Item label="UID">{p.uid}</Item><Item label="Source">{p.source}</Item><Item label="Society">{p.society_name}</Item><Item label="Locality">{p.locality}</Item>
            <Item label="Owner/Broker">{p.owner_broker_name}</Item><Item label="Phone">{p.contact_no}</Item><Item label="Unit No">{p.unit_no}</Item><Item label="Tower No">{p.tower_no}</Item>
            <Item label="Floor">{p.floor}</Item><Item label="Area (sqft)">{p.area_sqft}</Item><Item label="Configuration">{p.configuration}</Item><Item label="Ask (Lakhs)">{p.demand_price}</Item>
            <Item label="Schedule Date">{formatDateShort(p.schedule_date)}</Item><Item label="Schedule Time">{time12(p.schedule_time)}</Item>
            <Item label="Assigned By">{p.assigned_by}</Item><Item label="Assigned To">{p.field_exec}</Item>
          </div>
          {!p.is_dead && p.schedule_submitted_at && !p.visit_submitted_at && <Move key={`${p.schedule_date} ${p.schedule_time} ${p.field_exec}`} p={p} onSaved={onSaved} />}
        </>
      )}
    </div>
  );
}

export default function MyProperties() {
  const { data, error, reload } = useGet('/api/forms/my-properties');
  const [params, set] = useFilters();
  const applied = params.get('q') || '';
  const [q, setQ] = useState(applied);
  useEffect(() => { setQ(applied); }, [applied]);
  const [open, setOpen] = useState('');         // the uid of the open card
  const [calendar, setCalendar] = useState(false);
  if (!data) return <PageState error={error} label="Loading your properties" />;

  const picked = (params.get('stage') || '').split('|').filter(Boolean);
  const [desc, today] = [params.get('order') === 'desc', params.get('today') === '1'];
  const needle = applied.toLowerCase();
  const found = data.filter((p) => [p.uid, p.society_name, p.owner_broker_name].join('\n').toLowerCase().includes(needle) && (!today || p.schedule_date === todayISO()));
  const at = (p) => `${p.schedule_date}T${p.schedule_time || '99:99'}`;       // no time = last on its day; no date = last of all, either way
  const rows = found.filter((p) => !picked.length || picked.includes(stageOf(p)))
    .sort((a, b) => (!a.schedule_date || !b.schedule_date ? !a.schedule_date - !b.schedule_date : (desc ? -1 : 1) * at(a).localeCompare(at(b))));
  const page = paged(rows, params);
  return (
    <>
      {error && <div className="banner">{error}</div>}
      <div className="toolbar">
        <form className="search-form" onSubmit={(e) => { e.preventDefault(); set({ q: q.trim() }); }}>
          <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search your properties" placeholder="Search OH ID, society, name" />
          <button type="submit" className="btn-primary"><IconSearch size={16} /> Search</button>
          {applied && <button type="button" className="btn-ghost" onClick={() => set({ q: '' })}>Clear</button>}
        </form>
        <div className="view-toggle" role="group" aria-label="Order by visit date">
          <button type="button" className={desc ? '' : 'on'} title="Oldest visit date first" onClick={() => set({ order: '' })}>↑ Asc</button>
          <button type="button" className={desc ? 'on' : ''} title="Latest visit date first" onClick={() => set({ order: 'desc' })}>↓ Desc</button>
        </div>
        <button type="button" className={today ? 'pill pill-on' : 'pill'} aria-pressed={today} title="Only visits scheduled today" onClick={() => set({ today: today ? '' : '1' })}>Today</button>
        <button type="button" className="btn-ghost" onClick={() => setCalendar(true)}><IconCalendar size={16} /> View Visit Calendar</button>
      </div>
      <Boxes rows={found} stages={STAGES} picked={picked} onPick={(k) => set({ stage: k.join('|') })} />
      <Pager data={page} set={set} />
      {!rows.length && <div className="card-block"><div className="empty-state">No properties found</div></div>}
      {page.items.map((p) => <Card key={p.uid} p={p} open={open === p.uid} onOpen={() => setOpen(open === p.uid ? '' : p.uid)} onSaved={reload} />)}
      {calendar && <VisitCalendar rows={data} onClose={() => setCalendar(false)} onPick={(uid) => { set({ q: uid, stage: '', today: '' }); setOpen(uid); }} />}
    </>
  );
}
