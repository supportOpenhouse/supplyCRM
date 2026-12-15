import { Link, useNavigate } from 'react-router-dom';
import { formatDateCompact, formatPrice, isDateBeforeToday } from '../../utils/format.js';
import SlideText from '../SlideText.jsx';
import { Sources, Stage, flatName } from './bits.jsx';

// [sort key, label, width px, right-aligned]. Widths are strict; Flat takes whatever is left.
const COLS = [
  ['flat', 'Flat', null], [null, 'Sources', 132], ['stage', 'Stage', 138], ['stage_at', 'In stage', 98], ['owner', 'Owner', 118],
  ['ask', 'Ask', 94, true], ['oh_price', 'OH price', 108, true], [null, 'First CP', 86], ['follow_up', 'Next date', 148],
];
const FIRST_DIR = { ask: 'desc', oh_price: 'desc', stage_at: 'desc' };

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

export default function UnitsTable({ items, sort, onSort }) {
  const nav = useNavigate();
  const [key, dir] = (sort || 'stage_at:desc').split(':');
  const click = (k) => onSort(`${k}:${key === k ? (dir === 'desc' ? 'asc' : 'desc') : (FIRST_DIR[k] || 'asc')}`);
  if (!items.length) return <div className="card-block"><div className="empty-state">No flats match these filters.</div></div>;
  return (
    <div className="inv-table-wrap">
      <table className="inv-table un-table">
        <colgroup>{COLS.map(([, label, w]) => <col key={label} style={w ? { width: w } : undefined} />)}</colgroup>
        <thead>
          <tr>
            {COLS.map(([k, label, , right]) => (
              <th key={label} className={`inv-th ${right ? 'inv-th-right' : ''} ${k ? 'inv-th-sortable' : ''} ${k === key ? 'inv-th-active' : ''}`}
                aria-sort={k === key ? (dir === 'desc' ? 'descending' : 'ascending') : undefined}
                onClick={k ? () => click(k) : undefined}>
                {label}{k && <span className={`inv-th-arrow ${k === key ? 'inv-th-arrow-active' : ''}`}> {k !== key ? '↕' : dir === 'desc' ? '▼' : '▲'}</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((u) => (
            <tr key={u.id} className="inv-row" onClick={(e) => { if (!e.target.closest('a')) nav(`/units/${u.id}`); }}>
              <td>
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
          ))}
        </tbody>
      </table>
    </div>
  );
}
