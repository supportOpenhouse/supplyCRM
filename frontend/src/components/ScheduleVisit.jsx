import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import { toast } from '../utils/toast.js';
import useGet from '../utils/useGet.js';
import '../visits.css';

// The Schedule visit modal (the Supply OS prototype's), opened from a qualified lead on the Leads page. It books through Direct's and
// CP's own endpoints, so the Forms row, the lead's stage and the FE's WhatsApp happen exactly as when the portals book.
// `lead` = { ref, kind ('D' | 'C'), sub_id (CP), society, tower, unit, city, rm }. Modal is shared with the Visits page's Cancel visit.

const IST = { timeZone: 'Asia/Kolkata' };
const HOURS = [9, 10, 11, 12, 13, 14, 15, 16, 17, 18];
const ACCESS = ['Owner present', 'Keys with tenant · call 30 min before', 'Keys with CP', 'Keys with security / society office'];
const todayIso = () => new Date().toLocaleDateString('en-CA', IST);
const addDays = (iso, n) => new Date(new Date(`${iso}T00:00:00Z`).getTime() + n * 864e5).toISOString().slice(0, 10);
const fdwIso = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short' });
const hLabel = (h) => (h === 0 ? '12 AM' : h < 12 ? `${h} AM` : h === 12 ? '12 PM' : `${h - 12} PM`);
const slotLabel = (h) => `${hLabel(h)}–${hLabel(h + 1)}`;
const toMin = (t) => { const m = /^(\d{1,2}):(\d{2})/.exec(String(t || '')); return m ? +m[1] * 60 + +m[2] : null; };
const timeLabel = (t) => { const m = toMin(t); if (m == null) return t || '—'; const h = Math.floor(m / 60), mm = m % 60; return `${h % 12 || 12}${mm ? `:${String(mm).padStart(2, '0')}` : ''} ${h < 12 ? 'AM' : 'PM'}`; };
const flat = (x) => [x.tower, x.unit].filter(Boolean).join('-') || 'Unit not set';
const Check = () => <svg className="vz-ic" width={16} height={16} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg>;
async function send(method, url, body) {
  try {
    return await api[method](url, body) ?? true;
  } catch (e) {
    const d = e.data || {};
    toast(d.error === 'forms app rejected request' ? d.forms_response?.message || d.forms_response?.error || d.error : d.message || d.error || e.message, 'error');
    return null;
  }
}

export function Modal({ title, sub, children, foot, onClose }) {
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

export default function ScheduleModal({ lead: given, leads = [], onClose, onDone }) {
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
      <div className="vz-checks"><Check /> The FE and the POC get the visit on WhatsApp, as when it is booked in {!lead ? 'the portals' : direct ? 'Direct' : 'the CP portal'}.</div>
    </Modal>
  );
}
