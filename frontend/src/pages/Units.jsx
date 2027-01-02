import { Fragment, lazy, Suspense, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/client.js';
import ReadOnly from '../components/ReadOnly.jsx';
import UnitDropdown from '../components/units/UnitDropdown.jsx';
import { statusColor } from '../components/units/bits.jsx';
import { microMarkets } from '../components/units/unitFilters.js';
import { useAuth } from '../contexts/AuthContext.jsx';
import { CITIES, formatDateShort, formatPrice } from '../utils/format.js';
import useGet from '../utils/useGet.js';
import { toast } from '../utils/toast.js';
import '../leads.css';
import '../closure.css';

const AddSociety = lazy(() => import('../components/units/EditProperty.jsx').then((m) => ({ default: m.AddSociety })));

// The Closure dashboard (was the Supply Tracker), after the Supply OS prototype's Closure dashboard: stage cards, the stage's boxes,
// one filter panel and a sortable list that opens a flat's lead tabs. Visits (scheduled, completed, approved, cancelled) live on the
// Visits page, so their statuses aren't here. The server filters (api/units.py _filter); each box is a set of the Forms statuses.
const DROPPED = ['Dead - Legal', 'Dead - Not Interested', 'Dead - Sold', 'Duplicacy', 'OH Rejected', 'Seller Rejected'];
const TABS = [
  { k: 'offer', l: 'Offer', icon: 'note', d: 'Follow up with the seller after the visit and agree the offer', boxes: [
    { k: 'followup', l: 'Followup', s: ['Followup'] },
    { k: 'future', l: 'Future prospect', s: ['Future Prospect'] },
    { k: 'dropped', l: 'Dropped', s: DROPPED, out: true },
  ] },
  { k: 'meeting', l: 'Closure meeting', icon: 'calendar', d: 'Negotiate the final offer with the seller', boxes: [
    { k: 'negotiation', l: 'Negotiation', s: ['Negotiation'] },
  ] },
  { k: 'token', l: 'Token', icon: 'check', d: 'POC raises the token request, the approver approves, then it is transferred', boxes: [
    { k: 'requested', l: 'Token requested', s: ['Token Requested'], t: ['pending', 'none'] },
    { k: 'approved', l: 'Token approved', s: ['Token Requested'], t: ['approved'] },
    { k: 'rejected', l: 'Token rejected', s: ['Token Requested'], t: ['not_approved'], out: true },
    { k: 'transferred', l: 'Token transferred', s: ['Token Transferred'] },
    { k: 'cancelled', l: 'Cancelled post token', s: ['Cancelled Post Token'], out: true },
  ] },
  { k: 'onb', l: 'Onboarding', icon: 'home', d: 'AMA → key handover → listed', boxes: [
    { k: 'ama_req', l: 'AMA requested', s: ['AMA Req'] },
    { k: 'ama', l: 'AMA signed', s: ['AMA Signed'] },
    { k: 'keys', l: 'Key handover', s: ['Key Handover'] },
    { k: 'listed', l: 'Listed', s: ['Listed'] },
  ] },
];
const DATES = [['', 'All'], ['today', 'Today'], ['yesterday', 'Yesterday'], ['week', 'This week'], ['month', 'This month'], ['custom', 'Custom']];
const FOLLOW = [['', 'All followup'], ['past_due', 'Past due'], ['today', 'Today'], ['tomorrow', 'Tomorrow'], ['week', 'Within 7 days'], ['future', 'Future (>7 days)'], ['none', '(No followup date)']];
const FILTERS = ['q', 'city', 'mm', 'poc', 'source', 'affordable', 'negfloor', 'followup', 'date', 'from', 'to', 'starred'];
const LINKED = ['status', 'only', 'token', 'age', 'var_max', 'var_min', 'conflict', 'priority_request', 'pending_followup', 'society', 'bhk', 'tier', 'oh_price', 'price_min', 'price_max'];
const ONLY = { due: 'Followups due today', overdue: 'Followups overdue', visits: 'Visits to complete', partial: 'Tower or unit missing' };
const NEG = new Set(['top', 'ground', '13']);
const ICON = { note: 'M5 4h14v16H5zM8 9h8M8 13h8M8 17h5', calendar: 'M4 6h16v15H4zM4 10h16M8 3v4M16 3v4', check: 'M5 12l5 5 9-10', home: 'M3 11l9-7 9 7M5 10v10h14V10',
  arrow: 'M9 18l6-6-6-6' };
const Ic = ({ n, s = 18 }) => <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICON[n]} /></svg>;
const tierKey = (t) => String(t).slice(-1);
const fd = (iso) => (iso ? formatDateShort(iso).slice(0, 6) : '—');
const lakhs = (v) => { const n = parseFloat(String(v ?? '').replace(/,/g, '')); return Number.isFinite(n) && n > 0 ? (n < 1e4 ? n * 1e5 : n) : null; };   // the Tracker's offer: lakhs as text
const dayDiff = (iso) => Math.round((new Date(`${String(iso).slice(0, 10)}T00:00:00Z`) - new Date(`${new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })}T00:00:00Z`)) / 864e5);

