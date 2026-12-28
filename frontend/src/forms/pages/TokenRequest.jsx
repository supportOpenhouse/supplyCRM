// Form 3, Token Request: the deal's terms, submitted once, then "Send for approval" mails them to Accounts and Rahool (it saves later changes first).
// The rules (required, computed amounts, the body) are in tokenRules.js.
import { useEffect, useState } from 'react';
import { api } from '../../api/client.js';
import { IconClose } from '../../components/icons.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { toast } from '../../utils/toast.js';
import { Area, asList, DateIn, Field, FormPage, Num, Pick, Pills, Radios, Section, Text, UidPicker, Upload, useOptions, useUid } from '../kit.jsx';
import * as R from './tokenRules.js';
import './TokenRequest.css';

const API = '/api/forms/token-request';
const KYC = `${API}/kyc`;
const inr = (n) => Number(n).toLocaleString('en-IN');
const isLink = (url) => /^https?:/.test(url || '');

export default function TokenRequest() {
  const [uid, setUid] = useUid('/forms/token-request');
  const options = useOptions();
  const [row, setRow] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let on = true;
    setRow(null); setError('');
    if (uid) api.get(`${API}/prefill/${encodeURIComponent(uid)}`).then((r) => on && setRow(r)).catch((e) => on && setError(e.message));
    return () => { on = false; };
  }, [uid]);
  const picker = <UidPicker list={`${API}/uids`} uid={uid} onPick={setUid} />;
  if (!row || !options || row.uid !== uid) return <FormPage page="forms_token_request" picker={picker} busy={!!uid} error={error} />;
  return <TokenForm key={uid} uid={uid} first={row} options={options.options} picker={picker} />;
}

const Shown = ({ label, value, hint }) => <Field label={label} hint={hint}><input type="text" readOnly value={value ?? ''} /></Field>;
const Digits = ({ f, put, k, max, ...rest }) => (
  <input type="text" inputMode="numeric" value={f[k]} onChange={(e) => { const v = e.target.value.replace(/\D/g, ''); put(k, max && Number(v) > max ? String(max) : v); }} {...rest} />
);
const Check = ({ f, put, k, children }) => <label className="fm-check"><input type="checkbox" checked={f[k]} onChange={(e) => put(k, e.target.checked)} /><span>{children}</span></label>;

