import { useState } from 'react';
import { api } from '../api/client.js';
import { useAuth } from '../contexts/AuthContext.jsx';
import ReadOnly from './ReadOnly.jsx';

const ZERO = ['deal_token_amount', 'total_deposit', 'performance_guarantee', 'refundable_deposit'];
const isZero = (t) => ZERO.every((k) => t[k] != null && t[k] !== '' && Number(t[k]) === 0);      // Transaction Management's own test

// Approve a token request or send it back: super admins and Rahool only (`token_approver`, backend/config.py TOKEN_APPROVERS). In the
// request's popup on Approvals and on the flat's Closure tab. `decision` = what is on screen now (null: nobody has decided); give it as
// the key too, so the buttons go away once it changes. `onDone` reads again, also after a refusal: someone else may have decided.
export default function TokenDecision({ uid, decision, terms, onDone }) {
  const { user } = useAuth();
  const [remark, setRemark] = useState('');
  const [need, setNeed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(!decision);
  if (!user.token_approver) return null;
  if (!open) return <button type="button" className="btn-ghost ap-change" onClick={() => setOpen(true)}>Change decision</button>;

  async function send(next) {
    const note = remark.trim();
    if (next === 'not_approved' && !note) { setNeed(true); return; }
    setBusy(true);
    try {
      await api.post(`/api/approvals/${encodeURIComponent(uid)}/decide`, { decision: next, remark: next === 'not_approved' ? note : '', seen: decision || null },
        { toast: next === 'approved' ? 'Token approved' : 'Token sent back' });
    } catch { /* the client has already shown the error */ } finally { setBusy(false); onDone(); }
  }
  return (
    <ReadOnly page="approvals">
      <div className="ap-decide">
        {decision !== 'approved' && isZero(terms) && <p className="un-warn">₹0 token: once approved, Transaction Management mails the seller the Deal Terms by itself.</p>}
        <label htmlFor={`ap-note-${uid}`}>Note</label>
        <textarea id={`ap-note-${uid}`} rows={2} value={remark} aria-invalid={need} className={need ? 'ap-need' : ''} placeholder="Needed when sending back. The POC sees it in the flat's notes." onChange={(e) => { setRemark(e.target.value); setNeed(false); }} />
        <div className="modal-actions">
          {decision !== 'approved' && <button type="button" className="btn-primary" disabled={busy} onClick={() => send('approved')}>Approve token</button>}
          {decision !== 'not_approved' && <button type="button" className="btn-ghost" disabled={busy} onClick={() => send('not_approved')}>Send back</button>}
          {decision && <button type="button" className="btn-link" onClick={() => setOpen(false)}>Cancel</button>}
        </div>
      </div>
    </ReadOnly>
  );
}
