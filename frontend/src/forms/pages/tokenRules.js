// Form 3's rules, without the screen: what a saved flat fills in, what a change sets or clears, what is required, the computed amounts and the
// body that is sent. Ported line by line from Forms' public/token-request.html; checked by scripts/check-token-form.mjs.
// GSP and Ask are in LAKHS; the token, deposits, rent, brokerage amounts and incentives are in rupees.
export const MODELS = ['Brokerage', 'Existing'];
export const REGISTRY = ['Registered', 'Unregistered', 'Under Process'];
export const OCCUPANCY = ['Vacant', 'Tenant', 'Owner Staying'];
export const YES_NO = ['Yes', 'No'];
export const PAYMENT = ['Flexible', 'Non Flexible'];
export const ALIGN = ['Seller', 'OH'];
export const BROKERAGE_PCT = ['0', '0.25', '0.375', '0.5', '0.75', '1', '1.25', '1.5', '1.75', '2', '2.5', '3'];
export const OWNER_DOCS = { owner_pan_url: 'PAN Card', owner_aadhaar_front_url: 'Aadhaar Front', owner_aadhaar_back_url: 'Aadhaar Back', owner_property_doc_url: 'Property Ownership Doc' };
const CHEQUE = ['cheque_image_url', 'cheque_account_number', 'cheque_bank_name', 'cheque_ifsc'];
const DEPOSITS = { total_deposit: 'td_pct', performance_guarantee: 'pg_pct', refundable_deposit: 'rd_pct' };     // amount: its % field (not saved)

const str = (v) => (v == null ? '' : String(v));
const num = (v) => parseFloat(str(v).replace(/,/g, '')) || 0;
const pick = (v, options) => (options.includes(str(v)) ? str(v) : '');      // a select shows nothing for a value it doesn't have
const pctOf = (amount, total) => String(Math.round((amount / total) * 100 * 1000) / 1000);
export const dealValue = (f) => num(f.guaranteed_sale_price) * 100000;
export const isBrokerage = (f) => f.deal_model === 'Brokerage';
export const isZeroToken = (f) => isBrokerage(f) || (f.deal_token_amount.trim() !== '' && Number(f.deal_token_amount) === 0);
export const isDirect = (source) => str(source).trim().toLowerCase() === 'direct';
export const askVacate = (f) => f.occupancy_status === 'Owner Staying';
export const askHandover = (f) => !!f.occupancy_status && !(askVacate(f) && f.owner_will_vacate === 'No');
export const submitted = (row) => !!row.token_submitted_at && !row.token_is_draft;

// What a hidden field may not keep.
function settle(f) {
  const x = { ...f };
  // Existing with a zero token has no cheque. Brokerage: Form 5 takes it, so what is stored stays.
  if (!isBrokerage(x) && isZeroToken(x)) CHEQUE.forEach((k) => { x[k] = ''; });
  if (!askVacate(x)) x.owner_will_vacate = '';
  if (!askHandover(x)) x.key_handover_date = '';
  if (x.ama_payment_structure !== 'Flexible') { x.ama_beta_min_pct = ''; x.ama_beta_max_pct = ''; }
  return x;
}
function modelDefaults(x) {
  if (!isBrokerage(x)) { if (x.deal_token_amount.trim() === '') x.deal_token_amount = '10000'; return; }      // a saved token, ₹0 included, stays
  x.ama_maint_alignment ||= 'Seller';
  x.ama_elec_alignment ||= 'Seller';
}

