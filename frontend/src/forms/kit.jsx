// What every form page is made of. A form keeps one object of values, `f`, keyed by the column names the API takes, and `put(key, value)`:
//   const { f, put, set, errors, check } = useForm(initial);
//   <Field label="Owner name" req error={errors.first_name}><Text f={f} put={put} k="first_name" /></Field>
// Controls speak in strings ('' = empty), lists for Pills. Wrap a page in <FormPage>; its Save bar and controls are locked for someone who
// may only look (ReadOnly).
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/client.js';
import ReadOnly from '../components/ReadOnly.jsx';
import SearchableMultiSelect from '../components/SearchableMultiSelect.jsx';
import PageState from '../components/PageState.jsx';
import TruckLoader from '../components/TruckLoader.jsx';
import { IconClose } from '../components/icons.jsx';
import { toast } from '../utils/toast.js';
import { useModalExit } from '../utils/useModalExit.js';
import './forms.css';

export function useForm(initial = {}) {
  const [f, setF] = useState(initial);
  const [errors, setErrors] = useState({});
  const put = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => (e[k] ? { ...e, [k]: '' } : e)); };
  const set = (v) => { setF(v); setErrors({}); };
  // rules = { column: 'text to show' or '' }: shows them, scrolls to the first, true = nothing wrong
  const check = (rules) => {
    const bad = Object.fromEntries(Object.entries(rules).filter(([, why]) => why));
    setErrors(bad);
    if (!Object.keys(bad).length) return true;
    toast(Object.values(bad)[0], 'error');
    setTimeout(() => document.querySelector('.fm-bad')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50);
    return false;
  };
  return { f, put, set, errors, check };
}

let asked = null;     // one read per tab: { options, cloudinary, open }
export function useOptions() {
  const [o, setO] = useState(null);
  useEffect(() => {
    asked = asked || api.get('/api/forms/config').catch((e) => { asked = null; throw e; });
    asked.then(setO).catch((e) => toast(e.message, 'error'));
  }, []);
  return o;           // null while loading
}

// The flat in the address (/forms/visit/OHND1001). `list` = the form's own /uids; `label(row)` = what the picker shows after the OH ID.
export function useUid(base) {
  const { uid = '' } = useParams();
  const nav = useNavigate();
  return [uid, (v) => nav(v ? `${base}/${encodeURIComponent(v)}` : base)];
}
const flat = (r) => [r.society_name, [r.tower_no, r.unit_no].filter(Boolean).join('-'), r.owner_broker_name].filter(Boolean).join(' · ');
export function UidPicker({ list, uid, onPick, label = flat }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => { setRows(null); setError(''); api.get(list).then(setRows).catch((e) => setError(e.message)); }, [list, uid === '']);
  if (error) return <PageState error={error} />;
  return (
    <div className="card-block fm-pick">
      <Field label="OH ID" req>
        <div className={uid ? 'fm-picked' : ''}>
          <SearchableMultiSelect single options={(rows || []).map((r) => ({ value: r.uid, label: `${r.uid} · ${label(r)}` }))} value={uid} onChange={(v) => onPick(v || '')}
            placeholder={rows ? 'Search by OH ID, society, unit or name…' : 'Loading…'} disabled={!rows} />
        </div>
      </Field>
    </div>
  );
}

