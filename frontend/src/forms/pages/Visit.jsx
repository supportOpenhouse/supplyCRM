// Form 2, Visit Form (Audit) (Forms public/visit.html): what the field exec fills at the flat, in four steps. Nothing is kept until Submit, as in Forms.
// Re-assign / reschedule is the Supply Tracker's Edit; same calls.
import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client.js';
import { lookOnly, useAuth } from '../../contexts/AuthContext.jsx';
import { formatDateShort, todayISO } from '../../utils/format.js';
import { toast } from '../../utils/toast.js';
import { asList, Area, DateIn, Facts, Field, FLOORS, FormPage, Num, Pills, Popup, Radios, Section, Sel, Text, time12, toCloudinary, UidPicker, useForm, useOptions, useUid } from '../kit.jsx';
import './Visit.css';

const PAGE = 'forms_visit';
const STEPS = ['Rooms', 'Amenities', 'Structure', 'Balconies'];
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => String(a + i));
const text = (v) => (v == null ? '' : String(v));

// Camera and Gallery apart: many Android phones offer only the gallery otherwise.
function Photo({ f, put, k, cloudinary }) {
  const [busy, setBusy] = useState(false);
  async function send(e) {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    setBusy(true);
    try { put(k, await toCloudinary(cloudinary, file)); toast('Uploaded!', 'success'); } catch (err) { toast(`Upload failed: ${err.message}`, 'error'); } finally { setBusy(false); }
  }
  return (
    <div className="fm-upload">
      {f[k] && <a href={f[k]} target="_blank" rel="noopener noreferrer"><img src={f[k].replace('/image/upload/', '/image/upload/w_240,h_180,c_fill,q_auto,f_auto/')} alt="" /></a>}
      {busy ? <span className="muted">Uploading…</span> : (<>
        <label className="btn-ghost">Camera<input type="file" accept="image/*" capture="environment" hidden onChange={send} /></label>
        <label className="btn-ghost">Gallery<input type="file" accept="image/*" hidden onChange={send} /></label>
      </>)}
    </div>
  );
}

const viewsFor = (uid, o) => (/^OHG[CD]/.test(uid) ? [...o.balconyViews, 'Aravalli'].sort() : o.balconyViews);
// The saved row -> the form. A value that is not in its list any more is left empty (Forms), only the configuration is kept.
function start(d, o) {
  const one = (v, options) => (options.includes(text(v)) ? text(v) : '');
  const f = {
    unit_no: text(d.unit_no), tower_no: text(d.tower_no), floor: one(d.floor, FLOORS), area_sqft: text(d.area_sqft), configuration: text(d.configuration), demand_price: text(d.demand_price || ''),
    extra_area: asList(d.extra_area).filter((x) => o.extraAreas.includes(x)), bathrooms: one(d.bathrooms, range(1, 10)), balconies: one(d.balconies, range(1, 10)),
    gas_pipeline: one(d.gas_pipeline, o.yesNo), parking: one(d.parking, o.parkingOptions), furnishing: one(d.furnishing, o.furnishingLevels),
    furnishing_details: asList(d.furnishing_details).filter((x) => o.furnishingDetails.includes(x)),
    total_lifts: one(d.total_lifts, range(0, 10)), total_floors_tower: one(d.total_floors_tower, range(1, 50)), total_flats_floor: one(d.total_flats_floor, range(1, 15)),
    exit_facing: one(d.exit_facing, o.directions), exit_compass_image: text(d.exit_compass_image), parking_image: text(d.parking_image), lift_panel_image: text(d.lift_panel_image),
    video_link: text(d.video_link), visit_remarks: text(d.visit_remarks),
  };
  for (const b of asList(d.balcony_details)) {
    Object.assign(f, { [`b${b.index}_attached_to`]: one(b.attached_to, o.balconyAttach), [`b${b.index}_facing`]: one(b.facing, o.directions), [`b${b.index}_compass_image`]: text(b.compass_image),
      [`b${b.index}_view`]: one(b.view, viewsFor(d.uid, o)), [`b${b.index}_view_image`]: text(b.view_image) });
  }
  return f;
}
const balconies = (f) => range(1, Number(f.balconies) || 0);

