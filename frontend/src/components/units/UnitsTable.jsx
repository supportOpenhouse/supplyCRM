import { Fragment, useState } from 'react';
import { Link } from 'react-router-dom';
import { formatDateCompact, formatDateShort as day, formatPrice, isDateBeforeToday } from '../../utils/format.js';
import { IconChevron } from '../icons.jsx';
import SlideText from '../SlideText.jsx';
import SortHead from './SortHead.jsx';
import UnitDropdown from './UnitDropdown.jsx';
import { Sources, flatName, statusColor } from './bits.jsx';

// See SortHead. Widths are strict; the first column takes whatever is left. Headers and cell words are the
// Supply Closure Tracker's where it has the same field (docs/phase1-tracker-list-spec.md §4); In stage, First CP and Next date are ours.
// Prices keep the old list's values and format (₹ L / ₹ Cr), and the server sorts them on the same values.
const COLS = [
  ['society', 'Society', null], [null, 'Source', 152], ['status', 'Status', 138], ['stage_at', 'In stage', 98, false, 'desc'], ['poc', 'POC', 112],
  ['ask', 'Ask (in Lakhs)', 116, true, 'desc'], ['oh_price', 'OH Price', 108, true, 'desc'], [null, 'First CP', 86], ['follow_up', 'Next date', 146],
];

// helpers.js ohPriceCell: its words, in the list's plain cells (the reason on the second line); a matched price as the old list showed it
function OhPrice({ u }) {
  const c = u.oh_check;
  if (!c) return '—';
  if (c.state === 'match') return <span title={c.area ? `Matched ${c.area}sqft` : 'Matched on area'}>{formatPrice(u.oh_price)}</span>;
  const [sub, tip] = {
    no_area: ['no area', "Listing has no area, so it can't be area-matched"],
    area_off: ['area off', `Nearest priced area is ${c.off} sqft off — open card to verify`],
    no_match: ['no match', 'No OH price for this society'],
  }[c.state] || [];
  return <><SlideText><span title={tip}>Check Price</span></SlideText>{sub && <SlideText className="un-sub"><span title={tip}>{sub}</span></SlideText>}</>;
}

// tokenapproval.js: the line under the status
const approver = (email) => { const s = String(email || '').split('@')[0].split('.')[0]; return s ? s[0].toUpperCase() + s.slice(1) : ''; };
function tokenLine(t, status) {
  if (t.uid.startsWith('LEGACY-') || !t.token_submitted) return '';
  if (!t.token_approval) return status === 'Token Requested' ? (t.token_mail_sent ? 'Token approval pending' : 'Token request mail not sent') : '';
  return `Token ${t.token_approval === 'approved' ? 'approved' : 'rejected'} by ${approver(t.token_by)} on ${day(t.token_at)}`;
}

function Status({ u }) {
  const shown = u.status || '—';
  const locked = shown === 'Cancelled Post Token';
  const sub = [tokenLine(u.tk, u.status), u.tk.status_at && day(u.tk.status_at)].filter(Boolean).join(' · ');   // the token state first: it is what fits
  return (
    <>
      <SlideText><span className="stage-dot" style={{ background: statusColor(u.status) }} />
        <span title={locked ? 'Stage locked — Cancelled Post Token cannot be changed' : undefined}>{locked ? `🔒 ${shown}` : shown}</span></SlideText>
      {sub && <SlideText className="un-sub">{sub}</SlideText>}
    </>
  );
}

function NextDate({ u }) {
  const visit = u.state === 'open' && u.stage === 'Visit scheduled';
  const date = visit ? u.visit_date : u.follow_up;
  if (!date) return '—';
  return (
    <>
      {visit ? 'Visit ' : ''}{formatDateCompact(date)}
      {isDateBeforeToday(date) && <span className="stage-overdue">Past Due</span>}
    </>
  );
}

export default function UnitsTable({ items, sort, onSort, onChange, empty = 'No properties match the current filters' }) {
  const [open, setOpen] = useState(null);      // one row at a time
  const flip = (id) => setOpen((o) => (o === id ? null : id));
  if (!items.length) return <div className="card-block"><div className="empty-state">{empty}</div></div>;
  return (
    <div className="inv-table-wrap">
      <table className="inv-table un-table">
        <SortHead cols={COLS} sort={sort} fallback="id:asc" onSort={onSort} />
        <tbody>
          {items.map((u) => (
            <Fragment key={u.id}>
            <tr className={`inv-row ${open === u.id ? 'inv-row-open' : ''}`} tabIndex={0} aria-expanded={open === u.id}
              onClick={(e) => { if (!e.target.closest('a')) flip(u.id); }} onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) flip(u.id); }}>
              <td className="ud-flat">
                <span className="ud-chev"><IconChevron size={14} /></span>
                <SlideText>{u.tier && <span className="city-chip un-tier">L{u.tier}</span>}<Link className="inv-td-society" to={`/units/${u.id}`}>{u.society} · {flatName(u)}</Link></SlideText>
                <SlideText className="un-sub">{[u.id, u.city, u.bhk && `${u.bhk} BHK`].filter(Boolean).join(' · ')}</SlideText>
              </td>
              <td><SlideText><Sources u={u} /></SlideText></td>
              <td><Status u={u} /></td>
              <td className="inv-td-muted">{u.stage_at ? `${u.days}d` : '—'}</td>
              <td className={u.tk.poc ? '' : 'inv-td-muted'}><SlideText>{u.tk.poc || '—'}</SlideText></td>
              <td className="inv-td-num">{formatPrice(u.ask)}</td>
              <td className="inv-td-num"><OhPrice u={u} /></td>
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
