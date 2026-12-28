import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useEscapeLayer } from '../hooks/useModalClose';
import { IconCaretDown, IconClose } from './icons.jsx';

const MENU_MIN_WIDTH = 320;
const LIST_CAP = 200;

/**
 * Type-to-filter multiselect with selected chips, rendered in a portal so it
 * is never clipped. `single` mode commits + closes on pick (used for one-of
 * fields like society on Add Inventory). `chips={false}` drops the chips row
 * and reads the selection out inside the control instead, keeping the field
 * one line tall for inline/table-row forms — deselect from the menu.
 *
 * Ported verbatim from Direct Inventory's `components/SearchableMultiSelect.jsx`
 * (P3.4) — no project-specific imports, so no retokening was needed. Relies
 * on the `.sms-*` classes already present in styles.css.
 */
export default function SearchableMultiSelect({
  options, value, onChange, placeholder = 'Select…', disabled = false, single = false,
  chips = true,
}) {
  // Options may be plain strings or { value, label } objects. Normalize to
  // objects internally; `value`/`onChange` always speak in `value`s (the string
  // itself for string options), so existing string usage is unchanged.
  const opts = useMemo(
    () => (options || []).map((o) => (o && typeof o === 'object'
      ? { value: o.value, label: o.label ?? String(o.value) }
      : { value: o, label: String(o) })),
    [options],
  );
  const labelOf = useMemo(() => {
    const m = new Map(opts.map((o) => [o.value, o.label]));
    return (v) => (m.has(v) ? m.get(v) : v);
  }, [opts]);

  const selected = single ? (value || '') : (Array.isArray(value) ? value : []);
  const isSel = (v) => (single ? selected === v : selected.includes(v));
  const selectedCount = single ? (selected ? 1 : 0) : selected.length;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [pos, setPos] = useState(null);
  const btnRef = useRef(null);
  const menuRef = useRef(null);
  const inputRef = useRef(null);

  const computePos = useCallback(() => {
    const btn = btnRef.current;
    if (!btn) return;
    const r = btn.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const width = Math.min(Math.max(r.width, MENU_MIN_WIDTH), vw - 16);
    let left = r.left;
    if (left + width > vw - 8) left = Math.max(8, vw - 8 - width);
    const top = r.bottom + 4;
    const maxHeight = Math.max(180, vh - top - 12);
    setPos({ left, width, top, maxHeight });
  }, []);

  useLayoutEffect(() => {
    if (!open) return undefined;
    computePos();
    const onMove = () => computePos();
    window.addEventListener('scroll', onMove, true);
    window.addEventListener('resize', onMove);
    return () => { window.removeEventListener('scroll', onMove, true); window.removeEventListener('resize', onMove); };
  }, [open, computePos]);

  useEffect(() => {
    if (!open) return undefined;
    function onDoc(e) {
      if (btnRef.current?.contains(e.target)) return;
      if (menuRef.current?.contains(e.target)) return;
      setOpen(false); setQuery('');
    }
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  // Escape goes through the shared layer stack, not a private listener: this
  // dropdown is often open inside a modal, and two independent listeners would
  // close the dropdown AND the modal behind it on a single press.
  useEscapeLayer(() => { setOpen(false); setQuery(''); }, { enabled: open });

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q ? opts.filter((o) => o.label.toLowerCase().includes(q)) : opts;
    return list.slice(0, LIST_CAP);
  }, [opts, query]);

  function pick(v) {
    if (single) { onChange(v); setOpen(false); setQuery(''); return; }
    if (selected.includes(v)) onChange(selected.filter((x) => x !== v));
    else onChange([...selected, v]);
  }

  // Without a chips row the control is the only place the selection shows, so
  // it names the picks instead of counting them.
  const multiLabel = selectedCount === 0
    ? placeholder
    : (chips ? `${selectedCount} selected` : selected.map(labelOf).join(', '));
  const label = single ? (selected ? labelOf(selected) : placeholder) : multiLabel;

  const menu = open && !disabled && pos
    ? createPortal(
        <div className="cp-scope cp-portal">
        <div ref={menuRef} className="sms-menu" style={{ position: 'fixed', left: pos.left, top: pos.top, width: pos.width, maxHeight: pos.maxHeight }}>
          {selectedCount > 0 && (
            <button type="button" className="sms-clear" onClick={() => { onChange(single ? '' : []); if (single) setOpen(false); }}>
              {single ? 'Clear selection' : `Clear ${selectedCount} selected`}
            </button>
          )}
          <div className="sms-list">
            {filtered.length === 0 && <div className="sms-empty">No matches.</div>}
            {filtered.map((opt) => (single ? (
              <button key={opt.value} type="button" className={`sms-item sms-item-single ${isSel(opt.value) ? 'sms-item-selected' : ''}`} onClick={() => pick(opt.value)}>
                <span>{opt.label}</span>
              </button>
            ) : (
              <label key={opt.value} className="sms-item">
                <input type="checkbox" checked={isSel(opt.value)} onChange={() => pick(opt.value)} />
                <span>{opt.label}</span>
              </label>
            )))}
            {!query && opts.length > filtered.length && (
              <div className="sms-more">Showing first {filtered.length} of {opts.length} — type to search.</div>
            )}
          </div>
        </div>
        </div>,
        document.body,
      )
    : null;

  function toggle() {
    setOpen((s) => {
      const next = !s;
      if (next) { setTimeout(() => inputRef.current?.focus(), 0); } else { setQuery(''); }
      return next;
    });
  }

  return (
    <div className={`sms ${disabled ? 'sms-disabled' : ''} ${chips ? '' : 'sms-compact'}`}>
      <div ref={btnRef} className="sms-control">
        <input
          ref={inputRef}
          type="text"
          className="sms-input"
          disabled={disabled}
          value={query}
          placeholder={label}
          onFocus={() => setOpen(true)}
          onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
        />
        <span className="sms-caret" role="button" tabIndex={-1} onMouseDown={(e) => { e.preventDefault(); if (!disabled) toggle(); }}><IconCaretDown size={12} /></span>
      </div>
      {menu}
      {chips && !single && selectedCount > 0 && (
        <div className="sms-chips">
          {selected.map((vv) => (
            <span key={vv} className="sms-chip">{labelOf(vv)}{!disabled && <button type="button" onClick={() => pick(vv)} aria-label={`Remove ${labelOf(vv)}`}><IconClose size={10} /></button>}</span>
          ))}
        </div>
      )}
    </div>
  );
}
