import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../../api/client.js';
import { IconCalendar, IconClose, IconDownload, IconPlus } from '../../components/icons.jsx';
import PageState from '../../components/PageState.jsx';
import ReadOnly from '../../components/ReadOnly.jsx';
import SlideText from '../../components/SlideText.jsx';
import Pager from '../../components/units/Pager.jsx';
import SortHead from '../../components/units/SortHead.jsx';
import Toolbar, { useFilters } from '../../components/units/Toolbar.jsx';
import { canOpen, lookOnly, useAuth } from '../../contexts/AuthContext.jsx';
import { dateOnly, formatDateShort, todayISO } from '../../utils/format.js';
import { toast } from '../../utils/toast.js';
import useGet from '../../utils/useGet.js';
import { useModalExit } from '../../utils/useModalExit.js';
import { Area, asList, DateIn, Field, Num, Pick, Pills, Text, useOptions } from '../kit.jsx';
import { Boxes, paged, Stage, STAGES, stageOf, STEPS, Tier, unitOf, VisitCalendar } from './MyProperties.jsx';
import './Admin.css';

const when = (iso) => (iso ? new Date(iso).toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }) : '');
const BOXES = { ...STAGES, replicated: ['Others', 'Future prospect'] };
// A bank's, a KYC or a loan field is never here (user, Dec 28): backend/forms/admin.py doesn't send one.

