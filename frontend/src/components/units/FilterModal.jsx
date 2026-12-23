import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../../api/client.js';
import SearchableMultiSelect from '../SearchableMultiSelect.jsx';
import { IconClose } from '../icons.jsx';
import { useModalExit } from '../../utils/useModalExit.js';

/* Direct's Filters modal, driven by a list of fields. State travels in the URL, lists as 'a|b'.
     { type: 'pick',  key, label, options, placeholder, clearLabel? }        multi-select
     { type: 'pills', key, label, options: [[value, label]], many?, fallback? }
     { type: 'range', keys: [a, b], label, input?, when?(form) }
   `options` may name a key of the JSON at optionsUrl (leave it out when no field does), or be a function (json, params) => options. `fallback` is the pill shown on when nothing is picked. */
const keysOf = (f) => f.keys || [f.key];
const isList = (f) => f.type === 'pick' || f.many;
export const filterKeys = (fields) => fields.flatMap(keysOf);
const read = (params, fields) => Object.fromEntries(fields.flatMap((f) => keysOf(f).map((k) => {
  const v = params.get(k) || '';
  return [k, isList(f) ? v.split('|').filter(Boolean) : v];
})));
const count = (form, fields) => fields.filter((f) => !f.when && keysOf(f).some((k) => form[k].length)).length;
export const countFilters = (params, fields) => count(read(params, fields), fields);

export default function FilterModal({ params, fields, optionsUrl, onApply, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [form, setForm] = useState(() => read(params, fields));
  const [opts, setOpts] = useState(null);
  useEffect(() => {
    if (!optionsUrl) return undefined;
    let alive = true;
    api.get(optionsUrl, { silent: true }).then((r) => alive && setOpts(r)).catch(() => alive && setOpts({}));
    return () => { alive = false; };
  }, [optionsUrl]);

  const set = (k, v) => setForm((p) => ({ ...p, [k]: v }));
  const toggle = (k, v) => setForm((p) => ({ ...p, [k]: p[k].includes(v) ? p[k].filter((x) => x !== v) : [...p[k], v] }));
  const options = (f) => (typeof f.options === 'string' ? opts?.[f.options] || [] : typeof f.options === 'function' ? f.options(opts, params) : f.options);
  const n = count(form, fields);
  const apply = () => onApply(Object.fromEntries(fields.flatMap((f) => keysOf(f).map((k) => [k, f.when && !f.when(form) ? '' : [].concat(form[k]).join('|')]))));

  const body = (f) => {
    if (f.type === 'pick') return <SearchableMultiSelect options={options(f)} value={form[f.key]} onChange={(v) => set(f.key, v)} placeholder={opts || !optionsUrl ? f.placeholder : 'Loading…'} clearLabel={f.clearLabel} />;
    if (f.type === 'pills') {
      return (
        <div className="bhk-pills">
          {options(f).map((o) => {
            const [v, l] = Array.isArray(o) ? o : [o, o];
            const on = f.many ? form[f.key].includes(v) : (form[f.key] || f.fallback) === v;
            return <button key={v} type="button" aria-pressed={on} className={on ? 'pill pill-on' : 'pill'} onClick={() => (f.many ? toggle(f.key, v) : set(f.key, on || v === f.fallback ? '' : v))}>{l}</button>;
          })}
        </div>
      );
    }
    const [a, b] = f.keys;
    const type = f.input || 'number';
    return (
      <div className="range-row">
        <input type={type} placeholder="min" aria-label={`${f.label} from`} max={type === 'date' ? form[b] || undefined : undefined} value={form[a]} onChange={(e) => set(a, e.target.value)} />
        <span className="muted">to</span>
        <input type={type} placeholder="max" aria-label={`${f.label} to`} min={type === 'date' ? form[a] || undefined : undefined} value={form[b]} onChange={(e) => set(b, e.target.value)} />
      </div>
    );
  };

  return createPortal(
    <div className={backdropClass} onClick={onClose}>
      <form className="modal filter-modal" role="dialog" aria-modal="true" aria-label="Filters" onClick={(e) => e.stopPropagation()} onSubmit={(e) => { e.preventDefault(); apply(); }}>
        <div className="modal-head-row">
          <h3>Filters</h3>
          <span className="mhr-spacer" />
          {n > 0 && (
            <>
              <button type="button" className="btn-link" onClick={() => setForm(read(new URLSearchParams(), fields))}>Reset</button>
              <span className="role-chip">{n} filter{n === 1 ? '' : 's'}</span>
            </>
          )}
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        <div className="filter-grid">
          {fields.filter((f) => !f.when || f.when(form)).map((f) => <div className="filter-block" key={f.label}><label>{f.label}</label>{body(f)}</div>)}
        </div>
        <div className="modal-actions">
          <button type="submit" className="btn-primary">Apply</button>
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </div>, document.body);
}
