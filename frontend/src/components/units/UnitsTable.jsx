import { Fragment, useState } from 'react';
import { Link } from 'react-router-dom';
import { formatDateCompact, formatPrice, isDateBeforeToday } from '../../utils/format.js';
import { IconChevron } from '../icons.jsx';
import SlideText from '../SlideText.jsx';
import SortHead from './SortHead.jsx';
import UnitDropdown from './UnitDropdown.jsx';
import { Sources, Stage, flatName } from './bits.jsx';

// See SortHead. Widths are strict; Flat takes whatever is left.
const COLS = [
  ['flat', 'Flat', null], [null, 'Sources', 152], ['stage', 'Stage', 138], ['stage_at', 'In stage', 98, false, 'desc'], ['owner', 'POC', 112],
  ['ask', 'Ask', 94, true, 'desc'], ['oh_price', 'OH price', 108, true, 'desc'], [null, 'First CP', 86], ['follow_up', 'Next date', 146],
];

function NextDate({ u }) {
  const visit = u.state === 'open' && u.stage === 'Visit scheduled';
  const day = visit ? u.visit_date : u.follow_up;
  if (!day) return '—';
  return (
    <>
      {visit ? 'Visit ' : ''}{formatDateCompact(day)}
      {isDateBeforeToday(day) && <span className="stage-overdue">Overdue</span>}
    </>
  );
}

export default function UnitsTable({ items, sort, onSort, onChange }) {
  const [open, setOpen] = useState(null);      // one row at a time
  const flip = (id) => setOpen((o) => (o === id ? null : id));
  if (!items.length) return <div className="card-block"><div className="empty-state">No flats match these filters.</div></div>;
  return (
    <div className="inv-table-wrap">
      <table className="inv-table un-table">
        <SortHead cols={COLS} sort={sort} fallback="stage_at:desc" onSort={onSort} />
        <tbody>
          {items.map((u) => (
            <Fragment key={u.id}>
            <tr className={`inv-row ${open === u.id ? 'inv-row-open' : ''}`} tabIndex={0} aria-expanded={open === u.id}
              onClick={(e) => { if (!e.target.closest('a')) flip(u.id); }} onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) flip(u.id); }}>
              <td className="ud-flat">
                <span className="ud-chev"><IconChevron size={14} /></span>
                <SlideText><Link className="inv-td-society" to={`/units/${u.id}`}>{u.society} · {flatName(u)}</Link></SlideText>
                <SlideText className="un-sub">{[u.id, u.city, u.bhk && `${u.bhk} BHK`, u.tier && `L${u.tier}`].filter(Boolean).join(' · ')}</SlideText>
              </td>
              <td><SlideText><Sources u={u} /></SlideText></td>
              <td><Stage stage={u.stage} detail={u.detail} /></td>
              <td className="inv-td-muted">{u.days}d</td>
              <td className={u.owner === 'Unallocated' ? 'inv-td-muted' : ''}><SlideText>{u.owner}</SlideText></td>
              <td className="inv-td-num">{formatPrice(u.ask)}</td>
              <td className="inv-td-num">{formatPrice(u.oh_price)}</td>
              <td>{u.cp_code || '—'}</td>
              <td><SlideText><NextDate u={u} /></SlideText></td>
            </tr>
            {open === u.id && <tr className="ud-row"><td colSpan={COLS.length}><UnitDropdown id={u.id} onChange={onChange} /></td></tr>}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}