// ── The editor: Forms' sections, in its order. [label, column, kind, options]; a column shown in two sections is one value.
// kinds: num, date, area, many, lock = edited; at = a time, file = a link, list / docs = as text, only shown. None = text; options = one of these.
const YES = ['Yes', 'No'];
const SECTIONS = (o) => [
  ['Schedule (Form 1)', [
    ['City', 'city'], ['Society', 'society_name'], ['Locality', 'locality'], ['Owner/Broker', 'owner_broker_name'], ['First Name', 'first_name'], ['Last Name', 'last_name'],
    ['Contact', 'contact_no'], ['Co-owner', 'co_owner'], ['Unit No', 'unit_no'], ['Tower No', 'tower_no'], ['Floor', 'floor'], ['Area (sqft)', 'area_sqft', 'num'],
    ['Configuration', 'configuration', 'one', o.configurations], ['Ask Price (L)', 'demand_price', 'num'], ['Source', 'source', 'one', o.sources],
    ['Assigned By', 'assigned_by', 'one', o.assignedByList], ['Assigned To', 'field_exec', 'one', o.assignedToList], ['Schedule Date', 'schedule_date', 'date'],
    ['Schedule Time', 'schedule_time'], ['Lead ID', 'lead_id'], ['Submitted', 'schedule_submitted_at', 'at']]],
  ['Visit (Form 2)', [
    ['Extra Area', 'extra_area', 'many', o.extraAreas], ['Bathrooms', 'bathrooms', 'num'], ['Balconies', 'balconies', 'num'], ['Gas Pipeline', 'gas_pipeline', 'one', YES],
    ['Parking', 'parking', 'one', o.parkingOptions], ['Furnishing', 'furnishing', 'one', o.furnishingLevels], ['Furnishing Items', 'furnishing_details', 'list'],
    ['Total Lifts', 'total_lifts', 'num'], ['Floors in Tower', 'total_floors_tower', 'num'], ['Flats/Floor', 'total_flats_floor', 'num'], ['Exit Facing', 'exit_facing', 'one', o.directions],
    ['Compass', 'exit_compass_image', 'file'], ['Video Link', 'video_link'], ['Visit Remarks', 'visit_remarks', 'area'], ['Submitted', 'visit_submitted_at', 'at']]],
  ['Token Request (Form 3)', [
    ['Model', 'deal_model', 'one', ['Brokerage', 'Existing']], ['Brokerage %', 'seller_brokerage_pct', 'num'],
    ['Brokerage incl. GST', 'seller_brokerage_gst_inclusive', 'one', [{ value: 'true', label: 'Yes' }, { value: 'false', label: 'No' }]],
    ['Requested By', 'token_requested_by'], ['Token Amount (₹)', 'deal_token_amount', 'num'], ['Registry', 'registry_status', 'one', ['Registered', 'Unregistered', 'Under Process']],
    ['Occupancy', 'occupancy_status', 'one', ['Vacant', 'Tenant', 'Owner Staying']], ['Tentative Key Handover', 'key_handover_date', 'date'], ['GSP (Lakhs)', 'guaranteed_sale_price', 'num'],
    ['Total Deposit (₹)', 'total_deposit', 'num'], ['PG (₹)', 'performance_guarantee', 'num'], ['Refundable Deposit (₹)', 'refundable_deposit', 'num'], ['Initial Period (d)', 'initial_period', 'num'],
    ['Rent (Initial)', 'rent_payable_initial_period'], ['Grace Period (d)', 'grace_period', 'num'], ['Rent (Grace)', 'rent_payable_grace_period'], ['Documents', 'documents_available', 'list'],
    ['Remarks (Printed)', 'token_remarks_printed', 'area'], ['Remarks (Internal)', 'token_remarks', 'area'], ['Submitted', 'token_submitted_at', 'at'], ['Email', 'token_request_email_sent', 'lock']]],
  ['Deal Terms (Form 4)', [
    ['Token Amount (₹)', 'deal_token_amount', 'num'], ['Transfer Date', 'deal_transfer_date', 'date'], ['Owner Email', 'owner_email'], ['Co-owner Email', 'co_owner_email'],
    ['Co-owner Number', 'co_owner_number'], ['3rd Owner Email', 'third_owner_email'], ['Broker Email', 'broker_email'], ['Submitted', 'token_deal_submitted_at', 'at'], ['Email', 'token_deal_email_sent', 'lock']]],
  ['AMA Details (Form 5)', [
    ['PG Non Forfeitable', 'ama_pg_non_forfeitable', 'one', YES], ['Payment Structure', 'ama_payment_structure', 'one', ['Flexible', 'Non Flexible']], ['Range Min %', 'ama_beta_min_pct', 'num'],
    ['Range Max %', 'ama_beta_max_pct', 'num'], ['Maint Alignment', 'ama_maint_alignment', 'one', ['Seller', 'OH']], ['Elec Alignment', 'ama_elec_alignment', 'one', ['Seller', 'OH']],
    ['Special Terms', 'ama_special_terms', 'area'], ['Docs Verification Mode', 'docs_verification_mode', 'one', ['Physically', 'Video Call']], ['Property Documents', 'ama_prop_docs', 'docs'],
    ['AMA Req (set by the CRM)', 'ama_submitted_at', 'at']]],
  ['AMA Ack & Pending Amount (Form 6)', [
    ['AMA Date', 'ama_date', 'date'], ['Owner Will Vacate?', 'owner_will_vacate', 'one', YES], ['Signed AMA', 'signed_ama_url', 'file'], ['Submitted', 'pending_request_submitted_at', 'at'],
    ['Email', 'pending_request_email_sent', 'lock']]],
  ['Listing (Form 7)', [
    ['Super Area (sqft)', 'super_area', 'num'], ['Carpet Area (sqft)', 'carpet_area', 'num'], ['Seller Residential Status', 'seller_residential_status', 'one', ['RI', 'NRI']],
    ['Sellers on Registry', 'sellers_available_on_registry', 'one', YES], ['Asking Price (L)', 'listing_asking_price', 'num'], ['Society Age (yrs)', 'society_age_years', 'num'],
    ['Total Units', 'total_units', 'num'], ['Maintenance (₹)', 'maintenance_charges', 'num'], ['Move-in (₹)', 'society_move_in_charges', 'num'], ['Electricity (₹)', 'electricity_charges', 'num'],
    ['DG Charges (₹)', 'dg_charges', 'num'], ['Water Supply', 'water_supply'], ['Gas Pipeline', 'gas_pipeline', 'one', YES], ['Club Facility', 'club_facility', 'one', YES],
    ['Alpha/Beta', 'alpha_beta', 'one', ['Alpha', 'Beta']], ['Beta %', 'beta_pct', 'num'], ['Seller Location', 'seller_location'], ['Circle Rate (₹)', 'circle_rate', 'num'],
    ['Parking Number', 'parking_number'], ['Submitted', 'listing_submitted_at', 'at']]],
  ['CP Bill Generation (Form 8)', [
    ['CP Code', 'cp_code'], ['CP Name', 'cp_name'], ['CP Phone', 'cp_phone'], ['CP Firm', 'cp_firm'], ['CP Email', 'cp_email'], ['GST Applicable', 'gst_applicable', 'one', YES],
    ['Deal Type', 'deal_type', 'one', ['Acquisition/Supply']], ['OH Model', 'oh_acquired_model'], ['Agreed Brokerage', 'agreed_brokerage'], ['Deal Value', 'deal_value'],
    ['Total Brokerage', 'total_brokerage_amount'], ['To Release Now', 'to_be_released_now'], ['Incentive Visit', 'incentive_visit'], ['Incentive Meeting', 'incentive_owner_meeting'],
    ['Total CP Amount', 'total_cp_amount'], ['CP Bill Remarks', 'cp_bill_remarks', 'area'], ['CP AMA Signed', 'cp_ama_signed_url', 'file'], ['Submitted', 'cp_bill_submitted_at', 'at'],
    ['Email', 'cp_bill_email_sent', 'lock']]],
  ['Key Handover (Form 9)', [
    ['Remaining (₹)', 'remaining_amount', 'num'], ['Actual Key Handover Date', 'key_handover_date', 'date'], ['Submitted', 'final_submitted_at', 'at'], ['Email', 'final_email_sent', 'lock']]],
];
const SHOWN = ['at', 'file', 'list', 'docs'];
const FIELDS = SECTIONS({}).flatMap(([, fields]) => fields).filter(([, , kind]) => !SHOWN.includes(kind));
const LABEL = Object.fromEntries(FIELDS.map(([label, k, kind]) => [k, kind === 'lock' ? 'Email Sent Lock' : label]));
const CANCEL = { is_token_refunded: 'Cancelled Post Token', is_dead: 'Cancelled' };
// The row as the controls hold it: text, a list for `many`, true / false for boxes.
const toForm = (p) => Object.fromEntries([...FIELDS.map(([, k, kind]) => [k, kind === 'many' ? asList(p[k]) : kind === 'lock' ? !!p[k] : p[k] == null ? '' : String(p[k])]),
  ...Object.keys(CANCEL).map((k) => [k, !!p[k]])]);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const say = (v) => (v === true ? 'Yes' : v === false ? 'No' : Array.isArray(v) ? v.join(', ') || 'empty' : v || 'empty');