// The form's values for a flat as prefill gives it. options = /api/forms/config's lists.
export function load(d, options) {
  // No model saved: Brokerage, unless it was filed before the choice existed or already has a token or a deposit.
  const filedBefore = !!d.token_submitted_at || ['deal_token_amount', ...Object.keys(DEPOSITS)].some((k) => d[k] != null && Number(d[k]) > 0);
  const na = (v) => str(v).toUpperCase() === 'N/A';
  let docs = d.documents_available || [];
  try { if (typeof docs === 'string') docs = JSON.parse(docs); } catch { docs = []; }
  const known = options.documentsAvailable.map((o) => o.trim());
  const f = {
    uid: d.uid,
    deal_model: MODELS.includes(d.deal_model) ? d.deal_model : filedBefore ? 'Existing' : 'Brokerage',
    seller_brokerage_pct: d.seller_brokerage_pct != null ? String(parseFloat(d.seller_brokerage_pct)) : '',
    seller_brokerage_gst_inclusive: d.seller_brokerage_gst_inclusive === true,
    demand_price: str(d.demand_price || ''),
    token_requested_by: pick(d.token_requested_by, options.assignedByList),
    cheque_bank_name: pick(d.cheque_bank_name, options.banks),
    registry_status: pick(d.registry_status, REGISTRY), occupancy_status: pick(d.occupancy_status, OCCUPANCY), owner_will_vacate: pick(d.owner_will_vacate, YES_NO),
    key_handover_date: str(d.key_handover_date).split('T')[0],
    has_loan: pick(d.has_loan, YES_NO), ama_pg_non_forfeitable: pick(d.ama_pg_non_forfeitable, YES_NO), ama_payment_structure: pick(d.ama_payment_structure, PAYMENT),
    ama_beta_min_pct: d.ama_beta_min_pct != null ? String(parseInt(d.ama_beta_min_pct, 10)) : '', ama_beta_max_pct: d.ama_beta_max_pct != null ? String(parseInt(d.ama_beta_max_pct, 10)) : '',
    ama_maint_alignment: pick(d.ama_maint_alignment, ALIGN), ama_elec_alignment: pick(d.ama_elec_alignment, ALIGN),
    brokerage_ama_signed: pick(d.brokerage_ama_signed, BROKERAGE_PCT), brokerage_registry: pick(d.brokerage_registry, BROKERAGE_PCT),
    ip_na: na(d.rent_payable_initial_period), gp_na: na(d.rent_payable_grace_period),
    documents_available: [...new Set(docs.map((v) => str(v).trim()))].filter((v) => known.includes(v)), other_documents_text: '',
  };
  for (const k of ['co_owner', 'co_owner_number', 'unit_no', 'tower_no', 'floor', 'area_sqft', 'deal_token_amount', 'cheque_image_url', 'cheque_account_number', 'cheque_ifsc',
    'guaranteed_sale_price', ...Object.keys(DEPOSITS), 'initial_period', 'grace_period', 'to_be_released_now', 'additional_brokerage', 'incentive_owner_meeting', 'incentive_visit',
    'token_remarks_printed', 'token_remarks', 'owner_email', 'co_owner_email', 'third_owner_email', 'broker_email', ...Object.keys(OWNER_DOCS)]) f[k] = str(d[k]);
  f.rent_payable_initial_period = f.ip_na ? '' : str(d.rent_payable_initial_period);
  f.rent_payable_grace_period = f.gp_na ? '' : str(d.rent_payable_grace_period);
  const total = dealValue(f);
  for (const [amount, pct] of Object.entries(DEPOSITS)) f[pct] = f[amount] !== '' && total > 0 ? pctOf(num(f[amount]), total) : '';
  modelDefaults(f);
  return settle(f);
}

export const IFSC_BANK = { SBIN: 'State Bank of India', PUNB: 'Punjab National Bank', ICIC: 'ICICI Bank', UTIB: 'Axis Bank', KKBK: 'Kotak Mahindra', HDFC: 'HDFC Bank', YESB: 'Yes Bank', CITI: 'Citi Bank',
  BARB: 'Bank of Baroda', CNRB: 'Canara Bank', UBIN: 'Union Bank', IOBA: 'Indian Overseas Bank', BKID: 'Bank of India' };

// One field changed: the form with everything that follows from it.
// The list's own name for a bank ("ICICI Bank" = "ICICI Bank Ltd."). Forms compared exact names (7 of 13 IFSC codes found nothing) or only the first
// word (State Bank of India became Bank of Baroda).
const plain = (b) => b.toLowerCase().replace(/\b(ltd|limited)\b\.?/g, '').replace(/\s+/g, ' ').trim();
export const bankNamed = (name, banks) => (name ? banks.find((b) => plain(b) === plain(name)) || banks.find((b) => plain(b).startsWith(plain(name)) || plain(name).startsWith(plain(b))) : undefined);
export function change(f, k, v, banks = []) {
  const x = { ...f, [k]: v };
  const total = dealValue(x);
  if (k === 'deal_model') modelDefaults(x);
  if (k === 'cheque_ifsc') { const bank = bankNamed(IFSC_BANK[v.slice(0, 4).toUpperCase()], banks); if (bank) x.cheque_bank_name = bank; }
  for (const [amount, pct] of Object.entries(DEPOSITS)) {
    const p = parseFloat(x[pct]) || 0;
    if ((k === 'guaranteed_sale_price' || k === pct) && total > 0 && p > 0) x[amount] = String(Math.round((total * p) / 100));
    if (k === amount) x[pct] = total > 0 && num(v) > 0 ? pctOf(num(v), total) : '';
  }
  for (const [rent, na] of [['rent_payable_initial_period', 'ip_na'], ['rent_payable_grace_period', 'gp_na']]) {
    if (k === rent && v === '0') x[na] = true;
    if (x[na]) x[rent] = '';
  }
  return settle(x);
}
// What the cheque reader found, on the form.
export function chequeRead(f, d, banks) {
  let x = { ...f };
  if (d.account_number) x.cheque_account_number = d.account_number.replace(/\D/g, '');
  if (d.ifsc_code) x = change(x, 'cheque_ifsc', d.ifsc_code, banks);
  else if (d.bank_name) x.cheque_bank_name = bankNamed(d.bank_name, banks) || x.cheque_bank_name;
  return x;
}

