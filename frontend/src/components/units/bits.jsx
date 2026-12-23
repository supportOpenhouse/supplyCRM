// Small pieces shared by Units and the Unit page. Classes are the portal's own.
import { IconCheck } from '../icons.jsx';
import SlideText, { slideOnHover } from '../SlideText.jsx';
import { STAGE_DOT_COLOR as DOT } from '../../utils/format.js';

// Direct's own stage colours, on the CRM's one stage list.
export const STAGE_COLOR = {
  New: DOT.lead, Contacted: DOT.call_not_received, Qualified: DOT.qualified, 'Visit scheduled': DOT.visit_scheduled,
  'Visit done': DOT.visit_completed, Negotiation: DOT.pipeline, Token: DOT.token_to_ama, AMA: DOT.active,
  Handover: DOT.onboarded, Listed: DOT.onboarded, 'Future prospect': DOT.visit_cancelled, Lost: DOT.rejected,
};

// The Supply Tracker's statuses on the same palette (each through the CRM stage it maps to; services/units.py FORMS_STAGE).
const STATUS_STAGE = {
  'Visit Scheduled': 'Visit scheduled', 'Visit Completed': 'Visit done', Followup: 'Negotiation', Negotiation: 'Negotiation',
  'Token Requested': 'Token', 'Token Transferred': 'Token', 'AMA Req': 'AMA', 'AMA Signed': 'AMA', 'Key Handover': 'Handover', Listed: 'Listed',
  'Future Prospect': 'Future prospect',
};
export const statusColor = (s) => (s ? STAGE_COLOR[STATUS_STAGE[s] || 'Lost'] : DOT.lead);

export const flatName = (u) => (u.partial ? 'Unit not known' : `${u.tower}-${u.unit}`);

// The source the visit was booked from is ticked and filled; the flat's other sources are faded.
// Before a visit nothing is linked, so they all look the same.
export function Sources({ u }) {
  const l = u.linked?.ref ? u.linked : null;
  const faded = l ? 'src-other' : '';
  const cps = u.cp_count - (l?.kind === 'CP' ? 1 : 0);
  return (
    <span className="un-chips">
      {l && <span className="city-chip src-linked" title={`Linked source: ${l.ref}`}><IconCheck size={11} />{l.cp_code || l.kind}</span>}
      {u.channels.filter((c) => c !== l?.kind).map((c) => <span key={c} className={`city-chip src-manual ${faded}`}>{c}</span>)}
      {cps > 0 && <span className={`city-chip ${faded}`}>{l?.kind === 'CP' ? `+${cps} CP` : `CP${cps > 1 ? ` ×${cps}` : ''}`}</span>}
      {u.ask_conflict && <span className="city-chip un-warn">Asks differ</span>}
    </span>
  );
}

export function Stage({ stage, detail }) {
  return (
    <>
      <SlideText><span className="stage-dot" style={{ background: STAGE_COLOR[stage] }} />{stage}</SlideText>
      {detail && <SlideText className="un-sub">{detail}</SlideText>}
    </>
  );
}

// A headline count that is also a filter.
export function Tile({ num, label, sub, on, onClick }) {
  return (
    <button type="button" className={`count-pill un-tile ${on ? 'count-pill-active' : ''}`} aria-pressed={on} onClick={onClick} {...slideOnHover}>
      <span className="num">{num == null ? '—' : num.toLocaleString('en-IN')}</span>
      <span className="un-tile-text">
        <SlideText passive className="lbl">{label}</SlideText>
        {sub && <SlideText passive className="un-sub">{sub}</SlideText>}
      </span>
    </button>
  );
}
