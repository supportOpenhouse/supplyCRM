import { useState } from 'react';
import { api } from '../api/client.js';
import { IconReload } from './icons.jsx';

/**
 * Topbar action shown on the Users page (admin only). Re-runs RM assignment for
 * the leads sitting on the 'Unallocated' placeholder only, moving each to a real
 * RM whose society / micro-market / city scope now covers it. Leads that already
 * have a real RM are never touched; ones still unmatched stay on Unallocated.
 * Backend: POST /api/inventory/assign-missing { mode: 'unallocated' }.
 */
export default function ReassignLeadsButton() {
  const [busy, setBusy] = useState(false);

  async function reassign() {
    if (busy) return;
    const ok = window.confirm(
      'Assign RMs to Unallocated leads?\n\n'
      + 'Only leads currently on Unallocated are checked against every RM\'s '
      + 'society / micro-market / city scope, and moved where one matches. '
      + 'Leads that already have an RM are not touched.',
    );
    if (!ok) return;
    setBusy(true);
    try {
      const r = await api.post('/api/inventory/assign-missing', { mode: 'unallocated' });
      if (r.switched_off) return window.alert('Switched off until swap day: this still runs in Direct Inventory.');
      window.alert(
        `Done — ${r.updated} moved to an RM · ${r.scanned} Unallocated checked · `
        + `${r.remaining} still Unallocated.`,
      );
    } catch (e) {
      window.alert('Reassign failed: ' + (e?.data?.error || e?.message || e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <button className="btn-ghost cp-scan-btn" onClick={reassign} disabled={busy}
      title="Move Unallocated leads to the RM whose society / micro-market / city scope now covers them">
      <span className={`reload-icon ${busy ? 'reload-icon-spinning' : ''}`}><IconReload size={16} /></span>
      {busy ? 'Reassigning…' : 'Reassign Leads'}
    </button>
  );
}
