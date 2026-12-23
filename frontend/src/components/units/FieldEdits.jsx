import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client.js';
import { formatDateShort } from '../../utils/format.js';
import useGet from '../../utils/useGet.js';
import PageState from '../PageState.jsx';

const WAIT = 800;   // the Tracker's debounce
const num = (v) => parseFloat(v);
const multiplier = (a, b) => (Number.isFinite(num(a)) && Number.isFinite(num(b)) ? String(Math.round(num(a) * num(b) * 100) / 100) : '');
const Row = ({ label, children }) => <div className="field-row"><span className="field-lbl">{label}</span><span className="field-val">{children || '—'}</span></div>;

// The Tracker's timeAgo (helpers.js), for when the pricing comments were last changed.
function timeAgo(iso) {
  const secs = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (!Number.isFinite(secs)) return '';
  if (secs < 60) return 'just now';
  const ago = (n, unit) => `${n} ${unit}${n === 1 ? '' : 's'} ago`;
  const mins = Math.floor(secs / 60);
  if (mins < 60) return ago(mins, 'min');
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return ago(hrs, 'hr');
  const days = Math.floor(hrs / 24);
  return days < 7 ? ago(days, 'day') : ago(Math.floor(days / 7), 'week');
}

// One field saved through PUT /api/tracker/<id>/<field>.
function useSave(id, field, onChange) {
  return (value) => api.put(`/api/tracker/${encodeURIComponent(id)}/${field}`, { value }, { toast: 'Saved' }).then(() => { onChange?.(); return true; }).catch(() => false); // the client has already shown the error
}

// Text typed into a box; sent 800 ms after the last key, or when the box goes away.
function Typed({ id, field, value, label, onType, area }) {
  const [text, setText] = useState(value || '');
  const save = useSave(id, field);
  const timer = useRef(null);
  const last = useRef(null);
  const send = (v) => { clearTimeout(timer.current); last.current = null; save(v); };
  useEffect(() => () => { clearTimeout(timer.current); if (last.current !== null) save(last.current); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const type = (v) => { setText(v); onType?.(v); last.current = v; clearTimeout(timer.current); timer.current = setTimeout(() => send(v), WAIT); };
  const Tag = area ? 'textarea' : 'input';
  return <Tag aria-label={label} rows={area ? 3 : undefined} value={text} onChange={(e) => type(e.target.value)} />;
}

function PocPick({ id, value, onChange }) {
  const { data } = useGet('/api/tracker/poc-options', true);
  const save = useSave(id, 'assigned_by', onChange);
  const [now, setNow] = useState(value || '');
  if (!data) return value || '—';
  const options = [...new Set([...(value ? [value] : []), ...data])].sort((a, b) => a.localeCompare(b));
  return (
    <select aria-label="Change POC" value={now} onChange={(e) => { if (e.target.value) { const was = now; setNow(e.target.value); save(e.target.value).then((ok) => { if (!ok) setNow(was); }); } }}>
      {!now && <option value="">— Select —</option>}
      {options.map((n) => <option key={n} value={n}>{n}</option>)}
    </select>
  );
}

// The Tracker's status pick (PUT /api/status/<id>), from the GET /api/tracker/<id> answer `data`. Cancelled Post Token = 🔒, no pick;
// the current status is an extra choice when it isn't manual.
function StatusPick({ id, data, reload, onChange }) {
  const shown = data.status || '—';
  if (shown === 'Cancelled Post Token') return <span title="Stage locked — Cancelled Post Token cannot be changed">🔒 {shown}</span>;
  if (!data.can.status_override) return shown;
  const manual = data.manual_statuses;
  const pick = (value) => {
    if (shown === 'Visit Cancelled' && !window.confirm(`This lead's visit was cancelled${data.cancelled_on ? ` on ${formatDateShort(data.cancelled_on)}` : ''}.\n\nChanging the status to "${value}" moves it out of Visit Cancelled and back into the pipeline.\n\nContinue?`)) return;
    api.put(`/api/status/${encodeURIComponent(id)}`, { value }, { toast: 'Saved' }).then(() => onChange?.()).catch(() => {}).finally(reload); // the client has already shown the error
  };
  return (
    <select aria-label="Status" value={shown} onChange={(e) => pick(e.target.value)}>
      {!manual.includes(shown) && <option value={shown} disabled>{shown}</option>}
      {manual.map((s) => <option key={s} value={s}>{s}</option>)}
    </select>
  );
}

// The dropdown's Status, with its own label; nothing at all without a Forms record.
export function StatusField({ id, onChange }) {
  const { data, reload } = useGet(`/api/tracker/${encodeURIComponent(id)}`, true);
  if (!data || !data.linked) return null;
  return <label className="muted">Status <StatusPick id={id} data={data} reload={reload} onChange={onChange} /></label>;
}

// The Supply Closure Tracker's single-field edits, shown as the Supply Tracker dropdown's Closure edits tab (Status is in the
// dropdown's tool row). A field is an input only where the server says `can`, else plain text. onChange refreshes the list, for POC and ★ only.
export default function FieldEdits({ id, onChange }) {
  const { data, error } = useGet(`/api/tracker/${encodeURIComponent(id)}`, true);
  const [star, setStar] = useState(null);
  const [scores, setScores] = useState({});
  const save = useSave(id, 'is_high_priority', onChange);
  if (!data || error) return <PageState error={error} label="Loading the edits" />;
  if (!data.linked) return null;       // no Forms record: nothing to edit
  const { values: v, can } = data;
  const ago = data.pricing_comments_at ? timeAgo(data.pricing_comments_at) : null;
  const starred = star ?? v.is_high_priority;
  const score = (f) => scores[f] ?? v[f] ?? '';
  const typed = (f, label, area) => (can[f] ? <Typed id={id} field={f} value={v[f]} label={label} area={area} /> : v[f]);
  return (
    <div className="ud-fields ud-edits">
      <Row label="Change POC">{can.assigned_by ? <PocPick id={id} value={v.assigned_by} onChange={onChange} /> : v.assigned_by}</Row>
      <Row label="★ Marked Priority">
        {can.is_high_priority
          ? <button type="button" className="btn-ghost" aria-pressed={starred} onClick={() => { setStar(!starred); save(!starred).then((ok) => { if (!ok) setStar(starred); }); }}>{starred ? '★ Starred' : '☆ Star'}</button>
          : (starred ? '★ Starred' : '')}
      </Row>
      {/* as the Tracker: editors see when the comments last changed, under the box; everyone else the text, or — */}
      <Row label="Pricing Comments">{can.pricing_comments ? <>{typed('pricing_comments', 'Pricing Comments', true)}{ago && <span className="muted">{ago}</span>}</> : v.pricing_comments}</Row>
      <Row label="Offer Price">{typed('offer_price', 'Offer Price')}</Row>
      <Row label="Brokerage">{typed('supply_dash_brokerage', 'Brokerage')}</Row>
      {[['property_score', 'Property Score'], ['price_score', 'Price Score']].map(([f, label]) => (
        <Row key={f} label={label}>
          {can[f] ? <Typed id={id} field={f} value={v[f]} label={label} onType={(t) => setScores((s) => ({ ...s, [f]: t }))} /> : v[f]}
        </Row>
      ))}
      <Row label="Deal Multiplier">{multiplier(score('property_score'), score('price_score'))}</Row>
    </div>
  );
}
