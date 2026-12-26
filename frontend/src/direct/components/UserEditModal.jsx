import { useState } from 'react';
import { api } from '../api/client.js';
import { foldCities } from '../utils/format.js';
import SearchableMultiSelect from './SearchableMultiSelect.jsx';
import SocietyPasteModal from './SocietyPasteModal.jsx';
import { IconClose } from './icons.jsx';
import { useModalExit } from '../utils/useModalExit.js';
import { findClashes, matchSocieties, mergeSocieties, splitList } from '../utils/societyPaste.js';

const SCOPE_LEVELS = [
  { key: 'city', label: 'City' },
  { key: 'micro_market', label: 'Micro-market' },
  { key: 'society', label: 'Society' },
];

export default function UserEditModal({ user, users, managers, areas, onClose: rawClose, onSaved }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [cities, setCities] = useState(foldCities(user.cities));
  const [microMarkets, setMicroMarkets] = useState(user.micro_market || []);
  const [societies, setSocieties] = useState(user.society || []);
  const [paste, setPaste] = useState(null);        // {picked, missed, clashes} while the paste popup is open
  const [takeOver, setTakeOver] = useState([]);    // clashing societies to remove from the other RMs on Save
  const [managerIds, setManagerIds] = useState(Array.isArray(user.manager_ids) ? user.manager_ids.map(Number) : []);
  const [phone, setPhone] = useState(user.phone || '');
  const [isActive, setIsActive] = useState(!!user.is_active);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const valueFor = { city: cities, micro_market: microMarkets, society: societies };
  const setterFor = { city: setCities, micro_market: setMicroMarkets, society: setSocieties };
  const optionsFor = { city: foldCities(areas.cities), micro_market: areas.micro_markets || [], society: areas.societies || [] };

  const taking = takeOver.filter((s) => societies.includes(s));

  // A pasted list (2+ names) opens the popup; a single name stays a normal search.
  function onPasteText(text) {
    const names = splitList(text);
    if (names.length < 2) return false;
    const { picked, missed } = matchSocieties(names, areas.societies || [], users);
    setPaste({ picked, missed, clashes: findClashes(picked, user, users) });
    return true;
  }
  function applyPaste(mode, take) {
    const next = mode === 'replace' ? paste.picked : mergeSocieties(societies, paste.picked);
    // The server matches names case-insensitively, but `taking` compares with the form's own spelling.
    const clashing = new Set(paste.clashes.map((c) => c.society.trim().toLowerCase()));
    const isClash = (s) => clashing.has(s.trim().toLowerCase());
    setSocieties(next);
    setTakeOver([...takeOver.filter((s) => !isClash(s)), ...(take ? next.filter(isClash) : [])]);
  }

  async function save() {
    setError(null); setSaving(true);
    try {
      const body = { is_active: isActive, manager_ids: managerIds, phone: phone.trim() || null, cities, micro_market: microMarkets, society: societies };
      if (taking.length) body.take_societies = taking;
      onSaved(await api.patch(`/api/users/${user.id}`, body));
    } catch (e) { setError(e.data?.error || e.message); } finally { setSaving(false); }
  }

  return (
    <>
    <div className={backdropClass} onClick={onClose}>
      <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row"><h3>{user.name || user.email}</h3><span className="role-chip">{user.role}</span><span className="muted" style={{ fontSize: 12 }}>{user.email}</span><button className="modal-close" onClick={onClose}><IconClose /></button></div>

        <div className="ue-row3">
          <div>
            <label>Mobile number</label>
            <input type="tel" className="role-select" value={phone} onChange={(e) => setPhone(e.target.value)}
              placeholder="e.g. 98765 43210" inputMode="tel" />
          </div>
          <div>
            <label>Managers</label>
            <SearchableMultiSelect chips={false}
              options={managers.filter((m) => m.id !== user.id).map((m) => ({ value: m.id, label: m.name || m.email }))}
              value={managerIds} onChange={(v) => setManagerIds(v.map(Number))}
              placeholder="Select managers…" />
          </div>
          <div>
            <label>Status</label>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 500, height: 38 }}>
              <input type="checkbox" style={{ width: 'auto' }} checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
              <span>{isActive ? 'Active' : 'Inactive'}</span>
            </label>
          </div>
        </div>

        <div>
          <label>Area scope</label>
          <div className="ue-row3" style={{ marginTop: 6 }}>
            {SCOPE_LEVELS.map((lvl) => (
              <div key={lvl.key}>
                <label>{lvl.label} <span className="muted">{valueFor[lvl.key].length || ''}</span></label>
                <SearchableMultiSelect options={optionsFor[lvl.key]} value={valueFor[lvl.key]} onChange={setterFor[lvl.key]}
                  placeholder={lvl.key === 'society' ? 'Select or paste a list…' : `Select ${lvl.label.toLowerCase()}…`}
                  onPasteText={lvl.key === 'society' ? onPasteText : undefined} />
              </div>
            ))}
          </div>
        </div>

        {taking.length > 0 && <p className="page-hint">Saving also removes {taking.length} clashing societ{taking.length === 1 ? 'y' : 'ies'} from the other RMs.</p>}
        {error && <div className="modal-error">{error}</div>}
        <div className="modal-actions"><span style={{ flex: 1 }} /><button className="btn-ghost" onClick={onClose} disabled={saving}>Cancel</button><button className="btn-primary" onClick={save} disabled={saving}>{saving ? 'Saving…' : 'Save'}</button></div>
      </div>
    </div>
    {paste && <SocietyPasteModal name={user.name || user.email} current={societies} {...paste} onApply={applyPaste} onClose={() => setPaste(null)} />}
    </>
  );
}
