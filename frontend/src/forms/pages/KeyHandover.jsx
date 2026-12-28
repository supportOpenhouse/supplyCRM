// Form 9 (Forms final.html): the actual key handover date, then the mail to the owner after a preview.
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../../api/client.js';
import { IconClose } from '../../components/icons.jsx';
import { toast } from '../../utils/toast.js';
import { formatDateShort } from '../../utils/format.js';
import { useModalExit } from '../../utils/useModalExit.js';
import { DateIn, Field, FormPage, Section, UidPicker, useForm, useUid } from '../kit.jsx';

const BASE = '/api/forms/final';
const label = (r) => `${r.society_name || ''}, ${r.tower_no ? `${r.tower_no}-` : ''}${r.unit_no || ''}`;

const openPdf = async (uid) => {
  const w = window.open('', '_blank');
  try { w.location = URL.createObjectURL(await api.download(`${BASE}/pdf/${encodeURIComponent(uid)}`)); } catch (e) { w?.close(); toast(e.data?.error || e.message, 'error'); }
};

export default function KeyHandover() {
  const [uid, setUid] = useUid('/forms/key-handover');
  const { f, put, set, errors, check } = useForm();
  const [p, setP] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(false);
  const current = useRef(uid);
  current.current = uid;

  const stays = (d) => d.occupancy_status === 'Owner Staying' && d.owner_will_vacate === 'No';      // no keys change hands: the date is the AMA's
  function load() {
    setP(null); setError('');
    if (!uid) return;
    api.get(`${BASE}/prefill/${encodeURIComponent(uid)}`).then((d) => {
      if (current.current !== uid) return;
      set({ key_handover_date: ((stays(d) ? d.ama_date : d.key_handover_date) || '').slice(0, 10) });
      setP(d);
    }).catch((e) => current.current === uid && setError(e.message));
  }
  useEffect(load, [uid]);

  async function submit() {
    if (!check({ key_handover_date: !stays(p) && !f.key_handover_date && 'Missing: Actual Key Handover Date' })) return;
    setBusy(true);
    try { await api.post(`${BASE}/submit`, { uid, key_handover_date: f.key_handover_date }, { toast: 'Submitted!' }); load(); } catch { /* the client showed it */ } finally { setBusy(false); }
  }
  const emails = p ? [[p.owner_broker_name || 'Owner', p.owner_email], [p.co_owner || 'Co-owner', p.co_owner_email], ['3rd Owner', p.third_owner_email], ['Broker', p.broker_email]].filter(([, e]) => e) : [];
  // The mail carries the SAVED date, so a changed one is submitted first.
  const unsaved = p && f.key_handover_date !== ((stays(p) ? p.ama_date : p.key_handover_date) || '').slice(0, 10);

  return (
    <FormPage page="forms_final" error={error} busy={uid && !p} picker={<UidPicker list={`${BASE}/uids`} uid={uid} onPick={setUid} label={label} />}
      actions={p && (
        <>
          {p.final_submitted_at && <button type="button" className="btn-ghost" onClick={() => openPdf(uid)}>PDF</button>}
          <button type="button" className="btn-ghost" disabled={busy || !p.final_submitted_at || unsaved} title={unsaved ? 'Submit the new date first' : undefined}
            onClick={() => (p.owner_email ? setPreview(true) : toast('Owner email not found. Set it in Deal Terms form.', 'error'))}>{p.final_email_sent ? 'Resend Email' : 'Preview Mail'}</button>
          <button type="button" className="btn-primary" disabled={busy} onClick={submit}>Submit</button>
        </>
      )}>
      {p && (
        <>
          <Section title="Key Handover Acknowledgement (For Owner)" hint={p.final_submitted_at && `Submitted ${formatDateShort(p.final_submitted_at)}`}>
            <Field label="Actual Key Handover Date" req={!stays(p)} error={errors.key_handover_date}
              hint={stays(p) && (p.ama_date ? `Owner is staying and will not vacate — set to the Date of AMA (${formatDateShort(p.ama_date)}).` : 'Owner is staying and will not vacate — will be set to the Date of AMA.')}>
              <DateIn f={f} put={put} k="key_handover_date" disabled={stays(p)} />
            </Field>
          </Section>
          {emails.length > 0 && (
            <Section title="Owner Email(s)">{emails.map(([who, email]) => <div key={who + email} className="fm-field form-wide"><strong>{who}:</strong> {email}</div>)}</Section>
          )}
          {preview && <MailPreview p={p} onClose={() => setPreview(false)} onSent={() => { setPreview(false); setP({ ...p, final_email_sent: true }); }} />}
        </>
      )}
    </FormPage>
  );
}

