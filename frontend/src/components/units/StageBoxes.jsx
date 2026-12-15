import SlideText, { slideOnHover } from '../SlideText.jsx';
import { STAGE_COLOR } from './bits.jsx';

// Direct's stage count boxes: ALL first, pick as many as you like, click again to unpick.
export default function StageBoxes({ data, params, set, openOnly }) {
  const picked = (params.get('stage') || '').split('|').filter(Boolean);
  const toggle = (s) => set({ stage: (picked.includes(s) ? picked.filter((x) => x !== s) : [...picked, s]).join('|') });
  const box = (key, label, n, on, onClick) => (
    <button key={key} type="button" aria-pressed={on} className={on ? 'count-pill count-pill-active' : 'count-pill'} onClick={onClick} {...slideOnHover}>
      <div className="num" style={{ color: STAGE_COLOR[key] }}>{n == null ? '—' : n.toLocaleString('en-IN')}</div>
      <SlideText passive className="lbl">{label.toUpperCase()}</SlideText>
    </button>
  );
  const stages = (data?.stages || Object.keys(STAGE_COLOR).map((stage) => ({ stage })))
    .filter((s) => !openOnly || !['Future prospect', 'Lost'].includes(s.stage));
  return (
    <div className="stage-counts un-boxes un-boxes-fill">
      <div className="stage-pills">
        {box('all', 'All open', data?.open, !picked.length, () => set({ stage: '' }))}
        {stages.map((s) => box(s.stage, s.stage, s.count, picked.includes(s.stage), () => toggle(s.stage)))}
      </div>
    </div>
  );
}
