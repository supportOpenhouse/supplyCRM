// Form 5 (Forms ama-details.html). Whichever applies: the cheque of a Brokerage-model deal, the co-owner's papers, the loan details.
import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client.js';
import { toast } from '../../utils/toast.js';
import { Field, FormPage, Num, Pick, Radios, Section, Text, UidPicker, Upload, useForm, useOptions, useUid } from '../kit.jsx';
import { IFSC_BANK, bankNamed } from './tokenRules.js';

const BASE = '/api/forms/ama-details';
const CO_DOCS = [['co_owner_aadhaar_front_url', 'Aadhaar Card Front'], ['co_owner_aadhaar_back_url', 'Aadhaar Card Back'], ['co_owner_pan_url', 'PAN Card'], ['co_owner_cheque_url', 'Cancelled Cheque']];
const OTHER = 'Others';
const joined = (...v) => v.filter(Boolean).join('-');

export default function CoOwner() {
  const [uid, setUid] = useUid('/forms/co-owner');
  const options = useOptions();
  const banks = options?.options.banks;
  const { f, put, set, errors, check } = useForm();
  const [p, setP] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [read, setRead] = useState('');
  const current = useRef(uid);
  current.current = uid;

  function load() {
    setP(null); setError(''); setRead('');
    if (!uid || !banks) return;
    api.get(`${BASE}/prefill/${encodeURIComponent(uid)}`).then((d) => {
      if (current.current !== uid) return;
      const loan = d.has_loan === 'Yes';
      const listed = !d.bank_name_loan || banks.includes(d.bank_name_loan);
      set({
        cheque_image_url: d.cheque_image_url || '', cheque_account_number: d.cheque_account_number || '', cheque_bank_name: d.cheque_bank_name || '', cheque_ifsc: d.cheque_ifsc || '',
        ...Object.fromEntries(CO_DOCS.map(([k]) => [k, d[k] || ''])),
        loan_applicant_name: d.loan_applicant_name || (loan ? d.owner_broker_name || '' : ''), loan_co_applicant_name: d.loan_co_applicant_name || (loan ? d.co_owner || '' : ''),
        bank_name_loan: listed ? d.bank_name_loan || '' : OTHER, bank_other: listed ? '' : d.bank_name_loan,
        loan_account_number: d.loan_account_number || '', outstanding_loan: d.outstanding_loan ?? '', loan_pay_willingness: d.loan_pay_willingness || '',
      });
      setP(d);
    }).catch((e) => current.current === uid && setError(e.message));
  }
  useEffect(load, [uid, !!banks]);

  const loan = p?.has_loan === 'Yes';
  const coOwner = !!(p?.co_owner || '').trim();
  const brokerage = p?.deal_model === 'Brokerage';
  const isCP = /cp|broker|channel/.test((p?.source || '').toLowerCase());
  const fill = { f, put };
  const paper = (doc) => ({ path: `${BASE}/kyc`, uid, role: doc.startsWith('co_owner') ? 'co_owner' : 'owner' });

  function putIfsc(v) { put('cheque_ifsc', v); const bank = bankNamed(IFSC_BANK[v.slice(0, 4).toUpperCase()], banks); if (bank) put('cheque_bank_name', bank); }
  async function extract() {
    setRead('Extracting...');
    try {
      const x = await api.post(`${BASE}/cheque-ocr`, { uid, imageUrl: f.cheque_image_url }, { silent: true });
      if (!x.extracted) { setRead('Could not extract. Enter manually.'); return; }
      if (x.account_number) put('cheque_account_number', x.account_number.replace(/\D/g, ''));
      if (x.ifsc_code) putIfsc(x.ifsc_code);
      else if (x.bank_name) { const bank = bankNamed(x.bank_name, banks); if (bank) put('cheque_bank_name', bank); }
      setRead('Extracted! Verify below.');
    } catch (e) { toast(`OCR failed: ${e.message}`, 'error'); setRead('Could not extract. Enter manually.'); }
  }

  async function save() {
    const t = (k) => String(f[k] ?? '').trim();
    if (!check({
      ...(brokerage && {
        cheque_image_url: !t('cheque_image_url') && 'Upload the cancelled cheque', cheque_account_number: !t('cheque_account_number') && 'Bank A/C No. required',
        cheque_bank_name: !t('cheque_bank_name') && 'Bank Name required', cheque_ifsc: !t('cheque_ifsc') && 'IFSC Code required',
      }),
      ...(loan && {
        loan_applicant_name: !t('loan_applicant_name') && 'Loan Applicant Name required', bank_name_loan: !t('bank_name_loan') && 'Loan Bank Name required',
        bank_other: t('bank_name_loan') === OTHER && !t('bank_other') && 'Specify Loan Bank Name', loan_account_number: !t('loan_account_number') && 'Loan A/C Number required',
        outstanding_loan: !t('outstanding_loan') && 'Outstanding Loan required', loan_pay_willingness: !t('loan_pay_willingness') && 'Select Willing to pay loan',
      }),
    })) return;
    const body = { uid };
    if (brokerage) Object.assign(body, { cheque_image_url: t('cheque_image_url'), cheque_account_number: t('cheque_account_number'), cheque_bank_name: t('cheque_bank_name'), cheque_ifsc: t('cheque_ifsc').toUpperCase() });
    if (coOwner) CO_DOCS.forEach(([k]) => { body[k] = f[k] || null; });
    if (loan) {
      Object.assign(body, {
        loan_applicant_name: t('loan_applicant_name'), loan_co_applicant_name: t('loan_co_applicant_name') || null, bank_name_loan: t('bank_name_loan') === OTHER ? t('bank_other') : t('bank_name_loan'),
        loan_account_number: t('loan_account_number'), outstanding_loan: parseFloat(t('outstanding_loan')), loan_pay_willingness: t('loan_pay_willingness'),
      });
    }
    setBusy(true);
    try { await api.post(`${BASE}/submit`, body, { toast: 'Saved. The details are saved on the property.' }); load(); } catch { /* the client showed it */ } finally { setBusy(false); }
  }

  const something = loan || coOwner || brokerage;
  return (
    <FormPage page="forms_co_owner" error={error} busy={uid && !p}
      picker={<UidPicker list={`${BASE}/uids`} uid={uid} onPick={setUid} label={(r) => `${[joined(r.tower_no, r.unit_no), r.society_name].filter(Boolean).join(' ')}${r.filled ? ' ✓' : ''}`} />}
      actions={something && <button type="button" className="btn-primary" disabled={busy} onClick={save}>Save Details</button>}>
      {p && (
        <>
          <Section title="Property Information" hint={p.core_home_id && `Home #${p.core_home_id}`}>
            <Field label="City"><input value={p.city || ''} disabled /></Field>
            <Field label="Society Name"><input value={p.society_name || ''} disabled /></Field>
            <Field label="Unit No."><input value={joined(p.tower_no, p.unit_no)} disabled /></Field>
            <Field label="BD Manager"><input value={p.assigned_by || ''} disabled /></Field>
            <Field label={isCP ? 'Broker Name' : 'Seller Name'}><input value={(isCP && p.cp_name) || p.owner_broker_name || ''} disabled /></Field>
            <Field label={isCP ? 'Broker Phone' : 'Seller Phone'}><input value={(isCP && p.cp_phone) || p.contact_no || ''} disabled /></Field>
          </Section>
          {brokerage && (
            <Section title="Cheque Details">
              <Field label="Cancelled Cheque" req wide error={errors.cheque_image_url} hint={read}>
                <Upload key={uid} {...fill} k="cheque_image_url" kyc={paper('cheque_image_url')} />
                {f.cheque_image_url && <button type="button" className="btn-ghost" disabled={read === 'Extracting...'} onClick={extract}>Extract</button>}
              </Field>
              <Field label="Bank A/C No." req error={errors.cheque_account_number}><Text {...fill} k="cheque_account_number" /></Field>
              <Field label="Bank Name" req error={errors.cheque_bank_name}><Pick {...fill} k="cheque_bank_name" options={banks} placeholder="Select bank..." /></Field>
              <Field label="IFSC Code" req error={errors.cheque_ifsc}><Text f={f} put={(k, v) => putIfsc(v)} k="cheque_ifsc" /></Field>
            </Section>
          )}
          {coOwner && (
            <Section title="Co-owner Documents Upload" hint={[p.co_owner, p.co_owner_number].filter(Boolean).join(' · ')}>
              {CO_DOCS.map(([k, label]) => <Field key={k} label={label}><Upload key={uid} {...fill} k={k} kyc={paper(k)} /></Field>)}
            </Section>
          )}
          {loan && (
            <Section title="Loan Details">
              <Field label="Applicant Name" req error={errors.loan_applicant_name}><Text {...fill} k="loan_applicant_name" /></Field>
              <Field label="Co-applicant Name"><Text {...fill} k="loan_co_applicant_name" /></Field>
              <Field label="Bank Name" req error={errors.bank_name_loan || errors.bank_other}>
                <Pick {...fill} k="bank_name_loan" options={[...banks, OTHER]} placeholder="Select bank..." />
                {f.bank_name_loan === OTHER && <Text {...fill} k="bank_other" placeholder="Specify bank name" />}
              </Field>
              <Field label="Loan A/C Number" req error={errors.loan_account_number}><Text {...fill} k="loan_account_number" /></Field>
              <Field label="Outstanding Loan (in ₹)" req error={errors.outstanding_loan}><Num {...fill} k="outstanding_loan" /></Field>
              <Field label="Willing to pay loan?" req error={errors.loan_pay_willingness}><Radios {...fill} k="loan_pay_willingness" options={['Yes', 'No']} /></Field>
            </Section>
          )}
          {!something && <Section><p className="muted fm-field form-wide">This property has no co-owner and no loan, so there is nothing to fill here. Add either in the Token Request (Form 3).</p></Section>}
        </>
      )}
    </FormPage>
  );
}
