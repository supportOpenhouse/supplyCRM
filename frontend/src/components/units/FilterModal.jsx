import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../../api/client.js';
import SearchableMultiSelect from '../SearchableMultiSelect.jsx';
import { IconClose } from '../icons.jsx';
import { useModalExit } from '../../utils/useModalExit.js';

// Same modal as Direct's FilterPanel, over the merged flats. Lists travel as 'a|b' in the URL.
const LISTS = ['society', 'mm', 'owner', 'source', 'bhk', 'tier'];
const SINGLES = ['oh_price', 'price_min', 'price_max', 'var_min', 'var_max', 'age', 'conflict'];
export const FILTER_KEYS = [...LISTS, ...SINGLES];

const read = (params) => Object.fromEntries([
  ...LISTS.map((k) => [k, (params.get(k) || '').split('|').filter(Boolean)]),
  ...SINGLES.map((k) => [k, params.get(k) || '']),
]);
const EMPTY = read(new URLSearchParams());
const count = (f) => LISTS.filter((k) => f[k].length).length
  + ['oh_price', 'age', 'conflict'].filter((k) => f[k]).length
  + (f.price_min || f.price_max ? 1 : 0) + (f.var_min || f.var_max ? 1 : 0);
export const countFilters = (params) => count(read(params));

const BHK = ['1', '2', '2.5', '3', '3.5', '4', '5'].map((n) => [n, `${n} BHK`]).concat([['other', 'Other']]);
const TIERS = [['1', 'L1'], ['2', 'L2'], ['3', 'L3'], ['none', 'No tier']];
const AGES = [['7', '7+ days'], ['14', '14+ days'], ['30', '30+ days']];

export default function FilterModal({ params, onApply, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [f, setF] = useState(() => read(params));
  const [opts, setOpts] = useState(null);
  useEffect(() => {
    let alive = true;
    api.get('/api/units/options').then((r) => alive && setOpts(r)).catch(() => alive && setOpts({}));
    return () => { alive = false; };
  }, []);

  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
  const toggle = (k, v) => setF((p) => ({ ...p, [k]: p[k].includes(v) ? p[k].filter((x) => x !== v) : [...p[k], v] }));
  const n = count(f);
  const apply = () => onApply(Object.fromEntries(FILTER_KEYS.map((k) => [k, Array.isArray(f[k]) ? f[k].join('|') : f[k]])));

  const pick = (key, label, options, placeholder) => (
    <div className="filter-block">
      <label>{label}</label>
      <SearchableMultiSelect options={options || []} value={f[key]} onChange={(v) => set(key, v)} placeholder={opts ? placeholder : 'Loading…'} />
    </div>
  );
  // Pills: `many` toggles inside a list, otherwise picking again clears it.
  const pills = (key, label, options, many) => (
    <div className="filter-block">
      <label>{label}</label>
      <div className="bhk-pills">
        {options.map(([v, l]) => {
          const on = many ? f[key].includes(v) : f[key] === v;
          return <button key={v} type="button" aria-pressed={on} className={on ? 'pill pill-on' : 'pill'} onClick={() => (many ? toggle(key, v) : set(key, on ? '' : v))}>{l}</button>;
        })}
      </div>
    </div>
  );
  const range = (label, a, b) => (
    <div className="filter-block">
      <label>{label}</label>
      <div className="range-row">
        <input type="number" placeholder="min" aria-label={`${label} minimum`} value={f[a]} onChange={(e) => set(a, e.target.value)} />
        <span className="muted">to</span>
        <input type="number" placeholder="max" aria-label={`${label} maximum`} value={f[b]} onChange={(e) => set(b, e.target.value)} />
      </div>
    </div>
  );

  return createPortal(
    <div className={backdropClass} onClick={onClose}>
      <form className="modal filter-modal" role="dialog" aria-modal="true" aria-label="Filters" onClick={(e) => e.stopPropagation()} onSubmit={(e) => { e.preventDefault(); apply(); }}>
        <div className="modal-head-row">
          <h3>Filters</h3>
          <span className="mhr-spacer" />
          {n > 0 && (
            <>
              <button type="button" className="btn-link" onClick={() => setF(EMPTY)}>Reset</button>
              <span className="role-chip">{n} filter{n === 1 ? '' : 's'}</span>
            </>
          )}
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        <div className="filter-grid">
          {pick('society', 'Society', opts?.societies, 'Pick societies…')}
          {pick('mm', 'Micro market', opts?.micro_markets, 'Pick micro markets…')}
          {pick('owner', 'Owner', opts?.owners, 'Pick owners…')}
          {pills('source', 'Source', (opts?.sources || []).map((s) => [s, s]), true)}
          {pills('bhk', 'BHK', BHK, true)}
          {pills('tier', 'Society tier', TIERS, true)}
          {pills('oh_price', 'OH Price', [['missing', 'No OH price'], ['matched', 'Has OH price']])}
          {pills('age', 'Time in stage', AGES)}
          {range('Asking price (₹)', 'price_min', 'price_max')}
          {range('Ask vs OH price (%)', 'var_min', 'var_max')}
          {pills('conflict', 'Asks', [['1', 'Asks differ between sources']])}
        </div>
        <div className="modal-actions">
          <button type="submit" className="btn-primary">Apply</button>
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </div>, document.body);
}