const FileLink = ({ url }) => (/^https?:/.test(url || '') ? <a className="inv-link" href={url} target="_blank" rel="noopener noreferrer">View ↗</a> : <span className="muted">{url ? 'File saved' : 'Not uploaded'}</span>);
const amaSigned = (p) => !!((p.signed_ama_url || '').trim() || p.ama_date || p.pending_request_submitted_at || p.cp_bill_submitted_at || p.listing_submitted_at || p.final_submitted_at);

function Shown({ kind, v }) {
  if (kind === 'file') return <FileLink url={v} />;
  if (kind === 'at') return <span>{when(v) || '—'}</span>;
  if (kind === 'docs') {
    const docs = Object.entries(v || {}).filter(([, d]) => d?.status || d?.url);
    return docs.length ? docs.map(([k, d]) => <div key={k}>{k}: <b>{d.status || '—'}</b> {d.url && <FileLink url={d.url} />}</div>) : <span>—</span>;
  }
  return <span>{asList(v).filter((x) => x !== 'No Items').map((x) => String(x).trim()).join(', ') || '—'}</span>;
}
function Control({ kind, k, options, f, put }) {
  if (kind === 'num') return <Num f={f} put={put} k={k} />;
  if (kind === 'date') return <DateIn f={f} put={put} k={k} />;
  if (kind === 'area') return <Area f={f} put={put} k={k} rows={2} />;
  if (kind === 'one') return <Pick f={f} put={put} k={k} options={options} placeholder="—" />;
  if (kind === 'many') return <Pills f={f} put={put} k={k} options={[...new Set([...(options || []), ...f[k]])]} />;
  if (kind === 'lock') return <label className="fm-tick"><input type="checkbox" checked={f[k]} onChange={(e) => put(k, e.target.checked)} /> Email Sent Lock</label>;
  return <Text f={f} put={put} k={k} />;
}