function TokenForm({ uid, first, options, picker }) {
  const { user } = useAuth();
  const [row, setRow] = useState(first);                                  // the flat as loaded
  const [f, setF] = useState(() => R.load(first, options));
  const [saved, setSaved] = useState(() => JSON.stringify(R.body(f)));     // what's on record: a change is sent with the mail
  const [bad, setBad] = useState([]);
  const [busy, setBusy] = useState('');
  const [reading, setReading] = useState('');
  const [ask, setAsk] = useState('');                                     // the open popup: owner, preview, again
  const put = (k, v) => { setF((x) => R.change(x, k, v, options.banks)); setBad((b) => b.filter((x) => x !== k)); };
  const c = { f, put };
  const err = (k) => (bad.includes(k) ? 'Required' : '');
  const direct = R.isDirect(row.source), brok = R.isBrokerage(f), info = R.dealInfo(f), done = R.submitted(row), admin = user.role === 'admin';
  const by = row.token_approval_by ? ` by ${row.token_approval_by}` : '';
  const approval = row.token_is_draft ? 'Draft' : row.token_approval === 'approved' ? `Token approved${by}`
    : row.token_approval === 'not_approved' ? row.token_not_approved_reason || `Token not approved${by}` : row.token_request_email_sent ? 'Sent for approval, waiting for an answer' : '';
  const sent = row.token_request_email_sent === true, gsp = R.dealValue(f);
  const pg = Number(f.performance_guarantee) || 0, refund = Number(f.refundable_deposit) || 0;
  const kyc = { path: KYC, uid, role: 'owner' };

  function valid() {
    const p = R.problem(f, row);
    setBad(p ? p.bad : []);
    if (!p) return true;
    toast(p.say, 'error');
    setTimeout(() => document.querySelector('.fm-bad')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50);
    return false;
  }
  async function save(forApproval, message) {
    const b = R.body(f);
    await api.post(`${API}/submit`, { ...b, is_draft: false, ...(forApproval && { for_approval: true }) }, { toast: message });
    setSaved(JSON.stringify(b));
    setRow((r) => ({ ...r, token_submitted_at: r.token_submitted_at || new Date().toISOString(), token_is_draft: false }));
  }
  async function submit() {
    if (busy || !valid()) return;
    setBusy('submit');
    try { await save(false, done ? 'Saved. Not sent for approval: use Send for approval to send it.' : 'Submitted. Now Send for approval.'); }
    catch { /* the client has shown why */ } finally { setBusy(''); }
  }
  // Details changed since the submit are saved first and go out with this mail.
  async function startSend() {
    if (busy) return;
    if (JSON.stringify(R.body(f)) !== saved) {
      if (!valid()) return;
      setBusy('changes');
      try { await save(true, 'Changes saved'); } catch { return; } finally { setBusy(''); }
    }
    if (!R.isZeroToken(f) && !f.cheque_image_url.trim()) {       // the mail is what brings the cheque to Accounts
      toast('Upload the cancelled cheque before sending the email', 'error');
      document.getElementById('fm-cheque')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    setAsk('owner');
  }
  async function send(force) {
    if (busy) return;
    setAsk(''); setBusy('send');
    try {
      await api.post(`${API}/send-email/${encodeURIComponent(uid)}`, { force }, { silent: true });
      setRow((r) => ({ ...r, token_request_email_sent: true, token_approval: null }));
      toast('Sent for approval', 'success');
    } catch (e) { if (e.status !== 401) toast(e.message || 'Failed to send email', 'error'); } finally { setBusy(''); }
  }
  async function readCheque() {
    setReading('Extracting…');
    let d = {};
    try { d = await api.post(`${API}/cheque-ocr`, { uid, imageUrl: f.cheque_image_url }, { silent: true }); } catch (e) { toast(`OCR failed: ${e.message}`, 'error'); }
    if (d.extracted) setF((x) => R.chequeRead(x, d, options.banks));
    setReading(d.extracted ? 'Extracted! Verify below.' : 'Could not extract. Enter manually.');
  }

  const actions = (
    <>
      <button type="button" className={done ? 'btn-ghost' : 'btn-primary'} disabled={!!busy || (done && !admin)} onClick={submit}
        title={!done ? '' : admin ? 'Admin: saves the changes without sending for approval' : 'Already submitted. Change details, then Send for approval: it saves them and sends the mail.'}>
        {busy === 'submit' ? 'Saving…' : !done ? 'Submit' : admin ? 'Submit again' : 'Submitted ✓'}
      </button>
      <button type="button" className={done ? 'btn-primary' : 'btn-ghost'} disabled={!!busy || !row.token_submitted_at} onClick={startSend}>
        {busy === 'changes' ? 'Saving changes…' : busy === 'send' ? 'Sending… this can take 30 seconds' : sent ? 'Resend for approval' : 'Send for approval'}
      </button>
    </>
  );
  return (
    <>
      <FormPage page="forms_token_request" picker={picker} actions={actions}>
        <Section title="Property Details" hint={approval}>
          <Shown label="UID" value={row.uid} />
          <Shown label="Source" value={row.source} />
          <Shown label="Society" value={row.society_name} />
          <Shown label="Locality" value={row.locality} />
          <Shown label="Owner/Broker" value={row.owner_broker_name} />
          <Shown label="Phone" value={row.contact_no} />
          <Field label="Co-owner (if any)"><Text {...c} k="co_owner" /></Field>
          <Field label="Co-owner Number"><Digits {...c} k="co_owner_number" maxLength={10} placeholder="Phone number" /></Field>
          <Field label="Unit No" req error={err('unit_no')}><Text {...c} k="unit_no" /></Field>
          <Field label="Tower No" req error={err('tower_no')}><Text {...c} k="tower_no" /></Field>
          <Field label="Floor" req error={err('floor')}><Text {...c} k="floor" /></Field>
          <Field label="Area (in sqft)" req error={err('area_sqft')}><Num {...c} k="area_sqft" /></Field>
          <Shown label="Configuration" value={config(row)} />
          <Field label="Ask (in Lakhs)"><Num {...c} k="demand_price" /></Field>
          <Shown label="Assigned By" value={row.assigned_by} />
        </Section>

        <Section title="Model">
          <Field label="Model" req error={err('deal_model')} wide><Radios {...c} k="deal_model" options={R.MODELS} /></Field>
        </Section>

        <History d={row} />

        <Section title="Token Request">
          <Field label="Requested By" req error={err('token_requested_by')}><Pick {...c} k="token_requested_by" options={options.assignedByList} /></Field>
          {!brok && <Field label="Token Amount (₹)" req error={err('deal_token_amount')}><Digits {...c} k="deal_token_amount" /></Field>}
        </Section>

        {!R.isZeroToken(f) && (
          <Section title="Cheque Details">
            <div id="fm-cheque" className="form-wide">
              <Field label="Cancelled Cheque" hint={reading}>
                <Upload {...c} k="cheque_image_url" kyc={kyc} accept="image/*" />
                {f.cheque_image_url && <button type="button" className="btn-link" disabled={reading === 'Extracting…'} onClick={readCheque}>Extract</button>}
              </Field>
            </div>
            <Field label="Bank A/C No." req error={err('cheque_account_number')}><Text {...c} k="cheque_account_number" autoComplete="off" /></Field>
            <Field label="Bank Name" req error={err('cheque_bank_name')}><Pick {...c} k="cheque_bank_name" options={options.banks} placeholder="Select bank…" /></Field>
            <Field label="IFSC Code" req error={err('cheque_ifsc')}><Text {...c} k="cheque_ifsc" autoComplete="off" /></Field>
          </Section>
        )}

        <Section title="Deal Terms">
          <Field label="Registry Status" req error={err('registry_status')}><Pick {...c} k="registry_status" options={R.REGISTRY} /></Field>
          <Field label="Occupancy" req error={err('occupancy_status')}><Pick {...c} k="occupancy_status" options={R.OCCUPANCY} /></Field>
          {R.askHandover(f) && <Field label="Tentative Key Handover Date" req error={err('key_handover_date')}><DateIn {...c} k="key_handover_date" /></Field>}
          {R.askVacate(f) && <Field label="Will the owner vacate the property?" req error={err('owner_will_vacate')}><Pick {...c} k="owner_will_vacate" options={R.YES_NO} /></Field>}
          <Field label="Guaranteed Sale Price (in Lakhs)" req wide error={err('guaranteed_sale_price')} hint={gsp ? `₹ ${inr(gsp)}` : ''}><Num {...c} k="guaranteed_sale_price" /></Field>
          {brok ? (
            <Field label="Brokerage (%)" req wide error={err('seller_brokerage_pct')}
              hint={f.seller_brokerage_pct && (f.seller_brokerage_gst_inclusive ? `GST is included in ${f.seller_brokerage_pct}%` : `GST will be charged on ${f.seller_brokerage_pct}%`)}>
              <Num {...c} k="seller_brokerage_pct" placeholder="%" />
              <Check {...c} k="seller_brokerage_gst_inclusive">Inclusive of GST</Check>
            </Field>
          ) : (
            <>
              <div className="form-wide fm-three">
                <Field label="Total Deposit (%)" req><Num {...c} k="td_pct" placeholder="%" /></Field>
                <Field label="PG - Forfeitable (%)" req><Num {...c} k="pg_pct" placeholder="%" /></Field>
                <Field label="Refundable Deposit (%)" req><Num {...c} k="rd_pct" placeholder="%" /></Field>
              </div>
              <div className="form-wide fm-three">
                <Field label="Total Deposit (₹)" req error={err('total_deposit')}><Digits {...c} k="total_deposit" /></Field>
                <Field label="PG - Forfeitable (₹)" req error={err('performance_guarantee')}><Digits {...c} k="performance_guarantee" /></Field>
                <Field label="Refundable Deposit (₹)" req error={err('refundable_deposit')}><Digits {...c} k="refundable_deposit" /></Field>
              </div>
              {pg > 0 && refund > 0 && <p className="muted fm-hint form-wide">PG ₹{inr(pg)} + Refundable ₹{inr(refund)} = Total ₹{inr(pg + refund)}</p>}
            </>
          )}
          <Field label="Initial Period (in days)" req error={err('initial_period')} wide={brok}><Num {...c} k="initial_period" /></Field>
          {!brok && (
            <Field label="Rent Payable (in ₹)" req error={err('rent_payable_initial_period')}>
              <Digits {...c} k="rent_payable_initial_period" disabled={f.ip_na} placeholder={f.ip_na ? 'No rent' : '₹'} />
              <Check {...c} k="ip_na">No rent payable during initial period</Check>
            </Field>
          )}
          <Field label="Grace Period (in days)" req={!brok} error={err('grace_period')}><Num {...c} k="grace_period" /></Field>
          <Field label="Rent Payable (in ₹)" req={!brok} error={err('rent_payable_grace_period')}>
            <Digits {...c} k="rent_payable_grace_period" disabled={f.gp_na} placeholder={f.gp_na ? 'No rent' : '₹'} />
            <Check {...c} k="gp_na">No rent payable during grace period</Check>
          </Field>
        </Section>

        <Section title="Loan">
          <Field label="Any Loan?" req wide error={err('has_loan')} hint="Loan details will be collected in Co-owner & Loan Details (Form 5)."><Radios {...c} k="has_loan" options={R.YES_NO} /></Field>
        </Section>

        <Section title="Deal Summary">
          {!brok && <Field label="Performance Guarantee Forfeitable" req><Radios {...c} k="ama_pg_non_forfeitable" options={R.YES_NO} /></Field>}
          <Field label="Payment Structure" req><Radios {...c} k="ama_payment_structure" options={R.PAYMENT} /></Field>
          {f.ama_payment_structure === 'Flexible' && (
            <>
              <Field label="Range Min (%)" req error={err('ama_beta_min_pct')}><Digits {...c} k="ama_beta_min_pct" max={100} maxLength={3} placeholder="%" /></Field>
              <Field label="Range Max (%)" req error={err('ama_beta_max_pct')}><Digits {...c} k="ama_beta_max_pct" max={100} maxLength={3} placeholder="%" /></Field>
            </>
          )}
          <Field label="Maintenance Charges Alignment" req error={err('ama_maint_alignment')}><Pick {...c} k="ama_maint_alignment" options={R.ALIGN} /></Field>
          <Field label="Electricity Charges Alignment" req error={err('ama_elec_alignment')}><Pick {...c} k="ama_elec_alignment" options={R.ALIGN} /></Field>
        </Section>

        {!direct && (
          <Section title="Deal Information">
            <Shown label="Deal Type" value="Acquisition/Supply" />
            <Shown label="Deal Value (₹)" value={info.value} />
            <Shown label="OH Acquired Model" value={info.model} />
            <Shown label="Agreed Brokerage (%)" hint="= AMA + Registry" value={info.agreed_brokerage} />
            <Shown label="Agreed Brokerage (₹)" value={info.total_brokerage_amount} />
            <Field label="Brokerage - AMA signed (%)" req error={err('brokerage_ama_signed')}><Pick {...c} k="brokerage_ama_signed" options={R.BROKERAGE_PCT} /></Field>
            <Shown label="Brokerage - AMA signed (₹)" value={info.brokerage_ama_signed_amount} />
            <Field label="Brokerage - Registry (%)" req error={err('brokerage_registry')}><Pick {...c} k="brokerage_registry" options={R.BROKERAGE_PCT} /></Field>
            <Shown label="Brokerage - Registry (₹)" value={info.brokerage_registry_amount} />
            <Field label="To be Released Now (₹)" req error={err('to_be_released_now')}><Digits {...c} k="to_be_released_now" /></Field>
            <Field label="Additional Brokerage (₹)" req error={err('additional_brokerage')}><Digits {...c} k="additional_brokerage" /></Field>
            <Field label="Incentive for Owner Meeting (₹)" req error={err('incentive_owner_meeting')}><Digits {...c} k="incentive_owner_meeting" /></Field>
            <Field label="Incentive for Visit (₹)" req error={err('incentive_visit')}><Digits {...c} k="incentive_visit" /></Field>
            <Shown label="Total Amount (₹) Payable at AMA" value={info.total_cp_amount} />
            <Shown label="Remaining Brokerage at Registry (₹)" hint="= Agreed − Released Now" value={info.remaining} />
          </Section>
        )}

        <Section title="Documents Available">
          <Field label="Documents Available" req wide error={err('documents_available')}><Pills {...c} k="documents_available" options={options.documentsAvailable.map((o) => o.trim())} /></Field>
          {f.documents_available.some((d) => d.includes('Other')) && <Field label="Specify Other Documents" wide><Text {...c} k="other_documents_text" /></Field>}
          <Field label="Remarks (YE SELLER KO DIKHEGA MAIL BODY MEIN)" wide><Area {...c} k="token_remarks_printed" rows={2} /></Field>
          <Field label="REMARKS FOR INTERNAL TEAM (PRICE INSIGHTS + PROPERTY USP)" wide><Area {...c} k="token_remarks" rows={2} /></Field>
        </Section>

        <Section title="Email Recipients">
          <Field label="Owner Email" req error={err('owner_email')}><Text {...c} k="owner_email" type="email" placeholder="owner@example.com" /></Field>
          <Field label="Co-owner Email"><Text {...c} k="co_owner_email" type="email" placeholder="Optional" /></Field>
          <Field label="3rd Owner Email"><Text {...c} k="third_owner_email" type="email" placeholder="Optional" /></Field>
          <Field label="Broker Email"><Text {...c} k="broker_email" type="email" placeholder="Optional" /></Field>
        </Section>

        <Section title="Owner Documents Upload">
          <Field label="Aadhaar Card Front" req error={err('owner_aadhaar_front_url')}><Upload {...c} k="owner_aadhaar_front_url" kyc={kyc} accept="image/*,.pdf" /></Field>
          <Field label="Aadhaar Card Back" req error={err('owner_aadhaar_back_url')}><Upload {...c} k="owner_aadhaar_back_url" kyc={kyc} accept="image/*,.pdf" /></Field>
          <Field label="PAN Card" req error={err('owner_pan_url')}><Upload {...c} k="owner_pan_url" kyc={kyc} accept="image/*,.pdf" /></Field>
          <Field label="Property Ownership Doc (PDF)" req error={err('owner_property_doc_url')}><Upload {...c} k="owner_property_doc_url" kyc={kyc} accept=".pdf,application/pdf" /></Field>
        </Section>
      </FormPage>

      {ask === 'owner' && <OwnerCheck uid={uid} row={row} f={f} onClose={() => setAsk('')} onPreview={() => setAsk('preview')}
        onCoOwner={(name, phone) => setF((x) => ({ ...x, co_owner: name, co_owner_number: phone }))}
        onOwner={(name, phone) => { setRow((r) => ({ ...r, owner_broker_name: name, contact_no: phone })); setAsk(''); }} />}
      {ask === 'preview' && <Preview uid={uid} row={row} f={f} direct={direct} onClose={() => setAsk('')} onSend={() => (sent ? setAsk('again') : send(false))} />}
      {ask === 'again' && (
        <Popup title="Email has Already been sent" onClose={() => setAsk('')}>
          <p className="modal-sub">Do you want to send it again?</p>
          <div className="modal-actions">
            <button type="button" className="btn-ghost" onClick={() => setAsk('')}>Cancel</button>
            <button type="button" className="btn-primary" onClick={() => send(true)}>Continue Anyway</button>
          </div>
        </Popup>
      )}
    </>
  );
}

function Popup({ title, wide, onClose, children }) {
  return (
    <div className="modal-backdrop" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head-row"><h3>{title}</h3><button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button></div>
        {children}
      </div>
    </div>
  );
}

// Before every mail: is the name on the flat the owner's, or a channel partner's? Then the co-owner.
function OwnerCheck({ uid, row, f, onClose, onPreview, onCoOwner, onOwner }) {
  const [step, setStep] = useState('who');           // who, co (it is the owner), cp (type the owner's details)
  const [v, setV] = useState({ add: !!f.co_owner.trim(), co: f.co_owner.trim(), coPhone: f.co_owner.trim() ? f.co_owner_number.trim() : '', first: '', last: '', phone: '' });
  const [busy, setBusy] = useState(false);
  const put = (k, x) => setV((o) => ({ ...o, [k]: x }));
  const wrongPhone = (p) => p.length !== 10 || p[0] === '0';
  const refuse = (text) => toast(text, 'error');
  async function post(path, data) {
    setBusy(true);
    try { await api.post(`${API}/${path}/${encodeURIComponent(uid)}`, data, { silent: true }); return true; }
    catch (e) { refuse(e.message); return false; } finally { setBusy(false); }
  }
  async function next() {
    if (v.add) {
      const name = v.co.trim();
      if (!name) return refuse('Enter co-owner name');
      if (v.coPhone && wrongPhone(v.coPhone)) return refuse('Enter valid 10-digit phone');
      if (!await post('update-co-owner', { co_owner: name, co_owner_number: v.coPhone || null })) return undefined;     // no mail naming a co-owner that isn't stored
      onCoOwner(name, v.coPhone);
    }
    return onPreview();
  }
  async function saveOwner() {
    const first = v.first.trim(), last = v.last.trim();
    if (!first) return refuse('First name is required');
    if (!last) return refuse('Last name is required');
    if (!v.phone) return refuse('Phone number is required');
    if (wrongPhone(v.phone)) return refuse('Enter valid 10-digit phone number');
    const name = `${first} ${last}`;
    if (!await post('update-owner', { first_name: first, last_name: last, owner_broker_name: name, contact_no: v.phone, cp_name: row.owner_broker_name || null, cp_phone: row.contact_no || null })) return undefined;
    toast('Owner details updated. Verify and click Send for approval again.', 'success');
    return onOwner(name, v.phone);
  }
  return (
    <Popup title="Confirm Owner Name" onClose={onClose}>
      <p className="modal-sub">Is this the property owner or a channel partner (CP)?</p>
      <div className="fm-name">{row.owner_broker_name}</div>
      {step === 'co' && (
        <div className="fm-ask">
          <Check f={v} put={put} k="add">Add Co-owner Information</Check>
          {v.add && <Text f={v} put={put} k="co" placeholder="Co-owner Full Name" aria-label="Co-owner Full Name" />}
          {v.add && <Digits f={v} put={put} k="coPhone" maxLength={10} placeholder="Co-owner Phone (10 digits)" aria-label="Co-owner Phone" />}
        </div>
      )}
      {step === 'cp' && (
        <div className="fm-ask">
          <span className="muted">Enter owner details (all required):</span>
          <Text f={v} put={put} k="first" placeholder="First Name *" aria-label="First Name" autoFocus />
          <Text f={v} put={put} k="last" placeholder="Last Name *" aria-label="Last Name" />
          <Digits f={v} put={put} k="phone" maxLength={10} placeholder="Phone Number (10 digits) *" aria-label="Phone Number" />
        </div>
      )}
      <div className="modal-actions">
        {step === 'who' && <button type="button" className="btn-ghost" onClick={() => setStep('cp')}>This is CP</button>}
        {step === 'who' && <button type="button" className="btn-primary" onClick={() => setStep('co')}>This is Owner ✓</button>}
        {step === 'co' && <button type="button" className="btn-primary" disabled={busy} onClick={next}>Preview Email →</button>}
        {step === 'cp' && <button type="button" className="btn-ghost" disabled={busy} onClick={() => setStep('who')}>← Back</button>}
        {step === 'cp' && <button type="button" className="btn-primary" disabled={busy} onClick={saveOwner}>{busy ? 'Saving…' : 'Save Changes'}</button>}
      </div>
    </Popup>
  );
}

// Forms' own preview, as it is there. It is not the mail itself (token_request.py): that goes to support@ only, and here the remarks, unit and token amount
// are the flat's as loaded, before any edit.
function Preview({ uid, row: saved, f, direct, onClose, onSend }) {
  // What is on the form now, over what was loaded: sending saves the form first. (Forms showed the loaded values, and recipients the mail doesn't have.)
  const row = { ...saved, ...Object.fromEntries(Object.entries(R.body(f)).filter(([, v]) => v != null && v !== '')) };
  const info = R.dealInfo(f), society = row.society_name || 'Property';
  const flat = [[row.tower_no, row.unit_no].filter(Boolean).join(' - '), society].filter(Boolean).join(' ');
  const files = [['Cancelled Cheque', f.cheque_image_url || row.cheque_image_url], ['PAN Card', row.owner_pan_url], ['Aadhaar Front', row.owner_aadhaar_front_url], ['Aadhaar Back', row.owner_aadhaar_back_url],
    ['Property Ownership Doc', row.owner_property_doc_url],
    ...(f.co_owner.trim() ? [['Co Owner Cancelled Cheque', row.co_owner_cheque_url], ['Co Owner PAN Card', row.co_owner_pan_url], ['Co Owner Aadhaar Front', row.co_owner_aadhaar_front_url],
      ['Co Owner Aadhaar Back', row.co_owner_aadhaar_back_url]] : [])].filter(([, url]) => url);
  const fee = (pct, amount) => `${pct !== '' ? `${pct}%` : ''}${Number(amount) > 0 ? ` (₹${inr(amount)})` : ''}` || '—';
  const token = row.deal_token_amount != null && row.deal_token_amount !== '' ? `₹ ${inr(row.deal_token_amount)}` : '';
  return (
    <Popup title="Email Preview" wide onClose={onClose}>
      <div className="fm-mail">
        <p><strong>To:</strong> support@openhouse.in</p>
        <p><strong>Subject:</strong> {uid} - Token Request | {row.tower_no || ''} {row.unit_no || ''} - {society} | {row.owner_broker_name || 'Owner'}</p>
        <hr />
        <p>Greetings of the day!</p>
        <p>Dear Accounts Team,</p>
        {R.isBrokerage(f)
          ? <p>This is a <strong>Brokerage model</strong> deal for <strong>{flat}</strong>: no token is payable. Brokerage: <strong>{f.seller_brokerage_pct.trim() || '—'}%</strong> ({f.seller_brokerage_gst_inclusive ? 'inclusive of GST' : 'plus GST'}). PFA the deal terms.</p>
          : <p>Kindly process the token payment of <strong>{token}</strong> for <strong>{flat}</strong>. PFA the deal terms.</p>}
        {row.token_remarks && <p><strong>Internal Team Remarks:</strong> {row.token_remarks}</p>}
        {!direct && (f.brokerage_ama_signed || f.brokerage_registry) && (
          <>
            <p><strong>Brokerage:</strong></p>
            <dl className="fm-rows">
              <dt>Agreed Brokerage:</dt><dd>{fee(info.agreed_brokerage, info.total_brokerage_amount)}</dd>
              <dt>Brokerage (AMA signed):</dt><dd>{fee(f.brokerage_ama_signed, info.brokerage_ama_signed_amount)}</dd>
              <dt>Brokerage (Registry):</dt><dd>{fee(f.brokerage_registry, info.brokerage_registry_amount)}</dd>
            </dl>
          </>
        )}
        {row.token_remarks_printed?.trim() && <p className="fm-pre"><strong>Remarks:</strong>{'\n'}<em>{row.token_remarks_printed.trim()}</em></p>}
        <p>Rahool Sureka, please approve the same.</p>
        {files.map(([label, url]) => <p key={label}><strong>{label}:</strong> {isLink(url) ? <a href={url} target="_blank" rel="noopener noreferrer">View</a> : 'attached'}</p>)}
        <p className="muted">Token Request PDF will be attached</p>
      </div>
      <div className="modal-actions">
        <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
        <button type="button" className="btn-primary" onClick={onSend}>Confirm & Send</button>
      </div>
    </Popup>
  );
}

const extras = (d) => asList(d.extra_area).filter((x) => x !== 'No Extra Room');
const config = (d) => (d.configuration?.includes('.5') && extras(d).length ? `${d.configuration} (${extras(d).join(', ')})` : d.configuration || '—');
const day = (d) => (d ? new Date(d).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '');
const time = (t) => { if (!t) return ''; const [h, m] = t.split(':'); return `${h % 12 || 12}:${m} ${h >= 12 ? 'PM' : 'AM'}`; };
const link = (url, text = 'View Photo') => (url ? <a href={url} target="_blank" rel="noopener noreferrer">{text}</a> : '');

// Schedule & Visit Details: what Forms 1 and 2 hold, to read only.
function History({ d }) {
  const items = asList(d.furnishing_details).filter((x) => x !== 'No Items');
  const balconies = asList(d.balcony_details);
  const photos = [['Exit Compass', link(d.exit_compass_image)], ['Video Link', link(d.video_link, 'Watch Video')], ['Cancelled Cheque', isLink(d.cheque_image_url) && link(d.cheque_image_url)],
    ...asList(d.additional_images).map((u, i) => [`Additional Photo ${i + 1}`, link(u)])];
  return (
    <details className="card-block fm-section fm-more">
      <summary>Schedule & Visit Details</summary>
      <Rows title="Schedule Details (Form 1)" rows={[['Lead ID', d.lead_id], ['Schedule Date', day(d.schedule_date)], ['Schedule Time', time(d.schedule_time)], ['Source', d.source], ['Owner/Broker', d.owner_broker_name],
        ['Contact', d.contact_no], ['Assigned By', d.assigned_by], ['Assigned To', d.field_exec], ['Scheduled On', day(d.schedule_submitted_at)]]} />
      <Rows title="Rooms & Extra Area" rows={[['Configuration', d.configuration && config(d)], ['Extra Area', extras(d).join(', ') || 'No Extra Room'], ['Bathrooms', d.bathrooms], ['Balconies', d.balconies]]} />
      <Rows title="Amenities & Furnishing" rows={[['Gas Pipeline', d.gas_pipeline], ['Parking', d.parking], ['Furnishing', d.furnishing], ['Furnishing Items', items.join(', ')], ['Visit Submitted', day(d.visit_submitted_at)]]} />
      <Rows title="Structure & Facing" rows={[['Total Lifts', d.total_lifts], ['Total Floors', d.total_floors_tower], ['Flats per Floor', d.total_flats_floor], ['Exit Facing', d.exit_facing]]} />
      <Rows title="Balcony Details" none="No balcony data" rows={balconies.flatMap((b, i) => { const n = `Balcony ${b.index || i + 1}`; return [[`${n}: Attached To`, b.attached_to], [`${n}: Facing`, b.facing], [`${n}: View`, b.view],
        [`${n}: Compass Photo`, link(b.compass_image)], [`${n}: View Photo`, link(b.view_image)]]; })} />
      <Rows title="Photos & Media" none="No photos uploaded" rows={photos} />
    </details>
  );
}
function Rows({ title, rows, none }) {
  const shown = rows.filter(([, v]) => v);
  return (
    <>
      <h4>{title}</h4>
      {shown.length ? <dl className="fm-rows">{shown.flatMap(([k, v]) => [<dt key={k}>{k}</dt>, <dd key={`${k}=`}>{v}</dd>])}</dl> : none && <p className="muted">{none}</p>}
    </>
  );
}
