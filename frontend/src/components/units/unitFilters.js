// The Filters modal's fields for Units and Pipeline.
export const UNIT_FILTERS = {
  optionsUrl: '/api/units/options',
  fields: [
    { type: 'pick', key: 'society', label: 'Society', options: 'societies', placeholder: 'Pick societies…' },
    { type: 'pick', key: 'mm', label: 'Micro market', options: 'micro_markets', placeholder: 'Pick micro markets…' },
    { type: 'pick', key: 'owner', label: 'POC', options: 'owners', placeholder: 'Pick POCs…' },
    { type: 'pills', key: 'source', label: 'Source', options: 'sources', many: true },
    { type: 'pills', key: 'bhk', label: 'BHK', many: true, options: [...['1', '2', '2.5', '3', '3.5', '4', '5'].map((n) => [n, `${n} BHK`]), ['other', 'Other']] },
    { type: 'pills', key: 'tier', label: 'Society tier', many: true, options: [['1', 'L1'], ['2', 'L2'], ['3', 'L3'], ['none', 'No tier']] },
    { type: 'pills', key: 'oh_price', label: 'OH Price', options: [['missing', 'No OH price'], ['matched', 'Has OH price']] },
    { type: 'pills', key: 'age', label: 'Time in stage', options: [['7', '7+ days'], ['14', '14+ days'], ['30', '30+ days']] },
    { type: 'range', keys: ['price_min', 'price_max'], label: 'Asking price (₹)' },
    { type: 'range', keys: ['var_min', 'var_max'], label: 'Ask vs OH price (%)' },
    { type: 'pills', key: 'conflict', label: 'Asks', options: [['1', 'Asks differ between sources']] },
    { type: 'pills', key: 'starred', label: 'Starred', options: [['1', 'Starred only']] },
    { type: 'pills', key: 'pending_followup', label: 'Follow-up', options: [['1', 'Follow-up pending']] },
    { type: 'pills', key: 'priority_request', label: 'Priority', options: [['1', 'Priority requests']] },
  ],
};