function Replicate({ uid, onDone, onCancel }) {
  const [f, setF] = useState({ source: '', lead_id: '' });
  const [busy, setBusy] = useState(false);
  async function go() {
    if (!f.source) { toast('Please choose a source', 'error'); return; }
    setBusy(true);
    try { onDone((await api.post(`/api/forms/admin/property/${encodeURIComponent(uid)}/replicate`, f, { toast: 'Replicated' })).uid); } catch { setBusy(false); }
  }
  return (
    <section className="fm-box">
      <h4 className="edit-sec-h">Replicate Property</h4>
      <p className="muted">A new OH ID with everything up to the visit, live again. {uid} stays as it is, marked as replicated.</p>
      <div className="form-grid">
        <Field label="Choose Source" req><div className="fm-pills">{['CP', 'Direct'].map((s) => <button key={s} type="button" aria-pressed={f.source === s} className={f.source === s ? 'pill pill-on' : 'pill'} onClick={() => setF({ ...f, source: s })}>{s}</button>)}</div></Field>
        <Field label="Lead ID (optional)"><input type="text" value={f.lead_id} placeholder="OH ID of the CP / Direct Inventory lead to connect" onChange={(e) => setF({ ...f, lead_id: e.target.value })} /></Field>
      </div>
      <div className="modal-actions"><button type="button" className="btn-primary" disabled={busy} onClick={go}>Replicate</button><button type="button" className="btn-ghost" onClick={onCancel}>Cancel</button></div>
    </section>
  );
}