// Deal Information's read-only amounts, as text; '' = not known yet.
export function dealInfo(f) {
  const dv = dealValue(f), pg = num(f.performance_guarantee), ama = f.brokerage_ama_signed, reg = f.brokerage_registry;
  const amount = (pct) => { const p = parseFloat(pct) || 0; return dv > 0 && p > 0 ? Math.round((dv * p) / 100) : pct !== '' ? 0 : null; };
  const any = ama !== '' || reg !== '', released = num(f.to_be_released_now);
  const agreed = any ? String((amount(ama) || 0) + (amount(reg) || 0)) : '';
  const short = pg >= 10000000 ? `${parseFloat((pg / 10000000).toFixed(4))}Cr` : `${parseFloat((pg / 100000).toFixed(4))}L`;
  return {
    value: dv ? String(Math.round(dv)) : '', model: pg > 0 && dv > 0 ? `${pctOf(pg, dv)}% (${short} amount)` : '',
    agreed_brokerage: any ? String((parseFloat(ama) || 0) + (parseFloat(reg) || 0)) : '', total_brokerage_amount: agreed,
    brokerage_ama_signed_amount: str(amount(ama)), brokerage_registry_amount: str(amount(reg)),
    total_cp_amount: String(released + num(f.incentive_visit) + num(f.incentive_owner_meeting) + num(f.additional_brokerage)),
    remaining: agreed === '' ? '' : String(Number(agreed) - released),
  };
}

// [column, label] in the page's order. A Direct deal has no channel partner, so no Deal Information.
// As in Forms, "Performance Guarantee Forfeitable" and "Payment Structure" carry the mark but are not checked.
export function required(f, direct) {
  const brok = isBrokerage(f), list = [];
  const need = (on, ...pairs) => { if (on) list.push(...pairs); };
  need(true, ['unit_no', 'Unit No'], ['tower_no', 'Tower No'], ['floor', 'Floor'], ['area_sqft', 'Area (in sqft)'], ['deal_model', 'Model'], ['token_requested_by', 'Requested By']);
  need(!brok, ['deal_token_amount', 'Token Amount (₹)']);
  need(!isZeroToken(f), ['cheque_account_number', 'Bank A/C No.'], ['cheque_bank_name', 'Bank Name'], ['cheque_ifsc', 'IFSC Code']);
  need(true, ['registry_status', 'Registry Status'], ['occupancy_status', 'Occupancy']);
  need(askHandover(f), ['key_handover_date', 'Tentative Key Handover Date']);
  need(askVacate(f), ['owner_will_vacate', 'Will the owner vacate the property?']);
  need(true, ['guaranteed_sale_price', 'Guaranteed Sale Price (in Lakhs)']);
  need(brok, ['seller_brokerage_pct', 'Brokerage']);
  need(!brok, ['total_deposit', 'Total Deposit (₹)'], ['performance_guarantee', 'PG - Forfeitable (₹)'], ['refundable_deposit', 'Refundable Deposit (₹)']);
  need(true, ['initial_period', 'Initial Period (in days)']);
  need(!brok && !f.ip_na, ['rent_payable_initial_period', 'Rent Payable (in ₹)']);
  need(!brok, ['grace_period', 'Grace Period (in days)']);
  need(!brok && !f.gp_na, ['rent_payable_grace_period', 'Rent Payable (in ₹)']);
  need(f.ama_payment_structure === 'Flexible', ['ama_beta_min_pct', 'Range Min'], ['ama_beta_max_pct', 'Range Max']);
  need(true, ['ama_maint_alignment', 'Maintenance Charges Alignment'], ['ama_elec_alignment', 'Electricity Charges Alignment']);
  need(!direct, ['brokerage_ama_signed', 'Brokerage - AMA signed (%)'], ['brokerage_registry', 'Brokerage - Registry (%)'], ['to_be_released_now', 'To be Released Now (₹)'],
    ['additional_brokerage', 'Additional Brokerage (₹)'], ['incentive_owner_meeting', 'Incentive for Owner Meeting (₹)'], ['incentive_visit', 'Incentive for Visit (₹)']);
  need(true, ['owner_email', 'Owner Email']);
  return list;
}
// Why it can't be submitted: { say: the toast, bad: the columns to mark }, or null. `row` = the flat as loaded.
export function problem(f, row) {
  const missing = required(f, isDirect(row.source)).filter(([k]) => !f[k].trim());
  if (missing.length) return { say: `Missing: ${missing.slice(0, 3).map(([, label]) => label).join(', ')}`, bad: missing.map(([k]) => k) };
  if (isBrokerage(f)) { const v = parseFloat(f.seller_brokerage_pct); if (!(v > 0 && v <= 100)) return { say: 'Enter the Brokerage %', bad: ['seller_brokerage_pct'] }; }
  if (!f.has_loan) return { say: 'Select Any Loan?', bad: ['has_loan'] };
  if (!f.documents_available.length) return { say: 'Select at least one document', bad: ['documents_available'] };
  const papers = submitted(row) ? [] : Object.keys(OWNER_DOCS).filter((k) => !f[k]);
  return papers.length ? { say: `Upload required: ${papers.map((k) => OWNER_DOCS[k]).join(', ')}`, bad: papers } : null;
}

