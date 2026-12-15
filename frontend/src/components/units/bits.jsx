// Small pieces shared by Pipeline, Units and the Unit page. Classes are the portal's own.
import SlideText from '../SlideText.jsx';
import { STAGE_DOT_COLOR as DOT } from '../../utils/format.js';

// Direct's own stage colours, on the CRM's one stage list.
export const STAGE_COLOR = {
  New: DOT.lead, Contacted: DOT.call_not_received, Qualified: DOT.qualified, 'Visit scheduled': DOT.visit_scheduled,
  'Visit done': DOT.visit_completed, Negotiation: DOT.pipeline, Token: DOT.token_to_ama, AMA: DOT.active,
  Handover: DOT.onboarded, Listed: DOT.onboarded, 'Future prospect': DOT.visit_cancelled, Lost: DOT.rejected,
};
const CHIP = { 'AI call': 'src-ai_call', Meta: 'src-meta', Direct: 'src-manual' };

export const flatName = (u) => (u.partial ? 'Unit not known' : `${u.tower}-${u.unit}`);

export function Sources({ u }) {
  return (
    <span className="un-chips">
      {u.channels.map((c) => <span key={c} className={`city-chip ${CHIP[c] || ''}`}>{c}</span>)}
      {u.cp_count > 0 && <span className="city-chip">CP{u.cp_count > 1 ? ` ×${u.cp_count}` : ''}</span>}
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
