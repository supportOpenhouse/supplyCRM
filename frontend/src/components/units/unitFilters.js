// The Filters modal's fields for the Supply Tracker (Units). Labels and options are the Supply Closure Tracker's
// (docs/phase1-tracker-list-spec.md §3); the last block is the Supply CRM's own filters, which the Tracker doesn't have.
// The page's tiles set `only` (Home's links too); the status boxes and the Status field share `status`.
export const ALL_STATUSES = ['AMA Req', 'AMA Signed', 'Cancelled Post Token', 'Dead - Legal', 'Dead - Not Interested', 'Dead - Sold', 'Duplicacy', 'Followup',
  'Future Prospect', 'Key Handover', 'Listed', 'Negotiation', 'OH Rejected', 'Seller Rejected', 'Token Requested', 'Token Transferred', 'Visit Cancelled',
  'Visit Completed', 'Visit Scheduled'];
const BLANK = { value: '_blank_', label: '(Blank)' };

// Micromarkets of the picked city (all cities when none), (Blank) first.
export const microMarkets = (opts, city) => (city ? opts?.micro_markets?.[city] || []
  : [...new Set(Object.values(opts?.micro_markets || {}).flat())].sort((a, b) => a.localeCompare(b)));

export const UNIT_FILTERS = {
  optionsUrl: '/api/units/options',
  fields: [
    { type: 'pills', key: 'date', label: 'Date Added', fallback: '',
      options: [['', 'ALL'], ['today', 'Today'], ['yesterday', 'Yesterday'], ['week', 'This Week'], ['month', 'This Month'], ['custom', 'Custom']] },
    { type: 'range', keys: ['from', 'to'], label: 'Date Added (Custom)', input: 'date', when: (form) => form.date === 'custom' },
    { type: 'pick', key: 'status', label: 'Status', placeholder: 'ALL', clearLabel: 'Clear all',
      options: [{ value: '_nostage_', label: '(No Stage / Other)' }, { value: '_priority_', label: '★ Marked Priority' }, ...ALL_STATUSES] },
    { type: 'pick', key: 'mm', label: 'Micromarket', placeholder: 'ALL', clearLabel: 'Clear all',
      options: (opts, params) => [BLANK, ...microMarkets(opts, params.get('city'))] },
    { type: 'pick', key: 'poc', label: 'POC', placeholder: 'ALL', clearLabel: 'Clear all', options: (opts) => [BLANK, ...(opts?.pocs || [])] },
    { type: 'pills', key: 'source', label: 'Source', fallback: '', options: [['', 'ALL'], ['CP', 'CP'], ['Direct', 'Direct']] },
    { type: 'pills', key: 'affordable', label: 'Affordable', fallback: '', options: [['', 'Affordable: Yes, No'], ['Yes', 'Affordable: Yes'], ['No', 'Affordable: No']] },
    { type: 'pills', key: 'negfloor', label: 'Floor', options: [['1', '-ve value floors']] },
    { type: 'pills', key: 'followup', label: 'Followup', many: true,
      options: [['past_due', 'Past Due'], ['today', 'Today'], ['tomorrow', 'Tomorrow'], ['week', 'Within 7 Days'], ['future', 'Future (>7 Days)'], ['none', '(No Followup Date)']] },
    // the Supply CRM's own (Home's links also use age, var_max, conflict and priority_request)
    { type: 'pick', key: 'society', label: 'Society', options: 'societies', placeholder: 'Pick societies…' },
    { type: 'pills', key: 'bhk', label: 'Config', many: true, options: [...['1', '2', '2.5', '3', '3.5', '4', '5'].map((n) => [n, `${n} BHK`]), ['other', 'Other']] },
    { type: 'pills', key: 'tier', label: 'Society tier', many: true, options: [['1', 'L1'], ['2', 'L2'], ['3', 'L3'], ['none', 'No tier']] },
    { type: 'pills', key: 'oh_price', label: 'OH Price', options: [['missing', 'No OH Price'], ['matched', 'Has OH Price']] },
    { type: 'pills', key: 'age', label: 'Time in stage', options: [['7', '7+ days'], ['14', '14+ days'], ['30', '30+ days']] },
    { type: 'range', keys: ['price_min', 'price_max'], label: 'Ask (₹)' },
    { type: 'range', keys: ['var_min', 'var_max'], label: 'Ask vs OH Price (%)' },
    { type: 'pills', key: 'conflict', label: 'Asks', options: [['1', 'Asks differ between sources']] },
    { type: 'pills', key: 'pending_followup', label: 'Followup pending', options: [['1', 'Followup pending']] },
    { type: 'pills', key: 'priority_request', label: 'Direct Demand priority', options: [['1', 'Direct Demand priority requests']] },
  ],
};