// What each step must have, in the order it is shown.
function rules(step, f) {
  const need = (...ks) => Object.fromEntries(ks.map(([k, label]) => [k, (f[k] || '').trim() ? '' : `${label} is required`]));
  if (step === 1) return { extra_area: !f.extra_area.length && 'Select at least one Extra Area option', ...need(['bathrooms', 'Total Bathrooms'], ['balconies', 'Total Balconies']) };
  if (step === 2) {
    return { ...need(['parking', 'Parking'], ['furnishing', 'Furnishing']),
      furnishing_details: f.furnishing !== 'Unfurnished' && !f.furnishing_details.length && 'Select at least one Furnishing Detail' };
  }
  if (step === 3) {
    return { ...need(['total_lifts', 'Total No. of Lifts'], ['total_floors_tower', 'Total No. of Floors'], ['total_flats_floor', 'Total Flats per Floor'], ['exit_facing', 'Exit Facing']),
      exit_compass_image: !f.exit_compass_image && 'Upload Compass Photo' };
  }
  return {
    ...Object.assign({}, ...balconies(f).map((i) => ({
      ...need([`b${i}_attached_to`, `Balcony ${i}: Attached To`], [`b${i}_facing`, `Balcony ${i}: Facing`]),
      [`b${i}_compass_image`]: !f[`b${i}_compass_image`] && `Upload Compass Photo for Balcony ${i}`,
      ...need([`b${i}_view`, `Balcony ${i}: View`]),
      [`b${i}_view_image`]: f[`b${i}_view`] !== 'N/A' && !f[`b${i}_view_image`] && `Upload View Photo for Balcony ${i}`,
    }))),
    parking_image: f.parking !== 'No Parking' && !f.parking_image && 'Upload Parking Photo',
    lift_panel_image: f.total_lifts !== '0' && !f.lift_panel_image && 'Upload Lift Panel Photo',
    video_link: need(['video_link', 'Video Link']).video_link || (!/^https?:\/\/.+/.test(f.video_link) && 'Video link must be a valid URL starting with http'),
  };
}

export default function Visit() {
  const [uid, pick] = useUid('/forms/visit');
  const config = useOptions();
  const [got, setGot] = useState({});     // { uid, d, error }
  useEffect(() => {
    let live = true;
    setGot({});
    if (uid) api.get(`/api/forms/visit/prefill/${encodeURIComponent(uid)}`).then((d) => live && setGot({ uid, d })).catch((e) => live && setGot({ uid, error: e.message }));
    return () => { live = false; };
  }, [uid]);
  const picker = <UidPicker list="/api/forms/visit/uids" uid={uid} onPick={pick} />;
  if (!uid || got.uid !== uid || got.error || !config) return <FormPage page={PAGE} picker={picker} busy={!!uid} error={got.uid === uid ? got.error : ''} />;
  return <Audit key={uid} saved={got.d} config={config} picker={picker} onBack={() => pick('')} />;
}