// What a box (or the whole tab, box 'all') asks the server for: its statuses, and Token Requested's buckets.
function boxQuery(tab, box) {
  const b = tab.boxes.find((x) => x.k === box);
  if (b) return { status: b.s.join('|'), token: b.t ? b.t.join('|') : '' };
  return { status: [...new Set(tab.boxes.flatMap((x) => x.s))].join('|'), token: '' };
}
const boxCount = (b, data) => (data ? (b.t ? b.t.reduce((n, k) => n + (data.token?.[k] || 0), 0) : b.s.reduce((n, s) => n + (data.statuses[s] || 0), 0)) : null);

export default function Units() {
  const [params, setParams] = useSearchParams();
  const set = (patch) => setParams((prev) => {
    const n = new URLSearchParams(prev);
    if (!('page' in patch)) n.delete('page');
    Object.entries(patch).forEach(([k, v]) => (v ? n.set(k, v) : n.delete(k)));
    return n;
  }, { replace: true });
  const get = (k) => params.get(k) || '';
  const { user } = useAuth();
  const admin = user.role === 'admin';
  // A link from Home or Performance carries the old list's filters (status / only …): it opens as that list, outside the stage cards.
  const linked = !get('tab') && LINKED.some((k) => get(k));
  const tab = TABS.find((t) => t.k === get('tab')) || TABS[0];
  const box = tab.boxes.some((b) => b.k === get('box')) ? get('box') : 'all';
  const [typed, setTyped] = useState(get('q'));
  useEffect(() => { setTyped(get('q')); }, [get('q')]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setTimeout(() => typed.trim() !== get('q') && set({ q: typed.trim() }), 300); return () => clearTimeout(t); }, [typed]); // eslint-disable-line react-hooks/exhaustive-deps

  const query = new URLSearchParams([...params].filter(([k]) => !['tab', 'box'].includes(k)));
  if (!linked) Object.entries(boxQuery(tab, box)).forEach(([k, v]) => (v ? query.set(k, v) : query.delete(k)));
  if (!query.get('sort')) query.set('sort', 'date_added:desc');
  const { data, error, reload } = useGet(`/api/units?${query}`);
  const { data: opts } = useGet('/api/units/options', true);
  const [open, setOpen] = useState(null);
  const [slot, setSlot] = useState(null);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [bulkDate, setBulkDate] = useState(null);    // null = closed; '' = picking
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);

  const filtered = FILTERS.some((k) => get(k)) || box !== 'all' || linked;
  const active = FILTERS.filter((k) => get(k) && !['from', 'to'].includes(k)).length;
  const clear = () => { setTyped(''); set(Object.fromEntries([...FILTERS, ...LINKED].map((k) => [k, '']))); };
  const mms = opts ? microMarkets(opts, get('city')) : [];

  async function exportCsv() {
    setBusy(true);
    try {
      const url = URL.createObjectURL(await api.download(`/api/units/export.csv?${query}`));
      const a = document.createElement('a');
      a.href = url; a.download = `closure-dashboard-${new Date().toISOString().slice(0, 10)}.csv`; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { toast(e.data?.error || e.message, 'error'); } finally { setBusy(false); }
  }

  // Admins, while a filter is on: one follow-up date on every listed flat, 50 a time (the Tracker's bulk follow-up).
  async function applyBulk() {
    const q = new URLSearchParams(query);
    const rows = [];
    setBusy(true);
    try {
      for (let page = 1, pages = 1; page <= pages; page += 1) {
        q.set('page', page);
        const r = await api.get(`/api/units?${q}`);
        pages = r.pages; rows.push(...r.items);
      }
      if (!rows.length) { toast('No properties match the current filters', 'error'); return; }
      const when = formatDateShort(bulkDate);
      const had = rows.filter((r) => r.tk.followup).length;
      if (!window.confirm(`Are you sure you want to set the Followup Date of ${rows.length} lead(s) to ${when}?${had ? `\n\n⚠️ This overwrites the current followup date on ${had} of these leads.` : ''}`)) return;
      let done = 0, skipped = 0;
      try {
        for (let i = 0; i < rows.length; i += 50) {
          const r = await api.post('/api/followups/bulk', { refs: rows.slice(i, i + 50).map((x) => x.id), date: bulkDate }, { toast: false });
          done += r.updated.length; skipped += r.skipped.length;
        }
      } catch (e) {
        toast(`Update failed: ${e.data?.error || e.message}. ${done} of ${rows.length} leads were updated before the error; the rest are unchanged. Re-apply the filter and try again for the remaining leads.`, 'error');
        return;
      } finally { reload(); }
      toast(`✅ Followup date set to ${when} for ${done} lead(s)${skipped ? `, ${skipped} skipped` : ''}`);
      setBulkDate(null);
    } catch (e) { toast(e.data?.error || e.message, 'error'); } finally { setBusy(false); }
  }

  const star = async (u) => {
    try { await api.put(`/api/tracker/${encodeURIComponent(u.id)}/is_high_priority`, { value: !u.tk.starred }, { toast: u.tk.starred ? 'Priority removed' : 'Marked priority' }); reload(); } catch { /* the client showed it */ }
  };
  const [sk, sd] = query.get('sort').split(':');
  const sortBy = (k) => set({ sort: `${k}:${sk === k ? (sd === 'desc' ? 'asc' : 'desc') : (['date_added', 'ask', 'oh_price', 'offer_price', 'starred'].includes(k) ? 'desc' : 'asc')}` });
  const Th = ({ k, children, num }) => (
    <th className={`cd-srt ${num ? 'num' : ''}`} aria-sort={sk === k ? (sd === 'desc' ? 'descending' : 'ascending') : 'none'}>
      <button type="button" onClick={() => sortBy(k)}>{children}<i>{sk === k ? (sd === 'desc' ? '▼' : '▲') : '⇅'}</i></button>
    </th>
  );
  const empty = user.role !== 'admin' && data?.visible === 0 ? 'No records visible to you: you are not assigned to any properties yet.' : 'No deals match these filters';

  return (
    <div className="ld-page cd-page">
      {slot && admin && createPortal(
        <>
          {filtered && (bulkDate === null
            ? <button type="button" className="btn-ghost" onClick={() => setBulkDate('')}>Set Followup</button>
            : (
              <>
                <input type="date" aria-label="Followup Date for the listed leads" value={bulkDate} onChange={(e) => setBulkDate(e.target.value)} />
                <button type="button" className="btn-primary" disabled={busy || !bulkDate} onClick={applyBulk}>Set Followup</button>
                <button type="button" className="btn-link" onClick={() => setBulkDate(null)}>Cancel</button>
              </>
            ))}
          <ReadOnly page="units"><button type="button" className="btn-ghost" onClick={() => setAdding(true)}>+ Society</button></ReadOnly>
        </>, slot)}
      {adding && <Suspense fallback={null}><AddSociety onClose={() => setAdding(false)} /></Suspense>}

      <div className="cd-vhead">
        <p className="ld-sub">Offer → closure meeting → token → onboarding</p>
        {admin && <button type="button" className="cd-btn" onClick={exportCsv} disabled={busy}><Ic n="arrow" s={15} /> {busy ? 'Working…' : 'Export CSV'}</button>}
      </div>

      <div className="cd-tabs" role="tablist" aria-label="Closure stage">
        {TABS.map((t) => {
          const n = data && !linked ? t.boxes.filter((b) => !b.out).reduce((s, b) => s + boxCount(b, data), 0) : null;
          return (
            <button key={t.k} type="button" role="tab" aria-selected={!linked && t.k === tab.k} onClick={() => { setOpen(null); set({ tab: t.k === 'offer' ? '' : t.k, box: '', starred: '', ...Object.fromEntries(LINKED.map((k) => [k, ''])) }); }}>
              <Ic n={t.icon} /><span><b>{t.l}</b><small title={t.d}>{t.d}</small></span><i>{n ?? ''}</i>
            </button>
          );
        })}
      </div>

      {linked ? (
        <div className="cd-linked">
          <span>Showing the list a link opened{get('only') && ONLY[get('only')] ? `: ${ONLY[get('only')]}` : ''}, across every stage.</span>
          <button type="button" className="btn-link" onClick={() => set(Object.fromEntries(LINKED.map((k) => [k, ''])))}>Back to the stage cards</button>
        </div>
      ) : (
        <div className="ld-stages cd-stages" role="group" aria-label="Stage">
          <button type="button" aria-pressed={box === 'all'} className="ld-st ld-st-all" onClick={() => set({ box: '' })}>
            <b>{data ? tab.boxes.reduce((s, b) => s + boxCount(b, data), 0) : '…'}</b><span>All</span>
          </button>
          {tab.boxes.map((b) => (
            <button key={b.k} type="button" aria-pressed={box === b.k} className="ld-st" style={{ '--c': b.out ? 'var(--ld-x)' : statusColor(b.s[0]) }} onClick={() => set({ box: box === b.k ? '' : b.k })}>
              <b>{boxCount(b, data) ?? '…'}</b><span>{b.l}</span>
            </button>
          ))}
        </div>
      )}

      <div className="ld-filters cd-filters" role="search" aria-label="Filters">
        <div className="ld-frow">
          <span className="cd-lbl">Date added</span>
          <div className="cd-seg" role="group" aria-label="Date added">
            {DATES.map(([k, l]) => <button key={k || 'all'} type="button" aria-pressed={get('date') === k} onClick={() => set({ date: k, ...(k !== 'custom' && { from: '', to: '' }) })}>{l}</button>)}
          </div>
          {get('date') === 'custom' && (
            <span className="ld-range"><input type="date" value={get('from')} onChange={(e) => set({ from: e.target.value })} aria-label="From date" /><span>to</span>
              <input type="date" value={get('to')} onChange={(e) => set({ to: e.target.value })} aria-label="To date" /></span>
          )}
        </div>
        <div className="ld-frow">
          <input className="ld-search" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Search any lead, e.g. OHGD1709 or seller name" aria-label="Search leads" />
          <select value={get('city')} onChange={(e) => set({ city: e.target.value, mm: '' })} aria-label="City"><option value="">All cities</option>{CITIES.map((c) => <option key={c}>{c}</option>)}</select>
          <select value={get('mm').includes('|') ? '' : get('mm')} onChange={(e) => set({ mm: e.target.value })} aria-label="Micromarket">
            <option value="">All micromarkets</option><option value="_blank_">(Blank)</option>{mms.map((m) => <option key={m}>{m}</option>)}
          </select>
          {!linked && (
            <select value={get('starred') ? 'star' : box === 'all' ? '' : box} aria-label="Status"
              onChange={(e) => set(e.target.value === 'star' ? { starred: '1', box: '' } : { starred: '', box: e.target.value })}>
              <option value="">All status</option><option value="star">★ Marked priority</option>
              {tab.boxes.map((b) => <option key={b.k} value={b.k}>{b.l}</option>)}
            </select>
          )}
          <select value={get('poc').includes('|') ? '' : get('poc')} onChange={(e) => set({ poc: e.target.value })} aria-label="POC">
            <option value="">All POC</option><option value="_blank_">(No POC)</option>{(opts?.pocs || []).map((p) => <option key={p}>{p}</option>)}
          </select>
          <select value={get('source')} onChange={(e) => set({ source: e.target.value })} aria-label="Source"><option value="">All sources</option><option>CP</option><option>Direct</option></select>
          <select value={get('affordable')} onChange={(e) => set({ affordable: e.target.value })} aria-label="Affordable">
            <option value="">Affordable: Yes, No</option><option value="Yes">Affordable: Yes</option><option value="No">Affordable: No</option>
          </select>
          <label className="cd-tog" title="Hides top, ground and 13th floors"><input type="checkbox" checked={get('negfloor') === 'hide'} onChange={(e) => set({ negfloor: e.target.checked ? 'hide' : '' })} /> Hide −ve value floors</label>
          <select value={get('followup').includes('|') ? '' : get('followup')} onChange={(e) => set({ followup: e.target.value })} aria-label="Followup">{FOLLOW.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {(active > 0 || linked) && <button type="button" className="btn-link" onClick={clear}>Clear {active > 0 ? `${active} filter${active > 1 ? 's' : ''}` : 'filters'}</button>}
        </div>
      </div>

      {error && <div className="ld-error">{error}</div>}
      <div className="ld-note">{data ? `Showing ${data.items.length ? (data.page - 1) * data.page_size + 1 : 0}–${(data.page - 1) * data.page_size + data.items.length} of ${data.total.toLocaleString('en-IN')}` : 'Loading…'}</div>
      <div className="ld-tw">
        <table className="ld-table cd-table">
          <colgroup><col className="c-star" /><col className="c-id" /><col className="c-added" /><col className="c-soc" /><col className="c-cfg" /><col className="c-price" />
            <col className="c-offer" /><col className="c-stage" /><col className="c-fu" /><col className="c-poc" /><col className="c-seller" /></colgroup>
          <thead><tr>
            <Th k="starred">★</Th><Th k="id">OH ID · Source</Th><Th k="date_added">Added</Th><Th k="society">Society</Th><Th k="area">Config</Th>
            <Th k="ask" num>Asking · OH</Th><Th k="offer_price" num>Offer</Th><Th k="status">Stage</Th><Th k="follow_up">Follow-up</Th><Th k="poc">POC</Th><Th k="seller">Seller</Th>
          </tr></thead>
          <tbody>
            {data?.items.map((u) => {
              const t = u.tk || {}, o = open === u.id;
              const offer = lakhs(t.offer_price), gap = offer && u.ask ? ((u.ask - offer) / u.ask) * 100 : null;
              const neg = NEG.has(String(t.floor || '').trim().toLowerCase());
              const fu = t.followup && dayDiff(t.followup);
              // Token Requested shows where its approval is (the Token tab's boxes); the Forms status stays in the tooltip
              const [chip, sub] = u.status === 'Token Requested'
                ? ({ approved: ['Token approved', ''], not_approved: ['Token rejected', ''], pending: ['Token requested', 'Awaiting approval'] }[t.token] || ['Token requested', 'Not sent for approval'])
                : [u.status || '—', ''];
              const out = DROPPED.includes(u.status) || u.status === 'Cancelled Post Token' || t.token === 'not_approved';
              return (
                <Fragment key={u.id}>
                  <tr className={o ? 'ld-open' : ''} aria-expanded={o} onClick={(e) => { if (!e.target.closest('a,button')) setOpen(o ? null : u.id); }}>
                    <td><button type="button" className={`cd-star ${t.starred ? 'on' : ''}`} aria-pressed={!!t.starred} aria-label={`Mark ${u.id} as priority`} onClick={() => star(u)}>{t.starred ? '★' : '☆'}</button></td>
                    <td><div className="ld-id"><span className="ld-chev">{o ? '▾' : '▸'}</span><b title={u.id}>{u.id}</b></div>
                      <div className="ld-sub2"><span className={`ld-src ld-src-${t.channel === 'CP' ? 'cp' : 'dir'}`}>{t.channel || '—'}</span>{t.cp_name && <span title={t.cp_name}> {t.cp_name}</span>}</div></td>
                    <td>{fd(t.date_added)}</td>
                    <td><div className="ld-soc"><Link to={`/units/${encodeURIComponent(u.id)}`} title={u.society}>{u.society || '—'}</Link>{u.tier && <span className={`ld-tier ld-tier-${tierKey(u.tier)}`}>Tier {tierKey(u.tier)}</span>}</div>
                      <div className="ld-sub2">{[u.city, u.micro_market, u.partial ? 'Unit not known' : `${u.tower}-${u.unit}`].filter(Boolean).join(' · ')}</div></td>
                    <td>{u.bhk ? `${u.bhk} BHK` : '—'}<div className="ld-sub2">{[u.area && `${u.area} sqft`, t.floor && `Fl ${t.floor}`].filter(Boolean).join(' · ') || '—'}{neg && <span className="cd-neg" title="Negative-value floor"> −ve</span>}</div></td>
                    <td className="num"><b>{formatPrice(u.ask)}</b>{u.affordable && <span className="ld-note"> aff.</span>}<div className="ld-sub2">OH {u.oh_price ? formatPrice(u.oh_price) : u.oh_check ? 'check price' : '—'}</div></td>
                    <td className="num"><b>{offer ? formatPrice(offer) : t.offer_price || '—'}</b>
                      {gap != null && <div className={`ld-sub2 ${gap > 8 || gap < 0 ? 'ld-dn' : ''}`} title="Offer vs asking">{gap >= 0 ? `−${gap.toFixed(1)}%` : `+${(-gap).toFixed(1)}%`}</div>}</td>
                    <td className="ld-wrap"><span className="ld-chip" title={u.status || ''} style={{ '--c': out ? 'var(--ld-x)' : statusColor(u.status) }}>{chip}</span>
                      {sub && <div className="ld-sub2">{sub}</div>}</td>
                    <td className={fu < 0 ? 'ld-dn' : ''}>{t.followup ? fd(t.followup) : '—'}{fu < 0 && <div className="ld-sub2 ld-dn">Past due</div>}</td>
                    <td title={t.poc || ''}>{t.poc || '—'}</td>
                    <td title={t.seller || ''}>{t.seller || '—'}</td>
                  </tr>
                  {o && <tr className="ld-exp"><td colSpan={11}><div className="cd-xp"><UnitDropdown id={u.id} onChange={reload} /></div></td></tr>}
                </Fragment>
              );
            })}
            {data && !data.items.length && <tr><td colSpan={11} className="ld-empty">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      {data?.pages > 1 && (
        <div className="ld-pager">
          <button type="button" className="btn-ghost" disabled={data.page <= 1} onClick={() => set({ page: String(data.page - 1) })}>← Previous</button>
          <span>Page {data.page} of {data.pages}</span>
          <button type="button" className="btn-ghost" disabled={data.page >= data.pages} onClick={() => set({ page: String(data.page + 1) })}>Next →</button>
        </div>
      )}
    </div>
  );
}