// The body of /submit (the page adds is_draft and for_approval).
export function body(f) {
  const brok = isBrokerage(f), info = dealInfo(f), flex = f.ama_payment_structure === 'Flexible';
  const amount = (v) => (v !== '' ? parseFloat(v.replace(/,/g, '')) : null);
  const beta = (v) => (flex && v !== '' ? parseInt(v, 10) : null);
  const b = {};
  for (const k of ['uid', 'co_owner', 'co_owner_number', 'unit_no', 'tower_no', 'floor', 'area_sqft', 'demand_price', 'deal_model', 'token_requested_by', 'deal_token_amount', ...CHEQUE,
    'registry_status', 'occupancy_status', 'key_handover_date', 'owner_will_vacate', 'initial_period', 'rent_payable_initial_period', 'grace_period', 'rent_payable_grace_period',
    'brokerage_ama_signed', 'brokerage_registry', 'to_be_released_now', 'additional_brokerage', 'incentive_owner_meeting', 'incentive_visit', 'other_documents_text',
    'token_remarks_printed', 'token_remarks', 'owner_email', 'co_owner_email', 'third_owner_email', 'broker_email']) b[k] = f[k];
  for (const k of ['agreed_brokerage', 'total_brokerage_amount', 'brokerage_ama_signed_amount', 'brokerage_registry_amount', 'total_cp_amount']) b[k] = info[k];
  for (const k of ['has_loan', 'ama_pg_non_forfeitable', 'ama_payment_structure', 'ama_maint_alignment', 'ama_elec_alignment', ...Object.keys(OWNER_DOCS)]) b[k] = f[k] || null;
  for (const k of Object.keys(DEPOSITS)) b[k] = amount(f[k]);
  b.guaranteed_sale_price = f.guaranteed_sale_price.replace(/,/g, '');
  b.cheque_account_number = f.cheque_account_number.replace(/,/g, '');
  b.ama_beta_min_pct = beta(f.ama_beta_min_pct);
  b.ama_beta_max_pct = beta(f.ama_beta_max_pct);
  b.documents_available = JSON.stringify(f.documents_available);
  if (isZeroToken(f)) CHEQUE.forEach((k) => { b[k] = null; });
  if (f.ip_na) b.rent_payable_initial_period = 'N/A';
  if (f.gp_na) b.rent_payable_grace_period = 'N/A';
  if (!brok) return { ...b, seller_brokerage_pct: null, seller_brokerage_gst_inclusive: null };
  CHEQUE.forEach((k) => { delete b[k]; });          // Form 5's: not sent, so the server keeps what is stored
  const pct = f.seller_brokerage_pct.trim();
  return { ...b, seller_brokerage_pct: pct !== '' ? parseFloat(pct) : null, seller_brokerage_gst_inclusive: f.seller_brokerage_gst_inclusive,
    deal_token_amount: '0', total_deposit: 0, performance_guarantee: 0, refundable_deposit: 0, rent_payable_initial_period: 'N/A', ama_pg_non_forfeitable: null };
}