// Everything about one saved state of the flat; a save or a reload mounts it anew (key), so `was` is always what the server last said.
function EditorBody({ p, o, onSaved, onClose, onReplicated }) {
  const [was] = useState(() => toForm(p));
  const [f, setF] = useState(was);
  const [reason, setReason] = useState('');
  const [q, setQ] = useState('');
  const [replicating, setReplicating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const { user } = useAuth();
  const put = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const changed = Object.keys(f).filter((k) => !same(f[k], was[k]));
  const ticked = Object.keys(CANCEL).filter((k) => changed.includes(k));
  const ama = amaSigned(p);
  const needle = q.trim().toLowerCase();
  const sections = SECTIONS(o).map(([title, fields]) => [title, title.toLowerCase().includes(needle) ? fields : fields.filter(([label]) => label.toLowerCase().includes(needle))]).filter(([, fields]) => fields.length);

  async function save() {
    if (ticked.length) {
      if (!reason.trim()) { setError('Cancel reason is required'); return; }
      const rest = changed.filter((k) => !ticked.includes(k)).map((k) => `${LABEL[k]}: ${say(was[k])} → ${say(f[k])}`);
      if (!window.confirm(`Mark ${p.uid} as "${ticked.map((k) => CANCEL[k]).join('" and "')}"?\nReason: ${reason.trim()}\n\nThis cannot be undone. Transaction Management cancels the deal for good too.${rest.length ? `\n\nAlso saved:\n${rest.join('\n')}` : ''}`)) return;
    }
    setBusy(true); setError('');
    try {
      const body = Object.fromEntries(changed.map((k) => [k, Array.isArray(f[k]) ? JSON.stringify(f[k]) : f[k]]));
      onSaved((await api.post(`/api/forms/admin/property/${encodeURIComponent(p.uid)}`, { ...body, ...(ticked.length && { cancel_reason: reason.trim() }) })).property);
    } catch (e) { setError(e.message); setBusy(false); }
  }
  return (
    <>
      <ReadOnly page="forms_admin">
        <ol className="un-steps">
          {STEPS.map(([label, col]) => <li key={col} title={when(p[col])} className={p[col] ? 'done' : ''}><strong>{label}</strong>{p[col] && <small>{formatDateShort(p[col])}</small>}</li>)}
        </ol>
        <section className="fm-box">
          <div className="fm-cancel">
            {Object.entries(CANCEL).map(([k, label]) => (
              <label key={k} className="fm-tick" title={p[k] ? 'Cancelled — this cannot be undone. To bring the property back, use Replicate.' : ama ? 'AMA signed — cannot be cancelled here.' : ''}>
                <input type="checkbox" checked={f[k]} disabled={!!p[k] || ama} onChange={(e) => put(k, e.target.checked)} /> {label}
              </label>
            ))}
            <span className="toolbar-spacer" />
            <button type="button" className="btn-ghost" disabled={!!p.replicated || replicating} title={p.replicated ? 'Already replicated' : ''} onClick={() => setReplicating(true)}>{p.replicated ? 'Already replicated' : 'Replicate Property'}</button>
          </div>
          {p.cancel_reason && <p className="un-warn">{p.cancel_reason}</p>}
          {ama && <p className="muted">AMA signed: it can&apos;t be cancelled here. Record a post-AMA cancellation in Transaction Management.</p>}
          {!ama && !p.is_dead && !p.is_token_refunded && <p className="muted">Cancelled before the token was paid? Do it on the deal&apos;s page in Transaction Management.</p>}
          {ticked.length > 0 && <Field label="Cancel reason" req hint="This cannot be undone once saved."><input type="text" autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
        </section>
        {replicating && <Replicate uid={p.uid} onDone={onReplicated} onCancel={() => setReplicating(false)} />}
      </ReadOnly>
      <input type="text" className="fm-find" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a field" placeholder="Find a field: AMA date, CP code, Form 3…" />
      <ReadOnly page="forms_admin">
        {!sections.length && <div className="empty-state">No field by that name. Bank, KYC and loan details are only in Form 3 and Form 5.</div>}
        {sections.map(([title, fields]) => (
          <section key={title}>
            <h4 className="edit-sec-h">{title}</h4>
            <div className="fm-grid">
              {fields.map(([label, k, kind, options]) => (
                <Field key={k} label={label} wide={kind === 'area' || kind === 'docs' || kind === 'many'}>
                  {SHOWN.includes(kind) ? <Shown kind={kind} v={p[k]} /> : <Control kind={kind} k={k} options={options} f={f} put={put} />}
                </Field>
              ))}
            </div>
          </section>
        ))}
      </ReadOnly>
      <div className="us-foot">
        {error && <div className="modal-error" role="alert">{error}</div>}
        <div className="modal-actions">
          <button type="button" className={ticked.length ? 'btn-ghost btn-danger' : 'btn-primary'} disabled={busy || !changed.length || !!lookOnly(user, 'forms_admin')} onClick={save}>
            {ticked.length ? 'Cancel this property' : `Save${changed.length ? ` ${changed.length} change${changed.length === 1 ? '' : 's'}` : ''}`}
          </button>
          <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
        </div>
      </div>
    </>
  );
}

// With a picker's list open, Escape or a press outside closes only the list (as in pages/Users.jsx).
function Modal({ title, className, onClose: rawClose, children }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const box = useRef(null);
  const listOpen = () => document.querySelector('.sms-menu');
  useEffect(() => { box.current.focus({ preventScroll: true }); }, []);
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape' && listOpen()) { e.stopPropagation(); document.dispatchEvent(new MouseEvent('mousedown')); } };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, []);
  return createPortal(
    <div className={backdropClass} onMouseDown={(e) => { if (e.target === e.currentTarget && !listOpen()) onClose(); }}>
      <div ref={box} tabIndex={-1} className={`modal us-modal ${className}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head-row"><div><h3>{title}</h3></div><button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button></div>
        {children(onClose)}
      </div>
    </div>, document.body);
}

function Editor({ uid, onClose, onSaved, onOpen }) {
  const [state, setState] = useState({ n: 0 });       // n: a new form for every answer of the server
  const options = useOptions();
  useEffect(() => {
    let live = true;
    setState((s) => ({ n: s.n + 1 }));
    api.get(`/api/forms/admin/property/${encodeURIComponent(uid)}`, { silent: true }).then((p) => live && setState((s) => ({ n: s.n + 1, p })), (e) => live && setState((s) => ({ n: s.n + 1, error: e.message })));
    return () => { live = false; };
  }, [uid]);
  const { p, n, error } = state;
  return (
    <Modal title={uid} className="fm-editor" onClose={onClose}>
      {(close) => (!p || !options ? <PageState error={error} label="Loading the property" /> : (
        <>
          <div className="fm-editor-flat"><Tier p={p} />{[unitOf(p), p.society_name, p.city].filter(Boolean).join(' · ')} <Stage p={p} /></div>
          <EditorBody key={n} p={p} o={options.options} onClose={close} onSaved={(next) => { setState((s) => ({ n: s.n + 1, p: next })); onSaved(); }} onReplicated={(next) => { onSaved(); onOpen(next); }} />
        </>
      ))}
    </Modal>
  );
}

const NO_SOCIETY = { city: '', locality: '', micro_market: '', society_name: '', possession_year: '', latitude: '', longitude: '' };
function AddSociety({ onClose }) {
  const { data: o } = useGet('/api/forms/admin/society-options', true);
  const [f, setF] = useState(NO_SOCIETY);
  const [same_mm, setSame] = useState(true);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState(null);       // [ok, text]
  const put = (k, v) => setF((x) => ({ ...x, [k]: v }));
  async function save(e) {
    e.preventDefault();
    setBusy(true); setSaid(null);
    try {
      const d = await api.post('/api/forms/admin/society', { ...f, micro_market: same_mm ? f.locality : f.micro_market }, { toast: 'Society added' });
      setSaid([true, `Added "${d.society_name}" — ${d.locality}, ${d.city}`]);
      setF((x) => ({ ...x, society_name: '', possession_year: '', latitude: '', longitude: '' }));
    } catch (err) { setSaid([false, err.message]); }
    setBusy(false);
  }
  const listed = (k, list) => <><input type="text" list={`fm-${k}`} required value={f[k]} placeholder="Select or type new…" onChange={(e) => put(k, e.target.value)} /><datalist id={`fm-${k}`}>{(list || []).map((v) => <option key={v} value={v} />)}</datalist></>;
  const r = o?.rules;
  return (
    <Modal title="Add Society" className="" onClose={onClose}>
      {(close) => (
        <form onSubmit={save} autoComplete="off">
          <div className="form-grid">
            <Field label="City" req>{listed('city', o?.cities)}</Field>
            <Field label="Locality" req>{listed('locality', o?.localities)}</Field>
            <Field label="Micro Market" wide>
              <label className="fm-tick"><input type="checkbox" checked={same_mm} onChange={(e) => setSame(e.target.checked)} /> Micro market to be same as locality</label>
              {!same_mm && listed('micro_market', o?.micro_markets)}
            </Field>
            <Field label="Society Name" req wide><input type="text" required value={f.society_name} placeholder="e.g. Prestige Lakeside" onChange={(e) => put('society_name', e.target.value)} /></Field>
            <Field label="Year of Possession" req hint={r && `${r.minYear} to ${r.maxYear}`}><Num f={f} put={put} k="possession_year" required placeholder="e.g. 2018" /></Field>
            <Field label="Latitude" req hint={r && `${r.latMin} to ${r.latMax}`}><Num f={f} put={put} k="latitude" required placeholder="e.g. 28.4595" /></Field>
            <Field label="Longitude" req hint={r && `${r.lngMin} to ${r.lngMax}`}><Num f={f} put={put} k="longitude" required placeholder="e.g. 77.0266" /></Field>
          </div>
          {said && (said[0] ? <p role="status">{said[1]}</p> : <div className="modal-error" role="alert">{said[1]}</div>)}
          <div className="modal-actions"><button type="submit" className="btn-primary" disabled={busy}>Add Society</button><button type="button" className="btn-ghost" onClick={close}>Close</button></div>
        </form>
      )}
    </Modal>
  );
}

// ── The list ──
const COLS = [['uid', 'UID', 130], [null, 'Stage', 140], [null, 'Actions', 125], ['city', 'City', 90], ['society_name', 'Society', null], [null, 'Unit', 90], [null, 'Owner', 130], [null, 'Phone', 110],
  ['assigned_by', 'Assigned By', 120], ['field_exec', 'Assigned To', 120], ['token_requested_by', 'Token By', 120], ['last', 'Last Activity', 120, false, 'desc']];
const ACTIVITY = ['schedule_submitted_at', 'visit_submitted_at', 'token_submitted_at', 'token_deal_submitted_at', 'ama_submitted_at', 'final_submitted_at', 'cp_bill_submitted_at', 'listing_submitted_at'];
const lastOf = (p) => ACTIVITY.map((k) => p[k]).filter(Boolean).sort().at(-1) || p.created_at || '';
const DAYS = [['today', 'Today'], ['yesterday', 'Yesterday'], ['7', 'Last 7 Days'], ['30', 'Last 30 Days'], ['range', 'Dates']];
const back = (n) => { const d = new Date(`${todayISO()}T12:00`); d.setDate(d.getDate() - n); return dateOnly(d); };
function span(params) {       // [from, to], '' = open
  const day = params.get('day');
  if (day === 'today') return [todayISO(), ''];
  if (day === 'yesterday') return [back(1), back(1)];
  if (day === '7' || day === '30') return [back(Number(day)), ''];
  return day === 'range' ? [params.get('from') || '', params.get('to') || ''] : ['', ''];
}
const openPdf = async (uid) => {
  const w = window.open('', '_blank');
  try { w.location = URL.createObjectURL(await api.download(`/api/forms/final/pdf/${encodeURIComponent(uid)}`)); } catch (e) { w?.close(); toast(e.data?.error || e.message, 'error'); }
};
function Actions({ p }) {
  if (p.is_dead || p.is_token_refunded) return '—';
  const to = (page, label) => <Link className="inv-link" to={`/forms/${page}/${encodeURIComponent(p.uid)}`} onClick={(e) => e.stopPropagation()}>{label}</Link>;
  return (
    <SlideText>
      <span className="fm-acts">
        {!p.visit_submitted_at && to('visit', 'Visit')}
        {p.visit_submitted_at && !p.token_submitted_at && to('token-request', 'Token')}
        {p.token_deal_submitted_at && !p.pending_request_submitted_at && to('co-owner', 'CoOwner/Loan')}
        {p.pending_request_submitted_at && !p.final_submitted_at && to('key-handover', 'KeyHO')}
        {p.final_submitted_at && <button type="button" className="btn-link" onClick={(e) => { e.stopPropagation(); openPdf(p.uid); }}>PDF</button>}
      </span>
    </SlideText>
  );
}
function exportCsv(rows) {
  if (!rows.length) { toast('No data to export', 'error'); return; }
  const day = (v) => (v ? formatDateShort(v) : '');
  const label = (p) => BOXES[stageOf(p)]?.[0] || '';
  const table = [['#', 'UID', 'Lead ID', 'Stage', 'City', 'Society', 'Unit', 'Tower', 'Owner', 'Phone', 'Assigned By', 'Assigned To', 'Token By', 'Schedule Date', 'Last Activity'],
    ...rows.map((p, i) => [i + 1, p.uid, p.lead_id, label(p), p.city, p.society_name, p.unit_no, p.tower_no, p.owner_broker_name, p.contact_no, p.assigned_by, p.field_exec, p.token_requested_by, day(p.schedule_date), day(p.last)])];
  const url = URL.createObjectURL(new Blob([table.map((r) => r.map((v) => `"${String(v ?? '').replace(/"/g, '""')}"`).join(',')).join('\n')], { type: 'text/csv' }));
  const a = document.createElement('a');
  a.href = url; a.download = `openhouse_properties_${todayISO()}.csv`; a.click();
  URL.revokeObjectURL(url);
}

export default function Admin() {
  const { data, error, reload } = useGet('/api/forms/properties');
  const [params, set] = useFilters();
  const { user } = useAuth();
  const { uid: linked } = useParams();          // /forms/admin/OHND1001 opens that property; a row opens it as ?uid=, so the filters stay
  const nav = useNavigate();
  const [adding, setAdding] = useState(false);
  const [calendar, setCalendar] = useState(false);
  useEffect(() => {       // Ctrl / ⌘ K: to the search box, as in Forms
    const onKey = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'k') { e.preventDefault(); document.querySelector('.toolbar .search-form input')?.select(); } };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);
  if (!data) return <PageState error={error} label="Loading properties" />;

  const admin = user.role === 'admin';
  const uid = admin && (linked || params.get('uid'));
  const open = (v) => { if (admin) set({ uid: v, page: params.get('page') }); };
  const close = () => (linked ? nav('/forms/admin') : open(''));

  const list = (k) => (params.get(k) || '').split('|').filter(Boolean);
  const [picked, by, needle, city, [from, to]] = [list('stage'), list('by'), (params.get('q') || '').toLowerCase(), params.get('city'), span(params)];
  const day = (p) => dateOnly(p.last) || '';
  const found = data.map((p) => ({ ...p, last: lastOf(p) })).filter((p) => (!city || p.city === city) && (!by.length || by.includes(p.assigned_by)) && (!params.get('draft') || (p.token_is_draft && !p.is_dead))
    && (!needle || [p.uid, p.lead_id, p.society_name, p.owner_broker_name, p.assigned_by, p.token_requested_by, p.contact_no, p.field_exec].join('\n').toLowerCase().includes(needle))
    && ((!from && !to) || (day(p) && (!from || day(p) >= from) && (!to || day(p) <= to))));
  const rows = found.filter((p) => !picked.length || picked.includes(stageOf(p)));
  const [key, dir] = (params.get('sort') || '').split(':');       // nothing picked: the newest first, as the server sends them
  if (key) { const v = (p) => String(p[key] || '').toLowerCase(); rows.sort((a, b) => (dir === 'desc' ? -1 : 1) * (v(a) < v(b) ? -1 : v(a) > v(b) ? 1 : 0)); }
  const page = paged(rows, params);
  const filters = { fields: [
    { type: 'pick', key: 'by', label: 'Assigned By', options: [...new Set(data.map((p) => p.assigned_by).filter(Boolean))].sort(), placeholder: 'ALL' },
    { type: 'pills', key: 'day', label: 'Last activity', options: DAYS },
    { type: 'range', keys: ['from', 'to'], label: 'From and to', input: 'date', when: (f) => f.day === 'range' },
    { type: 'pills', key: 'draft', label: 'Token request', options: [['1', 'Drafts only']] }] };
  const name = (v, patch) => (v ? <button type="button" className="fm-name" onClick={(e) => { e.stopPropagation(); set(patch); }}><SlideText>{v}</SlideText></button> : '—');
  return (
    <>
      {error && <div className="banner">{error}</div>}
      <div className="fm-tools">
        <span className="muted">{canOpen(user, 'users') && <>Who may use which form is set on the <Link className="inv-link" to="/forms/users">Users page</Link>.</>}</span>
        <button type="button" className="btn-ghost" onClick={() => setCalendar(true)}><IconCalendar size={16} /> Visit Calendar</button>
        <button type="button" className="btn-ghost" onClick={() => exportCsv(rows)}><IconDownload size={16} /> Export CSV</button>
        {admin && <ReadOnly page="forms_admin"><button type="button" className="btn-primary" onClick={() => setAdding(true)}><IconPlus size={16} /> Add Society</button></ReadOnly>}
      </div>
      <Toolbar params={params} set={set} filters={filters} placeholder="Search any lead: OH ID, lead ID, society, name, phone" />
      <Boxes rows={found} stages={BOXES} picked={picked} onPick={(k) => set({ stage: k.join('|') })} />
      <Pager data={page} set={set} />
      {!rows.length ? <div className="card-block"><div className="empty-state">No results</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table un-strict fm-panel">
            <SortHead cols={COLS} sort={params.get('sort')} fallback=":" onSort={(sort) => set({ sort })} />
            <tbody>
              {page.items.map((p) => (
                <tr key={p.uid} className={`inv-row ${p.is_dead || p.is_token_refunded || p.replicated ? 'usr-inactive' : ''}`} tabIndex={admin ? 0 : undefined}
                  onClick={() => open(p.uid)} onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) open(p.uid); }}>
                  <td><SlideText className="inv-td-id">{p.uid}</SlideText>{p.lead_id && <SlideText className="un-sub">{p.lead_id}</SlideText>}</td>
                  <td><Stage p={p} /></td>
                  <td><Actions p={p} /></td>
                  <td><SlideText>{p.city || '—'}</SlideText></td>
                  <td><SlideText className="inv-td-society"><Tier p={p} />{p.society_name || '—'}</SlideText></td>
                  <td><SlideText>{unitOf(p) || '—'}</SlideText></td>
                  <td><SlideText>{p.owner_broker_name || '—'}</SlideText></td>
                  <td><SlideText>{p.contact_no || '—'}</SlideText></td>
                  <td>{name(p.assigned_by, { by: p.assigned_by })}</td>
                  <td><SlideText>{p.field_exec || '—'}</SlideText></td>
                  <td>{name(p.token_requested_by, { q: p.token_requested_by })}</td>
                  <td>{formatDateShort(p.last)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {uid && <Editor uid={uid} onClose={close} onSaved={reload} onOpen={(v) => (linked ? nav(`/forms/admin/${encodeURIComponent(v)}`) : open(v))} />}
      {calendar && <VisitCalendar rows={data} onClose={() => setCalendar(false)} onPick={(v) => (admin ? open(v) : set({ q: v, stage: '' }))} />}
      {adding && <AddSociety onClose={() => setAdding(false)} />}
    </>
  );
}
