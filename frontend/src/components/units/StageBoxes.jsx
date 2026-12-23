import SlideText, { slideOnHover } from '../SlideText.jsx';
import { statusColor } from './bits.jsx';

// Direct's count boxes on the Supply Closure Tracker's ten status tabs, then Future Prospect and Lost: ALL (= every flat, any status) first, pick as many as
// you like, click again to unpick. While Token Requested is picked, its Approved / Rejected / Pending boxes show under them (one at a time).
const TABS = ['Visit Scheduled', 'Visit Completed', 'Followup', 'Negotiation', 'Token Requested', 'Token Transferred', 'AMA Req', 'AMA Signed',
  'Key Handover', 'Listed'];
const FUTURE = 'Future Prospect';
// Lost = every dead status, one box for the eight (docs/phase1-tracker-list-spec.md §7)
const LOST = ['Visit Cancelled', 'Cancelled Post Token', 'Dead - Legal', 'Dead - Not Interested', 'Dead - Sold', 'Duplicacy', 'OH Rejected', 'Seller Rejected'];
const TOKEN = [['approved', 'Approved'], ['not_approved', 'Rejected'], ['pending', 'Pending']];

// The picked statuses a lit box shows (the eight Lost ones only when all are picked). The rest were picked in the Filters box.
export const boxed = (picked) => [...picked.filter((s) => TABS.includes(s) || s === FUTURE), ...(LOST.every((s) => picked.includes(s)) ? LOST : [])];

export default function StageBoxes({ data, params, set }) {
  const picked = (params.get('status') || '').split('|').filter(Boolean);
  const token = params.get('token') || '';
  const pick = (next) => set({ status: next.join('|'), ...(next.includes('Token Requested') ? {} : { token: '' }) });
  const toggle = (s) => pick(picked.includes(s) ? picked.filter((x) => x !== s) : [...picked, s]);
  const lost = LOST.every((s) => picked.includes(s));
  const box = (key, label, n, on, onClick, color) => (
    <button key={key} type="button" aria-pressed={on} className={on ? 'count-pill count-pill-active' : 'count-pill'} onClick={onClick} {...slideOnHover}>
      <div className="num" style={color ? { color } : undefined}>{n == null ? '—' : n.toLocaleString('en-IN')}</div>
      <SlideText passive className="lbl">{label.toUpperCase()}</SlideText>
    </button>
  );
  // the counts ignore the status pick (api/units.py list_units)
  const count = (statuses) => (data ? statuses.reduce((n, s) => n + (data.statuses[s] || 0), 0) : null);
  return (
    <>
      <div className="stage-counts un-boxes un-boxes-fill">
        <div className="stage-pills">
          {box('all', 'ALL', data ? Object.values(data.statuses).reduce((n, k) => n + k, 0) : null, !picked.length, () => set({ status: '', token: '' }))}
          {TABS.map((s) => box(s, s, count([s]), picked.includes(s), () => toggle(s), statusColor(s)))}
          {box(FUTURE, FUTURE, count([FUTURE]), picked.includes(FUTURE), () => toggle(FUTURE), statusColor(FUTURE))}
          {box('lost', 'Lost', count(LOST), lost, () => pick(lost ? picked.filter((s) => !LOST.includes(s)) : [...new Set([...picked, ...LOST])]), statusColor(LOST[0]))}
        </div>
      </div>
      {picked.includes('Token Requested') && (
        <div className="stage-counts un-boxes">
          <span className="field-lbl">Token Requested:</span>
          <div className="stage-pills">
            {TOKEN.map(([k, l]) => box(k, l, data?.token?.[k], token === k, () => set({ token: token === k ? '' : k })))}
          </div>
        </div>
      )}
    </>
  );
}
