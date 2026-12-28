// Check: Form 3 (src/forms/pages/tokenRules.js) asks for and sends what Supply Forms' own page does.
// Run from the repo root: node frontend/scripts/check-token-form.mjs. Reads (never runs) ../ohsupplyforms' token-request.html: its fields, required marks
// and options are compared as they are; the three bodies below were written by hand from its collectBody().
import assert from 'node:assert/strict';
import fs from 'node:fs';
import * as R from '../src/forms/pages/tokenRules.js';

const page = new URL('../../../ohsupplyforms/openhouse-forms/public/token-request.html', import.meta.url);
const form = fs.readFileSync(page, 'utf8').match(/<form id="tokenForm"[\s\S]*?<\/form>/)[0].replace(/<!--[\s\S]*?-->/g, '');
const text = (h) => h.replace(/<span[\s\S]*?<\/span>/g, '').replace(/<[^>]+>/g, '').trim();
const fields = form.split('<div class="fg"').slice(1).map((h) => ({ label: text(h.match(/<label[^>]*>([\s\S]*?)<\/label>/)?.[1] || ''),
  controls: [...h.matchAll(/<(?:input|select|textarea)[^>]*>/g)].map((m) => m[0]), options: [...h.matchAll(/<option(?: value="[^"]*")?>([^<]*)/g)].map((m) => m[1]).filter((o) => !/^Select/.test(o)) }));
const name = (c) => c.match(/ name="([^"]+)"/)?.[1];
const always = fields.flatMap((x) => x.controls.filter((c) => / required[ >]/.test(c)).map((c) => [name(c), x.label]));
const names = new Set([...form.matchAll(/<(?:input|select|textarea)[^>]* name="([^"]+)"/g)].map((m) => m[1]));
const options = { assignedByList: ['Asha Rao'], banks: ['Axis Bank Ltd.', 'State Bank of India', 'Bank of Baroda'], documentsAvailable: ['  Allotment Letter issued by the Builder', '  Other Documents'] };
const optionsOf = (k) => fields.find((x) => x.controls.some((c) => name(c) === k)).options;
for (const [k, list] of [['deal_model', R.MODELS], ['registry_status', R.REGISTRY], ['occupancy_status', R.OCCUPANCY], ['owner_will_vacate', R.YES_NO], ['ama_maint_alignment', R.ALIGN],
  ['ama_elec_alignment', R.ALIGN], ['brokerage_ama_signed', R.BROKERAGE_PCT], ['brokerage_registry', R.BROKERAGE_PCT]]) assert.deepEqual(list, optionsOf(k), k);

const row = { uid: 'OHGC1001', source: 'CP', unit_no: '101', tower_no: 'T1', floor: 'Top', area_sqft: 1250.5, demand_price: 120, co_owner: null, co_owner_number: null, owner_email: 'o@x.in', documents_available: [],
  owner_pan_url: 'p', owner_aadhaar_front_url: 'af', owner_aadhaar_back_url: 'ab', owner_property_doc_url: 'pd', cheque_image_url: 'gs://b/old', cheque_bank_name: 'Bank of Baroda', cheque_account_number: '9', cheque_ifsc: 'BARB0AAAAAA' };
const fill = (r, steps) => steps.reduce((f, [k, v]) => R.change(f, k, v, options.banks), R.load(r, options));
const deal = [['token_requested_by', 'Asha Rao'], ['registry_status', 'Registered'], ['occupancy_status', 'Vacant'], ['key_handover_date', '2027-01-15'], ['guaranteed_sale_price', '100'], ['initial_period', '60'],
  ['grace_period', '30'], ['gp_na', true], ['has_loan', 'No'], ['ama_payment_structure', 'Non Flexible'], ['ama_maint_alignment', 'Seller'], ['ama_elec_alignment', 'OH'], ['brokerage_ama_signed', '0.375'],
  ['brokerage_registry', '0.5'], ['to_be_released_now', '20000'], ['additional_brokerage', '0'], ['incentive_owner_meeting', '500'], ['incentive_visit', '1000'], ['documents_available', ['Other Documents']], ['other_documents_text', 'NOC']];
const existing = [['deal_model', 'Existing'], ...deal, ['td_pct', '5'], ['performance_guarantee', '200000'], ['refundable_deposit', '300000'], ['rent_payable_initial_period', '0'], ['ama_pg_non_forfeitable', 'No']];
const same = { uid: 'OHGC1001', co_owner: '', co_owner_number: '', unit_no: '101', tower_no: 'T1', floor: 'Top', area_sqft: '1250.5', demand_price: '120', token_requested_by: 'Asha Rao', registry_status: 'Registered',
  occupancy_status: 'Vacant', key_handover_date: '2027-01-15', owner_will_vacate: '', guaranteed_sale_price: '100', initial_period: '60', rent_payable_initial_period: 'N/A', grace_period: '30',
  rent_payable_grace_period: 'N/A', has_loan: 'No', ama_payment_structure: 'Non Flexible', ama_beta_min_pct: null, ama_beta_max_pct: null, ama_maint_alignment: 'Seller', ama_elec_alignment: 'OH',
  agreed_brokerage: '0.875', total_brokerage_amount: '87500', brokerage_ama_signed: '0.375', brokerage_ama_signed_amount: '37500', brokerage_registry: '0.5', brokerage_registry_amount: '50000',
  to_be_released_now: '20000', additional_brokerage: '0', incentive_owner_meeting: '500', incentive_visit: '1000', total_cp_amount: '21500', documents_available: '["Other Documents"]', other_documents_text: 'NOC',
  token_remarks_printed: '', token_remarks: '', owner_email: 'o@x.in', co_owner_email: '', third_owner_email: '', broker_email: '',
  owner_pan_url: 'p', owner_aadhaar_front_url: 'af', owner_aadhaar_back_url: 'ab', owner_property_doc_url: 'pd' };
const amounts = { total_deposit: 500000, performance_guarantee: 200000, refundable_deposit: 300000, seller_brokerage_pct: null, seller_brokerage_gst_inclusive: null, ama_pg_non_forfeitable: 'No', deal_model: 'Existing' };
const cheque = ['cheque_image_url', 'cheque_account_number', 'cheque_bank_name', 'cheque_ifsc'];
const nul = (keys) => Object.fromEntries(keys.map((k) => [k, null]));
// The page's own [required] fields, minus what applyModel / the N/A ticks / a hidden card switch off, plus what they switch on (each after the field before it).
const wanted = (off, on = {}) => always.filter(([k]) => !off.includes(k)).flatMap((x) => [x, ...(on[x[0]] || [])]);
const handover = { occupancy_status: [['key_handover_date', 'Tentative Key Handover Date']] };
const noRent = ['rent_payable_initial_period', 'rent_payable_grace_period'];

// 1. Existing with a token: ₹10,000 by itself, the cheque asked for and sent, ₹0 rent = N/A.
let f = fill(row, existing);
assert.equal(f.deal_token_amount, '10000');
assert.deepEqual(R.body(f), { ...same, ...amounts, deal_token_amount: '10000', cheque_image_url: 'gs://b/old', cheque_account_number: '9', cheque_bank_name: 'Bank of Baroda', cheque_ifsc: 'BARB0AAAAAA' });
assert.deepEqual(new Set(Object.keys(R.body(f))), new Set([...names, 'documents_available', 'seller_brokerage_gst_inclusive', ...Object.keys(R.OWNER_DOCS)]));
assert.deepEqual(R.required(f, false), wanted(noRent, handover));
assert.equal(R.problem(f, row), null);
assert.equal(R.problem({ ...f, unit_no: ' ', cheque_ifsc: '' }, row).say, 'Missing: Unit No, IFSC Code');
assert.equal(R.problem({ ...f, owner_pan_url: '' }, row).say, 'Upload required: PAN Card');
assert.equal(R.problem({ ...f, owner_pan_url: '' }, { ...row, token_submitted_at: 'x', token_is_draft: false }), null);
const flex = R.change(R.change(f, 'ama_payment_structure', 'Flexible'), 'occupancy_status', 'Owner Staying');
assert.deepEqual(R.required(flex, true).map(([k]) => k).filter((k) => /beta|vacate|handover|brokerage|incentive|released/.test(k)), ['key_handover_date', 'owner_will_vacate', 'ama_beta_min_pct', 'ama_beta_max_pct']);
assert.equal(R.change(flex, 'owner_will_vacate', 'No').key_handover_date, '');

// 2. Existing with a zero token: no cheque asked for, and the stored one is cleared.
f = fill(row, [...existing, ['deal_token_amount', '0']]);
assert.deepEqual(R.body(f), { ...same, ...amounts, deal_token_amount: '0', ...nul(cheque) });
assert.deepEqual(R.required(f, false), wanted([...noRent, ...cheque], handover));

// 3. Brokerage: ₹0 token and deposits, no rent, a brokerage % instead, and the cheque not sent at all (Form 5 owns it).
f = fill(row, [...deal, ['seller_brokerage_pct', '2'], ['seller_brokerage_gst_inclusive', true]]);
assert.deepEqual(R.body(f), { ...same, deal_model: 'Brokerage', seller_brokerage_pct: 2, seller_brokerage_gst_inclusive: true, deal_token_amount: '0', total_deposit: 0, performance_guarantee: 0,
  refundable_deposit: 0, ama_pg_non_forfeitable: null });
assert.deepEqual(R.required(f, false), wanted([...noRent, ...cheque, 'deal_token_amount', 'total_deposit', 'performance_guarantee', 'refundable_deposit', 'grace_period'],
  { ...handover, guaranteed_sale_price: [['seller_brokerage_pct', 'Brokerage']] }));
assert.equal(R.problem({ ...f, seller_brokerage_pct: '101' }, row).say, 'Enter the Brokerage %');
console.log('Form 3: same required fields, options and bodies as Supply Forms (Existing with token, zero token, Brokerage)');
