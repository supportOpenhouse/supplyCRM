/**
 * Unit details — read-only field grid with an inline "Edit" trigger in the
 * card header (admin only). Ported from CP DetailPanel.jsx: the "Unit details"
 * block + the header Edit button + EDITABLE_FIELDS / startEdit / saveEdit
 * (previously split into a separate EditFieldsSection — merged so the button
 * sits next to the title like CP). Editing covers the same cross-section
 * fields CP's editor did (pricing / seller / drive links / comments).
 *
 * Who can edit: admin, manager and RM. The endpoint (PATCH
 * /api/admin/submissions/<id>) is plain @require_staff and holds each role to
 * its own scope, so an RM's edit only lands on listings they can see. Viewers
 * are read-only throughout the UI, so they don't get the button.
 */
import { useState } from 'react';
import { api } from '../../../api';
import { getUser } from '../../../auth';
import { formatBhk, BHK_OPTIONS } from '../../../format';
import { IconEdit, IconCheck } from '../../icons.jsx';

const EDITABLE_FIELDS = [
  { key: 'tower',               label: 'Tower',            type: 'text'   },
  { key: 'unit_no',              label: 'Unit No',          type: 'text'   },
  { key: 'floor',                label: 'Floor',            type: 'text'   },
  { key: 'sqft',                 label: 'Area (sqft)',      type: 'number' },
  { key: 'bhk',                  label: 'BHK',              type: 'bhk'    },
  { key: 'occupancy_status',     label: 'Occupancy',        type: 'text'   },
  { key: 'asking_price',         label: 'Asking price (₹)', type: 'number' },
  { key: 'seller_name',          label: 'Seller name',      type: 'text'   },
  { key: 'seller_phone',         label: 'Seller phone',     type: 'text'   },
  { key: 'drive_links',          label: 'Google Drive URLs (one per line)', type: 'textarea' },
  { key: 'additional_comments',  label: 'Additional comments', type: 'textarea' },
];

// "2.0" / "2 BHK" / 2.5 -> "2" / "2" / "2.5"; blank or non-numeric -> ''.
function bhkValue(v) {
  const n = parseFloat(v);
  return Number.isNaN(n) ? '' : String(n);
}

function Field({ label, value, optional = false }) {
  return (
    <div className="field-row">
      <div className="field-lbl">{label}</div>
      <div className="field-val">
        {value || (optional ? '—' : <span className="muted" style={{ fontStyle: 'italic' }}>Missing</span>)}
      </div>
    </div>
  );
}

export default function UnitDetailsSection({ submission, onChanged }) {
  const [editMode, setEditMode] = useState(false);
  const [editForm, setEditForm] = useState({});
  const [busy, setBusy] = useState(false);

  if (!submission) return null;
  const s = submission;
  // RM added 2026-10-12 (was admin-only). Manager too — they sit above RMs, so
  // an RM holding a power their manager lacks would be backwards.
  const canEdit = ['admin', 'manager', 'rm'].includes(getUser()?.role);

  const startEdit = () => {
    const form = {};
    EDITABLE_FIELDS.forEach(({ key }) => { form[key] = s[key] ?? ''; });
    // Stored bhk is messy ("2.0", "2 BHK", 3) — normalise to the dropdown's
    // value shape so the current config is preselected and an untouched
    // field doesn't register as a change.
    form.bhk = bhkValue(s.bhk);
    setEditForm(form);
    setEditMode(true);
  };

  const cancelEdit = () => {
    setEditMode(false);
    setEditForm({});
  };

  const saveEdit = async () => {
    if (busy) return;
    // Build payload of only changed fields.
    const payload = {};
    EDITABLE_FIELDS.forEach(({ key, type }) => {
      const oldVal = s[key];
      const normalizedOld = key === 'bhk' ? bhkValue(oldVal)
        : oldVal === null || oldVal === undefined ? '' : String(oldVal);
      const newVal = editForm[key];
      const normalizedNew = newVal === null || newVal === undefined ? '' : String(newVal);
      if (normalizedOld !== normalizedNew) {
        if (type === 'number' && newVal !== '') payload[key] = parseInt(newVal, 10);
        else payload[key] = newVal === '' ? null : newVal;
      }
    });

    if (Object.keys(payload).length === 0) { setEditMode(false); return; }

    setBusy(true);
    try {
      await api.adminUpdateSubmission(s.id, payload);
      setEditMode(false);
      const fresh = await api.adminGetSubmission(s.id);
      onChanged?.({ ...fresh.submission, events: fresh.events });
    } catch (err) {
      alert(err.message || 'Failed to save');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card-block">
      <div className="card-head">
        <h3>Unit details</h3>
        {canEdit && (editMode
          // "here" matters: admins CAN change the CP — from the People section.
          ? <small className="muted" style={{ fontWeight: 400 }}>Society &amp; CP aren't edited here</small>
          : <button type="button" className="btn-soft" onClick={startEdit} disabled={busy}><IconEdit size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />Edit</button>
        )}
      </div>

      {editMode ? (
        <>
          <div className="form-grid">
            {EDITABLE_FIELDS.map(({ key, label, type }) => (
              <div key={key} className={type === 'textarea' ? 'form-wide-2' : ''}>
                <label>{label}</label>
                {type === 'textarea' ? (
                  <textarea rows={3} value={editForm[key] ?? ''}
                    onChange={(e) => setEditForm({ ...editForm, [key]: e.target.value })} />
                ) : type === 'bhk' ? (
                  // Dropdown, not a number box: the old number input ran through
                  // parseInt on save, silently turning 2.5 BHK into 2.
                  <select value={editForm[key] ?? ''}
                    onChange={(e) => setEditForm({ ...editForm, [key]: e.target.value })}>
                    <option value="">Select</option>
                    {/* Keep a legacy off-list value (1, 5…) selectable so opening
                        the editor never rewrites it behind the user's back. */}
                    {editForm[key] && !BHK_OPTIONS.includes(editForm[key]) && (
                      <option value={editForm[key]}>{editForm[key]} BHK</option>
                    )}
                    {BHK_OPTIONS.map((b) => <option key={b} value={b}>{b} BHK</option>)}
                  </select>
                ) : (
                  <input type={type} value={editForm[key] ?? ''}
                    onChange={(e) => setEditForm({ ...editForm, [key]: e.target.value })} />
                )}
              </div>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
            <button type="button" className="btn-primary" onClick={saveEdit} disabled={busy}>
              {busy ? 'Saving…' : <><IconCheck size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />Save changes</>}
            </button>
            <button type="button" className="btn-ghost" onClick={cancelEdit} disabled={busy}>Cancel</button>
          </div>
        </>
      ) : (
        <div className="field-grid-2">
          <Field label="Tower" value={s.tower} />
          <Field label="Unit No" value={s.unit_no} />
          <Field label="BHK" value={formatBhk(s.bhk, false)} />
          <Field label="Area" value={s.sqft ? `${s.sqft} sqft` : null} />
          <Field label="Floor" value={s.floor} />
          <Field label="Occupancy" value={s.occupancy_status} />
        </div>
      )}
    </div>
  );
}