// actions = the buttons of the bar that stays at the bottom. busy = the page is still reading.
export function FormPage({ page, children, actions, busy, error, picker }) {
  return (
    <div className="fm-page">
      {picker}
      {error ? <PageState error={error} /> : busy ? <div className="loader-block"><TruckLoader /></div> : children && (
        <ReadOnly page={page}>
          {children}
          {actions && <div className="fm-actions">{actions}</div>}
        </ReadOnly>
      )}
    </div>
  );
}
export const Section = ({ title, hint, children }) => (
  <section className="card-block fm-section">{title && <h3>{title}</h3>}{hint && <p className="muted fm-hint">{hint}</p>}<div className="form-grid">{children}</div></section>
);
export function Field({ label, req, hint, error, wide, children }) {
  return (
    <div className={`fm-field ${wide ? 'form-wide' : ''} ${error ? 'fm-bad' : ''}`} role="group" aria-label={label}>
      <span className="fm-label">{label}{req && <span className="req"> *</span>}</span>
      {children}
      {error ? <span className="fm-error" role="alert">{error}</span> : hint && <span className="muted fm-hint">{hint}</span>}
    </div>
  );
}
// Any other input attribute passes through (type, placeholder, maxLength, disabled…).
export const Text = ({ f, put, k, ...rest }) => <input type="text" value={f[k] ?? ''} onChange={(e) => put(k, e.target.value)} {...rest} />;
export const Area = ({ f, put, k, ...rest }) => <textarea rows={3} value={f[k] ?? ''} onChange={(e) => put(k, e.target.value)} {...rest} />;
// Digits and one dot only: type=number changes its value when the page is scrolled over it.
export const Num = ({ f, put, k, ...rest }) => (
  <input type="text" inputMode="decimal" value={f[k] ?? ''} onChange={(e) => /^\d*\.?\d*$/.test(e.target.value) && put(k, e.target.value)} {...rest} />
);
export const DateIn = ({ f, put, k, ...rest }) => <input type="date" value={(f[k] || '').slice(0, 10)} onChange={(e) => put(k, e.target.value)} {...rest} />;
export const Pick = ({ f, put, k, options, placeholder = 'Select…', disabled }) => (
  <div className={f[k] ? 'fm-picked' : ''}>
    <SearchableMultiSelect single options={options || []} value={f[k] ?? ''} onChange={(v) => put(k, v || '')} placeholder={placeholder} disabled={disabled || !options} />
  </div>
);
export const Radios = ({ f, put, k, options, disabled }) => (
  <div className="fm-pills" role="radiogroup">
    {options.map((o) => <button key={o} type="button" role="radio" aria-checked={f[k] === o} disabled={disabled} className={`pill ${f[k] === o ? 'pill-on' : ''}`} onClick={() => put(k, o)}>{o.trim()}</button>)}
  </div>
);
// Several picks, kept as a list. `none` = the option that clears the others ("No Extra Room").
export const Pills = ({ f, put, k, options, none, disabled }) => {
  const on = f[k] || [];
  const flip = (o) => put(k, on.includes(o) ? on.filter((x) => x !== o) : o === none ? [o] : [...on.filter((x) => x !== none), o]);
  return (
    <div className="fm-pills">
      {options.map((o) => <button key={o} type="button" aria-pressed={on.includes(o)} disabled={disabled} className={`pill ${on.includes(o) ? 'pill-on' : ''}`} onClick={() => flip(o)}>{o.trim()}</button>)}
    </div>
  );
};
export const FLOORS = ['Top', 'Ground', ...Array.from({ length: 50 }, (_, i) => String(i + 1))];
// A column that holds a JSON list as text, or a list already.
export const asList = (v) => { if (Array.isArray(v)) return v; try { const x = JSON.parse(v || '[]'); return Array.isArray(x) ? x : []; } catch { return []; } };

export const time12 = (t) => { if (!t) return ''; const [h, m] = t.split(':'); return `${h % 12 || 12}:${m} ${h >= 12 ? 'PM' : 'AM'}`; };
export function Popup({ title, sub, wide, onClose: rawClose, children, actions }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  return createPortal(
    <div className={backdropClass} onClick={onClose}>
      <div className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row"><h3>{title}</h3><button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button></div>
        {sub && <p className="modal-sub">{sub}</p>}
        {children}
        <div className="modal-actions">{actions(onClose)}</div>
      </div>
    </div>, document.body);
}
// The browser's own list, as Forms had everywhere but on Society: a phone opens no keyboard for it, and at the end of a page it isn't cut off.
export const Sel = ({ f, put, k, options, placeholder = 'Select' }) => (
  <select value={f[k] || ''} disabled={!options} onChange={(e) => put(k, e.target.value)}>
    <option value="">{placeholder}</option>{(options || []).map((o) => <option key={o.value || o} value={o.value || o}>{o.label || o}</option>)}
  </select>
);
export const Facts = ({ rows }) => <div className="fm-facts">{rows.map(([k, v]) => <div key={k}><span>{k}</span>{v || '—'}</div>)}</div>;

