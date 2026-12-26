import { useState } from 'react';
import { IconClose } from './icons.jsx';
import { useModalExit } from '../utils/useModalExit.js';
import { lowerTrim } from '../utils/societyPaste.js';

const plural = (n) => `${n} societ${n === 1 ? 'y' : 'ies'}`;

/**
 * Shown when a list is pasted into the society picker: what was picked, what was missed, who else
 * holds the picked ones. onApply(mode, takeOver) only fills the form — nothing is written until Save.
 */
export default function SocietyPasteModal({ name, current, picked, missed, clashes, onApply, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [clashMode, setClashMode] = useState(null);   // 'both' | 'take'
  const have = new Set(current.map(lowerTrim));
  const want = new Set(picked.map(lowerTrim));
  const already = picked.filter((s) => have.has(lowerTrim(s))).length;
  const dropped = current.filter((s) => !want.has(lowerTrim(s)));
  const blocked = !picked.length || (clashes.length > 0 && !clashMode);

  function apply(mode) { onApply(mode, clashMode === 'take'); onClose(); }

  return (
    <div className={backdropClass} onClick={onClose}>
      <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row"><h3>Pasted societies</h3><span className="role-chip">{name}</span><button type="button" className="modal-close" aria-label="Close" onClick={onClose}><IconClose /></button></div>

        <label>Picked <span className="muted">{picked.length}{already > 0 && ` (${already} already assigned)`}</span></label>
        <div className="sms-chips sp-list">{picked.length ? picked.map((s) => <span key={s} className="sms-chip sp-chip">{s}</span>) : <span className="muted">None of these names match.</span>}</div>

        {missed.length > 0 && (
          <>
            <label>Missed <span className="muted">{missed.length}, not in the society list</span></label>
            <div className="sms-chips sp-list">{missed.map((s) => <span key={s} className="sms-chip sp-chip sp-missed">{s}</span>)}</div>
          </>
        )}

        {clashes.length > 0 && (
          <>
            <label>Clashes <span className="muted">{clashes.length}, already with another RM</span></label>
            <div className="sp-list sp-clashes">{clashes.map((c) => <div key={c.society}><strong>{c.society}</strong> <span className="muted">{c.rms.join(', ')}</span></div>)}</div>
            <div className="sp-choice">
              <button type="button" aria-pressed={clashMode === 'both'} className={clashMode === 'both' ? 'pill pill-on' : 'pill'} onClick={() => setClashMode('both')}>Assign to both</button>
              <button type="button" aria-pressed={clashMode === 'take'} className={clashMode === 'take' ? 'pill pill-on' : 'pill'} onClick={() => setClashMode('take')}>Replace others'</button>
              <span className="muted">
                {!clashMode && 'Choose one to continue.'}
                {clashMode === 'both' && 'A new lead still goes to one RM: the one added to the portal first.'}
                {clashMode === 'take' && 'Removed from the RMs above when you save.'}
              </span>
            </div>
          </>
        )}

        <div className="modal-actions">
          <span className="muted sp-note">{dropped.length > 0 && `Replace removes ${plural(dropped.length)} ${name} has now.`}</span>
          <span style={{ flex: 1 }} />
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-ghost" onClick={() => apply('replace')} disabled={blocked}>Replace</button>
          <button type="button" className="btn-primary" onClick={() => apply('add')} disabled={blocked}>Add</button>
        </div>
      </div>
    </div>
  );
}