function Audit({ saved, config: { options: o, cloudinary }, picker, onBack }) {
  const { user } = useAuth();
  const look = !!lookOnly(user, PAGE);     // someone who may only look can't press Next: all steps are open for them
  const [d, setD] = useState(saved);
  const { f, put, errors, check } = useForm(() => start(saved, o));
  const [step, setStep] = useState(0);     // 0 = the summary
  const [cancel, setCancel] = useState(false);
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);
  const top = useRef(null);
  const p = { f, put };
  const dead = !!d.is_dead;
  const go = (n) => { setStep(n); setTimeout(() => top.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50); };
  // Back is free; forward stops at the first step that misses something.
  function goTo(n) {
    for (let i = step; i < n; i++) if (!check(rules(i, f))) { setStep(i); return; }
    go(n);
  }
  function begin() {
    const need = (k, label) => (f[k].trim() ? '' : `Fill required: ${label}`);
    if (check({ unit_no: need('unit_no', 'Unit No'), tower_no: need('tower_no', 'Tower No'), floor: need('floor', 'Floor'), area_sqft: need('area_sqft', 'Area') })) go(1);
  }
  async function submit() {
    if (!check(rules(4, f))) return;
    const body = {
      ...Object.fromEntries(Object.entries(f).filter(([k]) => !/^b\d+_/.test(k))),
      uid: d.uid, source: d.source || '', owner_broker_name: d.owner_broker_name || '', first_name: (d.owner_broker_name || '').split(' ')[0], last_name: (d.owner_broker_name || '').split(' ').slice(1).join(' '),   // Forms sent no last name and so wiped it
      contact_no: d.contact_no || '',
      city: d.uid.slice(2, 4) === 'GH' ? 'Ghaziabad' : d.uid[2] === 'G' ? 'Gurgaon' : 'Noida', society_name: d.society_name || '', locality: d.locality || '',
      extra_area: JSON.stringify(f.extra_area), furnishing_details: JSON.stringify(f.furnishing_details), additional_images: '[]',
      balcony_details: JSON.stringify(balconies(f).map((i) => ({ index: Number(i), attached_to: f[`b${i}_attached_to`], facing: f[`b${i}_facing`], compass_image: f[`b${i}_compass_image`],
        view: f[`b${i}_view`], view_image: f[`b${i}_view_image`] || '' }))),
    };
    setSaving(true);
    try { await api.post('/api/forms/visit/submit', body, { toast: false }); setDone(true); } catch { /* the client showed why; the answers stay */ } finally { setSaving(false); }
  }

  if (done) {
    return (
      <div className="fm-page"><section className="card-block fm-done">
        <h3>Thank you!</h3><p>Your response has been submitted.</p><div className="fm-uid">UID : {d.uid}</div>
        <div className="fm-actions"><button type="button" className="btn-primary" onClick={onBack}>← Back to Form</button></div>
      </section></div>
    );
  }
  const shown = (n) => look || step === n;
  const err = (k) => ({ error: errors[k] });
  return (
    <FormPage page={PAGE} picker={picker} actions={look ? null : step === 0
      ? <button type="button" className="btn-primary" disabled={dead} onClick={begin}>{dead ? 'Cancelled Schedule' : 'Start Audit Form'}</button>
      : (<>
        <button type="button" className="btn-ghost" onClick={() => go(step - 1)}>← Back</button>
        {step < 4 ? <button type="button" className="btn-primary" onClick={() => goTo(step + 1)}>Next →</button>
          : <button type="button" className="btn-primary" disabled={saving} onClick={submit}>{saving ? 'Saving…' : 'Submit Visit'}</button>}
      </>)}>
      {shown(0) && (<>
        <section className="card-block fm-section">
          <div className="fm-summary-head"><h3>Property Summary</h3>
            <button type="button" className="btn-ghost btn-danger" disabled={dead} onClick={() => setCancel(true)}>{dead ? '✕ Cancelled' : '✕ Cancel Schedule'}</button></div>
          <Facts rows={[['UID', d.uid], ['Source', d.source], ['Society', d.society_name], ['Locality', d.locality], ['Owner/Broker', d.owner_broker_name], ['Phone', d.contact_no],
            ['Schedule Date', formatDateShort(d.schedule_date)], ['Schedule Time', time12(d.schedule_time)], ['Assigned By', d.assigned_by], ['Assigned To', d.field_exec]]} />
        </section>
        <Section>
          <Field label="Unit No" req {...err('unit_no')}><Text {...p} k="unit_no" /></Field>
          <Field label="Tower No" req {...err('tower_no')}><Text {...p} k="tower_no" /></Field>
          <Field label="Floor" req {...err('floor')}><Sel {...p} k="floor" options={FLOORS} /></Field>
          <Field label="Area (in sqft)" req {...err('area_sqft')}><Num {...p} k="area_sqft" /></Field>
          <Field label="Configuration"><Sel {...p} k="configuration" options={!f.configuration || o.configurations.includes(f.configuration) ? o.configurations : [...o.configurations, f.configuration]} /></Field>
          <Field label="Ask (In Lakhs)"><Num {...p} k="demand_price" /></Field>
        </Section>
        {!dead && !d.visit_submitted_at && <Move uid={d.uid} people={o.assignedToList} onSaved={(v) => setD((x) => ({ ...x, ...v }))} />}
      </>)}

      {!look && step > 0 && (
        <div ref={top} className="fm-steps">
          {STEPS.map((s, i) => <button key={s} type="button" aria-current={step === i + 1 ? 'step' : undefined} className={step === i + 1 ? 'on' : step > i + 1 ? 'done' : ''} onClick={() => goTo(i + 1)}>{i + 1}. {s}</button>)}
        </div>
      )}

      {shown(1) && (
        <Section title="Rooms & Extra Area">
          <Field label="Extra Area" req wide {...err('extra_area')}><Pills {...p} k="extra_area" options={o.extraAreas} none="No Extra Room" /></Field>
          <Field label="Total Bathrooms" req {...err('bathrooms')}><Sel {...p} k="bathrooms" options={range(1, 10)} /></Field>
          <Field label="Total Balconies" req {...err('balconies')}><Sel {...p} k="balconies" options={range(1, 10)} /></Field>
        </Section>
      )}
      {shown(2) && (
        <Section title="Amenities">
          <Field label="Gas Pipeline"><Radios {...p} k="gas_pipeline" options={o.yesNo} /></Field>
          <Field label="Parking" req {...err('parking')}><Sel {...p} k="parking" options={o.parkingOptions} /></Field>
          <Field label="Furnishing" req {...err('furnishing')}><Sel {...p} k="furnishing" options={o.furnishingLevels} /></Field>
          {f.furnishing !== 'Unfurnished' && <Field label="Furnishing Details" req wide {...err('furnishing_details')}><Pills {...p} k="furnishing_details" options={o.furnishingDetails} /></Field>}
        </Section>
      )}
      {shown(3) && (
        <Section title="Structure & Facing">
          <Field label="Total No. of Lifts" req {...err('total_lifts')}><Sel {...p} k="total_lifts" options={range(0, 10)} /></Field>
          <Field label="Total No. of Floors" req {...err('total_floors_tower')}><Sel {...p} k="total_floors_tower" options={range(1, 50)} /></Field>
          <Field label="Total Flats per Floor" req {...err('total_flats_floor')}><Sel {...p} k="total_flats_floor" options={range(1, 15)} /></Field>
          <Field label="Exit Facing" req {...err('exit_facing')}><Sel {...p} k="exit_facing" options={o.directions} /></Field>
          <Field label="Compass Photo" req {...err('exit_compass_image')}><Photo {...p} k="exit_compass_image" cloudinary={cloudinary} /></Field>
        </Section>
      )}
      {shown(4) && (<>
        {balconies(f).map((i) => (
          <Section key={i} title={`Balcony ${i}`}>
            <Field label="Attached To" req wide {...err(`b${i}_attached_to`)}><Sel {...p} k={`b${i}_attached_to`} options={o.balconyAttach} /></Field>
            <Field label="Facing" req {...err(`b${i}_facing`)}><Sel {...p} k={`b${i}_facing`} options={o.directions} /></Field>
            <Field label="Compass Photo" req {...err(`b${i}_compass_image`)}><Photo {...p} k={`b${i}_compass_image`} cloudinary={cloudinary} /></Field>
            <Field label="View" req {...err(`b${i}_view`)}><Sel {...p} k={`b${i}_view`} options={viewsFor(d.uid, o)} /></Field>
            {f[`b${i}_view`] !== 'N/A' && <Field label="View Photo" req {...err(`b${i}_view_image`)}><Photo {...p} k={`b${i}_view_image`} cloudinary={cloudinary} /></Field>}
          </Section>
        ))}
        <Section title="Photos, video & remarks">
          {f.parking !== 'No Parking' && <Field label="Parking Photo" req {...err('parking_image')}><Photo {...p} k="parking_image" cloudinary={cloudinary} /></Field>}
          {f.total_lifts !== '0' && <Field label="Lift Panel Photo" req {...err('lift_panel_image')}><Photo {...p} k="lift_panel_image" cloudinary={cloudinary} /></Field>}
          <Field label="Video Link" req wide {...err('video_link')}><Text {...p} k="video_link" type="url" /></Field>
          <Field label="Remarks (optional)" wide><Area {...p} k="visit_remarks" placeholder="Any observations, notes..." /></Field>
        </Section>
      </>)}
      {cancel && <Cancel uid={d.uid} onClose={() => setCancel(false)} onDone={() => { setCancel(false); setD((x) => ({ ...x, is_dead: true })); }} />}
    </FormPage>
  );
}