const isImage = (url) => /\.(jpe?g|png|webp|gif|heic|heif)(\?|$)/i.test(url || '');
// One file in column `k`. Without `kyc` it goes to Cloudinary (photos, videos). kyc = { path: '/api/forms/token-request/kyc', uid, role }: the private
// store; the column then holds its reference and `shown` its link, which works for some minutes.
export function Upload({ f, put, k, kyc, cloudinary, accept = 'image/*,application/pdf', disabled }) {
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState('');
  const input = useRef(null);
  const url = shown || (/^https?:/.test(f[k] || '') ? f[k] : '');
  async function send(file) {
    if (!file) return;
    if (kyc && file.size > 10 * 1024 * 1024) { toast('File exceeds 10MB', 'error'); return; }
    setBusy(true);
    try {
      if (kyc) {
        const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1]); r.onerror = no; r.readAsDataURL(file); });
        const r = await api.post(kyc.path, { uid: kyc.uid, role: kyc.role, doc_key: k, filename: file.name, content_type: file.type, data }, { silent: true });
        put(k, r.ref); setShown(r.url);
      } else { put(k, await toCloudinary(cloudinary, file)); setShown(''); }
    } catch (e) { toast(e.message || 'Upload failed', 'error'); } finally { setBusy(false); if (input.current) input.current.value = ''; }
  }
  return (
    <div className="fm-upload">
      {f[k] && (url ? <a href={url} target="_blank" rel="noopener noreferrer">{isImage(url) ? <img src={url} alt="" /> : 'Open file'}</a> : <span className="muted">File saved</span>)}
      <label className="btn-ghost">{busy ? 'Uploading…' : f[k] ? 'Replace' : 'Upload'}
        <input ref={input} type="file" accept={accept} hidden disabled={busy || disabled} onChange={(e) => send(e.target.files[0])} /></label>
      {f[k] && !busy && <button type="button" className="btn-link" disabled={disabled} onClick={() => { put(k, ''); setShown(''); }}>Remove</button>}
    </div>
  );
}
export async function toCloudinary(c, file) {
  if (!c?.cloudName) throw new Error('Photo upload is not set up on this server');
  const body = new FormData();
  body.append('file', file); body.append('upload_preset', c.uploadPreset);
  const r = await fetch(`https://api.cloudinary.com/v1_1/${c.cloudName}/auto/upload`, { method: 'POST', body });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error?.message || 'Upload failed');
  return d.secure_url;
}
// Many photos / videos: `value` = the list of links.
export function Photos({ value = [], onChange, cloudinary, accept = 'image/*,video/*', disabled }) {
  const [left, setLeft] = useState(0);
  const now = useRef(value); now.current = value;
  async function send(files) {
    setLeft(files.length);
    for (const file of files) {
      try { onChange(now.current = [...now.current, await toCloudinary(cloudinary, file)]); } catch (e) { toast(`${file.name}: ${e.message}`, 'error'); }
      setLeft((n) => n - 1);
    }
  }
  return (
    <div className="fm-photos">
      {value.map((u) => (
        <div key={u} className="fm-photo">
          <a href={u} target="_blank" rel="noopener noreferrer">{isImage(u) ? <img src={u.replace('/image/upload/', '/image/upload/w_240,h_180,c_fill,q_auto/')} alt="" /> : 'Video'}</a>
          <button type="button" aria-label="Remove" disabled={disabled} onClick={() => onChange(value.filter((x) => x !== u))}>×</button>
        </div>
      ))}
      <label className="btn-ghost">{left ? `Uploading ${left}…` : 'Add photos'}
        <input type="file" multiple accept={accept} hidden disabled={!!left || disabled} onChange={(e) => { send([...e.target.files]); e.target.value = ''; }} /></label>
    </div>
  );
}
