import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { api } from '../api/client.js';
import PageState from '../components/PageState.jsx';
import ReadOnly from '../components/ReadOnly.jsx';
import SlideTabs from '../components/SlideTabs.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import Pager from '../components/units/Pager.jsx';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import { STAGE_COLOR } from '../components/units/bits.jsx';
import { formatDateShort, formatPrice } from '../utils/format.js';
import useGet from '../utils/useGet.js';

const WHY = { phone: 'Same seller phone', tower: 'Tower spelling', unit: 'Unit typo', no_tower: 'Tower missing' };
const name = (f) => (f.tower || f.unit ? `${f.tower || '?'}-${f.unit || '?'}` : 'Unit not known');
const source = (f) => [...f.channels, f.cp_count ? `CP${f.cp_count > 1 ? ` ×${f.cp_count}` : ''}` : null].filter(Boolean).join(', ');
const key = (m) => `${m.older.id}|${m.newer.id}`;

// [label, value for display, differs?(a, b)]. Only facts about the flat itself are marked when they differ.
const same = (f) => (a, b) => !a[f] || !b[f] || String(a[f]).trim().toLowerCase() === String(b[f]).trim().toLowerCase();
const FIELDS = [
  ['Tower', (f) => f.tower, same('tower')], ['Unit', (f) => f.unit, same('unit')], ['Floor', (f) => f.floor, same('floor')],
  ['BHK', (f) => f.bhk, same('bhk')], ['Area', (f) => f.area && `${Math.round(f.area).toLocaleString('en-IN')} sqft`, (a, b) => !a.area || !b.area || Math.abs(a.area - b.area) < 1],
  ['Ask', (f) => f.ask && formatPrice(f.ask), same('ask')], ['Seller', (f) => f.seller, same('seller')], ['Phone', (f) => f.phone, same('phone')],
  ['Stage', (f) => [f.stage, f.detail].filter(Boolean).join(' · ')], ['POC', (f) => f.owner], ['Source', source], ['First CP', (f) => f.cp_code], ['Added', (f) => formatDateShort(f.opened_at)],
];

function Compare({ m, canSave, onDone }) {
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setRemember(true); }, [m]);
  async function decide(verdict) {
    setBusy(true);
    try {
      await api.post('/api/matches/decide', { a: m.older.id, b: m.newer.id, verdict, remember }, { toast: verdict === 'same' ? 'Merged into one flat' : 'Kept as two flats' });
    } catch { /* the client has already shown the error */ } finally { setBusy(false); onDone(); }
  }
  return (
    <div className="card-block mr-panel">
      <h3>{m.society}</h3>
      <table className="data-table un-strict mr-compare">
        <thead><tr><th aria-label="Field" /><th><SlideText><Link className="inv-link" to={`/units/${m.older.id}`}>{m.older.id}</Link></SlideText></th><th><SlideText><Link className="inv-link" to={`/units/${m.newer.id}`}>{m.newer.id}</Link></SlideText></th></tr></thead>
        <tbody>
          {FIELDS.map(([label, show, alike]) => (
            <tr key={label} className={alike && !alike(m.older, m.newer) ? 'mr-differs' : ''}>
              <td>{label}</td><td><SlideText>{show(m.older) || '—'}</SlideText></td><td><SlideText>{show(m.newer) || '—'}</SlideText></td>
            </tr>
          ))}
        </tbody>
      </table>
      <ReadOnly page="match_review">
        {m.alias && (
          <label className="mr-remember"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Always read tower “{m.alias.from}” as “{m.alias.to}” in this society</label>
        )}
        <div className="modal-actions mr-actions">
          <button type="button" className="btn-primary" disabled={busy || !canSave} onClick={() => decide('same')}>Same flat</button>
          <button type="button" className="btn-ghost" disabled={busy || !canSave} onClick={() => decide('different')}>Different flats</button>
        </div>
      </ReadOnly>
    </div>
  );
}

const COLS = [['Society', null], ['Older record', 168], ['Newer record', 168], ['Why', 140], ['Match', 78]];

function Side({ f }) {
  return (
    <>
      <SlideText><strong>{name(f)}</strong></SlideText>
      <SlideText className="un-sub"><span className="stage-dot" style={{ background: STAGE_COLOR[f.stage] }} />{f.stage} · {source(f)}</SlideText>
    </>
  );
}