function Cancel({ uid, onClose, onDone }) {
  const { f, put, errors, check } = useForm({ reason: '' });
  const [saving, setSaving] = useState(false);
  async function save() {
    if (!check({ reason: !f.reason.trim() && 'Cancel reason is required' })) return;
    setSaving(true);
    try { await api.post(`/api/forms/visit/dead/${encodeURIComponent(uid)}`, { reason: f.reason.trim() }, { toast: 'Schedule cancelled' }); onDone(); } catch { setSaving(false); /* shown by the client */ }
  }
  return (
    <Popup title={`Cancel schedule for ${uid}?`} sub="This will permanently remove it from all form dropdowns. This cannot be undone." onClose={onClose}
      actions={(close) => (<><button type="button" className="btn-ghost" onClick={close}>← Go Back</button><button type="button" className="btn-ghost btn-danger" disabled={saving} onClick={save}>Cancel Schedule</button></>)}>
      <Field label="Enter the cancel reason" req error={errors.reason}><Area f={f} put={put} k="reason" autoFocus /></Field>
    </Popup>
  );
}

function Move({ uid, people, onSaved }) {
  const { f, put, set } = useForm({});
  const [saving, setSaving] = useState(false);
  async function save() {
    const body = Object.fromEntries(Object.entries(f).filter(([, v]) => v));
    const { field_exec: exec, schedule_date: date, schedule_time: time } = body;
    if (!exec && !date && !time) { toast('Change at least one field'); return; }
    if (date && date < todayISO()) { toast('Cannot schedule in the past', 'error'); return; }
    const parts = [exec && `Re-assign to ${exec}`, (date || time) && `Reschedule to ${date ? formatDateShort(date) : '(same)'} at ${time ? time12(time) : '(same)'}`].filter(Boolean);
    if (!window.confirm(`${uid}:\n${parts.join('\n')}\n\nProceed?`)) return;
    setSaving(true);
    try {
      await api.post(`/api/forms/visit/update/${encodeURIComponent(uid)}`, body, { toast: 'Updated successfully' });
      onSaved(body); set({});
      // A re-assign sends its own WhatsApp message.
      if (!exec) api.post(`/api/forms/visit/notify/${encodeURIComponent(uid)}`, {}, { silent: true }).catch(() => {});
    } catch { /* shown by the client */ } finally { setSaving(false); }
  }
  return (
    <Section title="Re-assign / Reschedule">
      <Field label="Re-assign" wide><Sel f={f} put={put} k="field_exec" options={people} placeholder="Select..." /></Field>
      <Field label="Date"><DateIn f={f} put={put} k="schedule_date" min={todayISO()} /></Field>
      <Field label="Time"><input type="time" value={f.schedule_time || ''} onChange={(e) => put('schedule_time', e.target.value)} /></Field>
      <div className="form-wide"><button type="button" className="btn-ghost" disabled={saving} onClick={save}>Update</button></div>
    </Section>
  );
}
