import { Link, useNavigate } from 'react-router-dom';
import PageState from '../components/PageState.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import Pager from '../components/units/Pager.jsx';
import SortHead from '../components/units/SortHead.jsx';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import { STAGE_DOT_COLOR as DOT, formatDateShort } from '../utils/format.js';
import useGet from '../utils/useGet.js';

export const PARTNER_STATUS = {
  active: ['Active 30d', DOT.qualified], slowing: ['Quiet 31-90d', DOT.follow_up],
  quiet: ['Quiet 90d', DOT.rejected], never: ['Never', DOT.cancelled_post_token],
};
const FILTERS = {
  optionsUrl: '/api/partners/options',
  fields: [
    { type: 'pick', key: 'rm', label: 'RM', options: 'rms', placeholder: 'Pick RMs…' },
    { type: 'pills', key: 'no_rm', label: 'RM missing', options: [['1', 'No active RM']] },
    { type: 'pills', key: 'call', label: 'Last call', options: [['recent', 'In the last 30 days'], ['not_recent', 'Not in 30 days'], ['never', 'Never']] },
    { type: 'pills', key: 'has', label: 'Has', many: true, options: [['in_play', 'Flats in play'], ['visits', 'A visit done'], ['tokens', 'A token'], ['won', 'A signed AMA']] },
    { type: 'pills', key: 'kyc', label: 'KYC', options: [['1', 'Approved']] },
  ],
};
const COLS = [['name', 'Partner', null], ['rm', 'RM', 120], ['subs', 'Submitted', 108, true, 'desc'], ['dups', 'Repeats', 92, true, 'desc'], ['in_play', 'In play', 86, true, 'desc'],
  ['visits', 'Visits', 80, true, 'desc'], ['tokens', 'Tokens', 88, true, 'desc'], ['won', 'Won', 72, true, 'desc'], ['last_sub', 'Last sent', 116, false, 'desc'], ['last_call', 'Last call', 126, false, 'desc']];
const num = (n) => (n ? n.toLocaleString('en-IN') : '—');

export default function Partners() {
  const [params, set] = useFilters();
  const nav = useNavigate();
  const { data, error } = useGet(`/api/partners?${params}`);
  if (!data || error) return <PageState error={error} label="Loading partners" />;
  const picked = (params.get('status') || '').split('|').filter(Boolean);
  const box = (key, label, n, on, onClick, color) => (
    <button key={key} type="button" aria-pressed={on} className={on ? 'count-pill count-pill-active' : 'count-pill'} onClick={onClick} {...slideOnHover}>
      <div className="num" style={{ color }}>{n.toLocaleString('en-IN')}</div><SlideText passive className="lbl">{label.toUpperCase()}</SlideText>
    </button>
  );
  return (
    <>
      <Toolbar params={params} set={set} filters={FILTERS} placeholder="Search partner, company, CP code, phone, RM" />
      <div className="stage-counts un-boxes">
        <div className="stage-pills">
          {box('all', 'All', data.submitted, !picked.length, () => set({ status: '' }))}
          {data.boxes.map((b) => box(b.status, PARTNER_STATUS[b.status][0], b.count, picked.includes(b.status),
            () => set({ status: (picked.includes(b.status) ? picked.filter((x) => x !== b.status) : [...picked, b.status]).join('|') }), PARTNER_STATUS[b.status][1]))}
        </div>
      </div>
      <Pager data={data} set={set} />
      {!data.items.length ? <div className="card-block"><div className="empty-state">No partners match these filters.</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table">
            <SortHead cols={COLS} sort={params.get('sort')} fallback="last_sub:desc" onSort={(sort) => set({ sort })} />
            <tbody>
              {data.items.map((p) => (
                <tr key={p.code} className="inv-row" onClick={(e) => { if (!e.target.closest('a')) nav(`/partners/${p.code}`); }}>
                  <td>
                    <SlideText><Link className="inv-td-society" to={`/partners/${p.code}`}>{p.name || p.code}</Link></SlideText>
                    <SlideText className="un-sub">{[p.code, p.city, p.company].filter(Boolean).join(' · ')}</SlideText>
                  </td>
                  <td className={p.rm ? '' : 'inv-td-muted'}><SlideText>{p.rm || 'No active RM'}</SlideText></td>
                  <td className="inv-td-num">{num(p.subs)}{p.subs_30d > 0 && <span className="un-sub pt-sub">{p.subs_30d} in 30d</span>}</td>
                  <td className="inv-td-num">{p.subs ? `${Math.round((p.dups / p.subs) * 100)}%` : '—'}</td>
                  <td className="inv-td-num">{num(p.in_play)}</td><td className="inv-td-num">{num(p.visits)}</td><td className="inv-td-num">{num(p.tokens)}</td>
                  <td className="inv-td-num"><strong>{num(p.won)}</strong></td>
                  <td><SlideText><span className="stage-dot" style={{ background: PARTNER_STATUS[p.status][1] }} />{p.last_sub ? formatDateShort(p.last_sub) : 'Never'}</SlideText></td>
                  <td><SlideText>{p.last_call ? formatDateShort(p.last_call) : 'Never'}</SlideText>{p.calls_30d > 0 && <SlideText className="un-sub">{p.calls_30d} in 30d</SlideText>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