function Waiting({ params, set }) {
  const q = new URLSearchParams(['city', 'q', 'why', 'page'].map((k) => [k, params.get(k) || '']).filter(([, v]) => v));
  const { data, error, reload } = useGet(`/api/matches?${q}`);
  const [picked, setPicked] = useState(null);
  if (!data || error) return <PageState error={error} label="Looking for matches" />;
  const why = (params.get('why') || '').split('|').filter(Boolean);
  const at = Math.max(0, data.items.findIndex((m) => key(m) === picked));
  const current = data.items[at];
  // After an answer the pair leaves the list, so move to the one that followed it.
  const done = () => { setPicked(data.items[at + 1] ? key(data.items[at + 1]) : null); reload(); };
  const box = (k, label, n, on, onClick) => (
    <button key={k} type="button" aria-pressed={on} className={on ? 'count-pill count-pill-active' : 'count-pill'} onClick={onClick} {...slideOnHover}>
      <div className="num">{n.toLocaleString('en-IN')}</div><SlideText passive className="lbl">{label.toUpperCase()}</SlideText>
    </button>
  );
  return (
    <>
      <div className="stage-counts un-boxes">
        <div className="stage-pills">
          {box('all', 'ALL', data.waiting, !why.length, () => set({ why: '' }))}
          {data.boxes.map((b) => box(b.why, WHY[b.why], b.count, why.includes(b.why), () => set({ why: (why.includes(b.why) ? why.filter((x) => x !== b.why) : [...why, b.why]).join('|') })))}
        </div>
      </div>
      {!data.can_save && <div className="banner">View only: create the supplycrm_match_decisions table to save answers.</div>}
      <Pager data={data} set={set} />
      {!current ? <div className="card-block"><div className="empty-state">Nothing waiting for review.</div></div> : (
        <div className="un-cols mr-cols">
          <div className="inv-table-wrap">
            <table className="inv-table un-table mr-table">
              <colgroup>{COLS.map(([l, w]) => <col key={l} style={w ? { width: w } : undefined} />)}</colgroup>
              <thead><tr>{COLS.map(([l]) => <th key={l} className="inv-th">{l}</th>)}</tr></thead>
              <tbody>
                {data.items.map((m, i) => (
                  <tr key={key(m)} className={`inv-row ${i === at ? 'inv-row-selected' : ''}`} aria-selected={i === at} tabIndex={0}
                    onClick={() => setPicked(key(m))} onKeyDown={(e) => { if (e.key === 'Enter') setPicked(key(m)); }}>
                    <td><SlideText className="inv-td-society">{m.society}</SlideText><SlideText className="un-sub">{[m.city, m.newer.bhk && `${m.newer.bhk} BHK`].filter(Boolean).join(' · ')}</SlideText></td>
                    <td><Side f={m.older} /></td><td><Side f={m.newer} /></td>
                    <td><SlideText>{WHY[m.why]}</SlideText></td>
                    <td><span className={`city-chip ${m.strength === 'strong' ? 'mr-strong' : ''}`}>{m.strength === 'strong' ? 'Strong' : 'Likely'}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Compare m={current} canSave={data.can_save} onDone={done} />
        </div>
      )}
    </>
  );
}

const DONE_COLS = [['Society', null], ['Records', 250], ['Answer', 130], ['Tower spelling', 170], ['By', 180], ['When', 120], ['', 90]];

function Decided({ params, set }) {
  const { data, error, reload } = useGet(`/api/matches/decided?page=${params.get('page') || 1}`);
  const [busy, setBusy] = useState(0);
  if (!data || error) return <PageState error={error} label="Loading answers" />;
  async function undo(id) {
    setBusy(id);
    try { await api.post(`/api/matches/decided/${id}/undo`, {}, { toast: 'Undone' }); } catch { /* already shown */ } finally { setBusy(0); reload(); }
  }
  if (!data.items.length) return <div className="card-block"><div className="empty-state">Nothing decided yet.</div></div>;
  return (
    <>
      <Pager data={data} set={set} />
      <div className="inv-table-wrap">
        <table className="inv-table un-table">
          <colgroup>{DONE_COLS.map(([l, w]) => <col key={l} style={w ? { width: w } : undefined} />)}</colgroup>
          <thead><tr>{DONE_COLS.map(([l]) => <th key={l} className="inv-th">{l}</th>)}</tr></thead>
          <tbody>
            {data.items.map((d) => (
              <tr key={d.id} className="mr-done">
                <td><SlideText className="inv-td-society">{d.snapshot.society}</SlideText><SlideText className="un-sub">{d.snapshot.city} · {WHY[d.snapshot.why]}</SlideText></td>
                <td>{['older', 'newer'].map((k) => <SlideText key={k} className={k === 'newer' ? 'un-sub' : ''}><Link className="inv-link" to={`/units/${d.snapshot[k].id}`}>{d.snapshot[k].id}</Link> · {name(d.snapshot[k])}</SlideText>)}</td>
                <td>{d.verdict === 'same' ? 'Same flat' : 'Different flats'}</td>
                <td><SlideText>{d.alias ? `“${d.alias.from}” = “${d.alias.to}”` : '—'}</SlideText></td>
                <td><SlideText>{d.decided_by.split('@')[0]}</SlideText></td>
                <td>{formatDateShort(d.decided_at)}</td>
                <td>{d.undone_at ? <span className="muted">Undone</span> : <ReadOnly page="match_review"><button type="button" className="btn-ghost btn-xs" disabled={busy === d.id} onClick={() => undo(d.id)}>Undo</button></ReadOnly>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function MatchReview() {
  const [params, set] = useFilters();
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);
  const decided = params.get('view') === 'decided';
  return (
    <>
      {slot && createPortal(
        <SlideTabs className="view-toggle">
          <button type="button" className={decided ? '' : 'on'} onClick={() => set({ view: '' })}>Waiting</button>
          <button type="button" className={decided ? 'on' : ''} onClick={() => set({ view: 'decided' })}>Decided</button>
        </SlideTabs>, slot)}
      {decided ? <Decided params={params} set={set} /> : (
        <>
          <Toolbar params={params} set={set} placeholder="Search society, unit, ID, phone, CP code" />
          <Waiting params={params} set={set} />
        </>
      )}
    </>
  );
}