const CITY_CC = [[/gurgaon|gurugram/, 'shashank.kumar@openhouse.in'], [/ghaziabad|gzb/, 'animesh.singh@openhouse.in'], [/noida/, 'abhishek.rathore@openhouse.in']];
function MailPreview({ p, onClose: rawClose, onSent }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [sending, setSending] = useState(false);
  const [again, setAgain] = useState(false);        // "Email has Already been sent": asked before a second mail
  const seller = p.owner_broker_name || 'Owner';
  const addr = [p.tower_no, p.unit_no, p.society_name, p.locality, p.city].filter(Boolean).join(', ');
  const day = formatDateShort(p.key_handover_date);
  const to = [p.owner_email, p.co_owner_email, p.third_owner_email].filter(Boolean).join(', ');
  const cityCc = CITY_CC.find(([re]) => re.test((p.city || '').toLowerCase()))?.[1];
  const cc = ['supply@openhouse.in', 'bookings@openhouse.in', 'accounts@openhouse.in', p.broker_email, cityCc].filter(Boolean);
  const there = [...to.split(','), ...cc].map((x) => x.trim().toLowerCase());
  const staff = [p.assigned_by_email, p.token_requested_by_email].filter((e, i, all) => e && !there.includes(e.toLowerCase()) && all.indexOf(e) === i);

  async function send() {
    if (p.final_email_sent && !again) { setAgain(true); return; }
    setSending(true);
    try { await api.post(`${BASE}/send-email/${encodeURIComponent(p.uid)}`, { force: again }, { toast: 'Email sent to owner!' }); onSent(); }
    catch (e) { setSending(false); if (e.data?.alreadySent) setAgain(true); }
  }
  return createPortal(
    <div className={backdropClass} onClick={sending ? undefined : onClose}>
      <div className="modal modal-wide" role="dialog" aria-modal="true" aria-label="Email Preview" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row"><h3>Email Preview</h3><button type="button" className="modal-close" onClick={onClose} disabled={sending} aria-label="Close"><IconClose /></button></div>
        <div style={{ overflowWrap: 'anywhere', lineHeight: 1.7 }}>
          <p><strong>To:</strong> {to}</p>
          <p><strong>CC:</strong> {[...cc, ...staff].join(', ')}</p>
          <p><strong>Subject:</strong> {`${p.uid} - Openhouse Offer | ${p.tower_no || ''} ${p.unit_no || ''} - ${p.society_name || 'Property'} | ${seller}`}</p>
          <hr />
          <p>Dear <strong>{seller}</strong>,</p>
          <p>This email serves as official confirmation that we collected the keys to your property <strong>{addr}</strong> on <strong>{day}</strong>. Consequently, the timeline of the agreement will commence from <strong>{day}</strong>. Please consider this message as formal notification regarding the start of our timeline.</p>
        </div>
        {again && <div className="modal-error" role="alert"><strong>Email has Already been sent.</strong> Do you want to send it again?</div>}
        <div className="modal-actions">
          <button type="button" className="btn-primary" disabled={sending} onClick={send}>{sending ? 'Sending...' : again ? 'Continue Anyway' : 'Confirm & Send'}</button>
          <button type="button" className="btn-ghost" disabled={sending} onClick={onClose}>Cancel</button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
