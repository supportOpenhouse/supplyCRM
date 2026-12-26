import { Fragment, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import { TableLoader } from '../components/TruckLoader.jsx';
import { toast } from '../utils/toast.js';
import RecordingPlayer from '../components/RecordingPlayer.jsx';
import CardDetailModal from '../components/CardDetailModal.jsx';
import { useAuth } from '../contexts/AuthContext.jsx';
import { IconClose, IconReload, IconSearch } from '../components/icons.jsx';
import { formatCallTime, formatPrice } from '../utils/format.js';
import { useModalExit } from '../utils/useModalExit.js';

/* AI Calls (admin) — leads from AI voice calls (Bolna), pushed to
   POST /api/ai-calls/ingest. Same table/filter look as the Bonvoice Call Log.
   "Add as lead" turns a call into a real inventory lead for the RMs (single or
   bulk): auto-assigned by society unless an RM is picked, the AI's summary becomes
   the lead's first note, and a number that's already a live lead is skipped. */

const PAGE = 50;
const CONVERT_STAGES = [['qualified', 'Qualified'], ['active', 'Active'], ['lead', 'Lead']];
const pretty = (s) => (s ? String(s).replace(/_/g, ' ') : '');

function StagePill({ stage }) {
  if (!stage) return null;
  return <span className={`ai-stage ai-stage-${stage}`}>{stage}</span>;
}

export default function AiCalls() {
  const { user } = useAuth();
  // Filters. Status defaults to "Not added" — the working queue.
  const [q, setQ] = useState('');
  const [leadStage, setLeadStage] = useState('');
  const [tag, setTag] = useState('');
  const [outcome, setOutcome] = useState('');
  const [campaign, setCampaign] = useState('');
  const [status, setStatus] = useState('new');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [page, setPage] = useState(0);

  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [facets, setFacets] = useState({ lead_stage: [], call_tag: [], outcome: [], campaign: [], status: {} });
  // Bumped to refetch list + facets. After a convert the write already wiped the GET
  // cache; the reload button sets freshNext so the TTL cache is bypassed too.
  const [nonce, setNonce] = useState(0);
  const freshNext = useRef(false);
  // Pager — same as the inventory boards: Prev · Page [n] / N · Next · reload.
  const [pageInput, setPageInput] = useState('1');
  useEffect(() => { setPageInput(String(page + 1)); }, [page]);

  const [openId, setOpenId] = useState(null);         // expanded row
  const [details, setDetails] = useState({});         // id → full call (transcript), fetched on expand
  const [selected, setSelected] = useState(() => new Set());
  // Select mode, same as the inventory boards: a Select button in the topbar strip
  // reveals the checkboxes; the bulk bar shows only with ≥1 row ticked.
  const [selectMode, setSelectMode] = useState(false);
  const [topbarSlot, setTopbarSlot] = useState(null);
  useEffect(() => { setTopbarSlot(document.getElementById('topbar-slot')); }, []);
  useEffect(() => { if (!selectMode) setSelected(new Set()); }, [selectMode]);
  const exitSelectMode = () => { setSelectMode(false); setSelected(new Set()); };
  // "Add as lead" settings — used by the bulk bar AND the per-row button.
  const [cStage, setCStage] = useState('qualified');
  const [cRm, setCRm] = useState('');
  const [rms, setRms] = useState([]);
  const [converting, setConverting] = useState(false);
  const [lead, setLead] = useState(null);             // CardDetailModal for a created/existing lead

  const reset = (fn) => { fn(); setPage(0); setSelected(new Set()); };
  const reload = () => { freshNext.current = true; setNonce((n) => n + 1); };
  const anyFilter = q || leadStage || tag || outcome || campaign || status !== 'new' || from || to;

  useEffect(() => {
    api.get('/api/users?role=rm').then((r) => setRms((r.items || []).filter((u) => u.is_active !== false))).catch(() => {});
  }, []);
  useEffect(() => {
    api.get('/api/ai-calls/facets', { fresh: freshNext.current }).then(setFacets).catch(() => {});
  }, [nonce]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    const p = new URLSearchParams();
    if (q) p.set('q', q);
    if (leadStage) p.set('lead_stage', leadStage);
    if (tag) p.set('call_tag', tag);
    if (outcome) p.set('outcome', outcome);
    if (campaign) p.set('campaign', campaign);
    if (status) p.set('status', status);
    if (from) p.set('from', from);
    if (to) p.set('to', to);
    p.set('limit', String(PAGE));
    p.set('offset', String(page * PAGE));
    const fresh = freshNext.current;
    freshNext.current = false;
    const t = setTimeout(() => {   // debounce free-text so each keystroke isn't a request
      api.get(`/api/ai-calls?${p}`, { fresh })
        .then((r) => { if (alive) { setItems(r.items || []); setTotal(r.total || 0); } })
        .catch(() => { if (alive) { setItems([]); setTotal(0); } })
        .finally(() => { if (alive) setLoading(false); });
    }, q ? 300 : 0);
    return () => { alive = false; clearTimeout(t); };
  }, [q, leadStage, tag, outcome, campaign, status, from, to, page, nonce]);

  function toggleOpen(id) {
    setOpenId((cur) => (cur === id ? null : id));
    if (!details[id]) {
      api.get(`/api/ai-calls/${id}`).then((d) => setDetails((m) => ({ ...m, [id]: d }))).catch(() => {});
    }
  }

  function openLead(ohId) {
    setLead({ oh_id: ohId, _loading: true });
    api.get(`/api/inventory/${encodeURIComponent(ohId)}`)
      .then((r) => setLead((prev) => (prev && prev.oh_id === ohId ? r : prev)))
      .catch(() => setLead((prev) => (prev && prev.oh_id === ohId ? { ...prev, _loading: false } : prev)));
  }

  // Calls the cron skipped for "unknown city" can't become a lead until someone
  // picks one — ask first. The pick is a fallback: calls that have a city keep theirs.
  const [cityAsk, setCityAsk] = useState(null);   // ids waiting on a "Choose city" pick
  const unknownCity = (id) => /^unknown city/.test(items.find((c) => c.id === id)?.auto_push_skip || '');

  async function convert(ids, city = null) {
    if (!ids.length || converting) return;
    if (!city && ids.some(unknownCity)) { setCityAsk(ids); return; }
    setCityAsk(null);
    setConverting(true);
    try {
      const r = await api.post('/api/ai-calls/convert', { ids, stage: cStage, rm_id: cRm ? Number(cRm) : null, city });
      const added = r.added || [];
      const skipped = r.skipped || [];
      const why = skipped.slice(0, 2).map((s) => s.reason).join('; ');
      toast(
        `${added.length} added as lead${added.length === 1 ? '' : 's'}`
          + (skipped.length ? ` · ${skipped.length} skipped${why ? ` (${why}${skipped.length > 2 ? '…' : ''})` : ''}` : ''),
        added.length ? 'success' : 'error',
      );
      exitSelectMode();
      setNonce((n) => n + 1);   // the write already wiped the GET cache; refetch list + facets
    } catch (e) {
      toast(e?.data?.error || e?.message || 'Could not add leads', 'error');
    } finally {
      setConverting(false);
    }
  }

  // Only calls not yet added can be selected.
  const selectable = items.filter((c) => !c.converted_oh_id);
  const allOnPage = selectable.length > 0 && selectable.every((c) => selected.has(c.id));
  const toggleAll = () => setSelected(allOnPage ? new Set() : new Set(selectable.map((c) => c.id)));
  const toggleOne = (id) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  const totalPages = Math.max(1, Math.ceil(total / PAGE));
  // Jump to a typed page number, clamped to [1, totalPages] — as on the boards.
  function goToPage() {
    const n = parseInt(pageInput, 10);
    if (Number.isNaN(n)) { setPageInput(String(page + 1)); return; }
    const clamped = Math.min(totalPages, Math.max(1, n));
    setPage(clamped - 1);
    setPageInput(String(clamped));
  }
  // Exact totals (COUNT(*), no cap) — the status options carry them too.
  const allCalls = facets.status?.all;
  const n = (x) => (x == null ? '…' : Number(x).toLocaleString('en-IN'));
  const COLS = selectMode ? 10 : 9;
  const facetOpts = (list, label) => [
    <option key="" value="">{label}</option>,
    ...list.map((f) => <option key={f.value} value={f.value}>{pretty(f.value)} ({f.count})</option>),
  ];

  return (
    <div>
      <div className="al-filters ai-filters">
        <div className="al-search-wrap">
          <span className="al-search-icon"><IconSearch size={15} /></span>
          <input className="al-filter-input" placeholder="Search owner / society / phone…"
            value={q} onChange={(e) => reset(() => setQ(e.target.value))} />
        </div>
        <select className="al-filter-select" value={status} onChange={(e) => reset(() => setStatus(e.target.value))}>
          <option value="new">Not added yet ({n(facets.status?.new)})</option>
          <option value="added">Added as lead ({n(facets.status?.added)})</option>
          <option value="skipped">Auto-push skipped ({n(facets.status?.skipped)})</option>
          <option value="">All calls ({n(allCalls)})</option>
        </select>
        <select className="al-filter-select" value={leadStage} onChange={(e) => reset(() => setLeadStage(e.target.value))}>
          {facetOpts(facets.lead_stage, 'Lead stage')}
        </select>
        <select className="al-filter-select" value={tag} onChange={(e) => reset(() => setTag(e.target.value))}>
          {facetOpts(facets.call_tag, 'Call tag')}
        </select>
        <select className="al-filter-select" value={outcome} onChange={(e) => reset(() => setOutcome(e.target.value))}>
          {facetOpts(facets.outcome, 'Outcome')}
        </select>
        {facets.campaign.length > 0 && (
          <select className="al-filter-select" value={campaign} onChange={(e) => reset(() => setCampaign(e.target.value))}>
            {facetOpts(facets.campaign, 'Campaign')}
          </select>
        )}
        <div className="al-date-range">
          <span className="al-date-lbl">CALLED</span>
          <input type="date" className="al-date" value={from} max={to || undefined} onChange={(e) => reset(() => setFrom(e.target.value))} title="Called from (IST)" />
          <span className="al-date-sep">to</span>
          <input type="date" className="al-date" value={to} min={from || undefined} onChange={(e) => reset(() => setTo(e.target.value))} title="Called to (IST)" />
        </div>
        {anyFilter && (
          <button className="btn-ghost" onClick={() => reset(() => {
            setQ(''); setLeadStage(''); setTag(''); setOutcome(''); setCampaign(''); setStatus('new'); setFrom(''); setTo('');
          })}>Clear</button>
        )}
        <div className="al-result-count">
          {n(total)}{allCalls != null && total !== allCalls ? ` of ${n(allCalls)}` : ''} call{total === 1 ? '' : 's'}{loading ? ' · …' : ''}
        </div>
      </div>

      {/* Select button pushed to the topbar strip, as on every board that has one. */}
      {topbarSlot && createPortal(
        <button className={selectMode ? 'btn-primary' : 'btn-ghost'} style={{ order: 5 }}
          onClick={() => (selectMode ? exitSelectMode() : setSelectMode(true))}>
          {selectMode ? 'Exit Select' : 'Select'}
        </button>,
        topbarSlot,
      )}

      {/* Bulk "Add as lead" — select mode with ≥1 row ticked. Auto = society →
          micro-market → city, as on a manual add; AI-heard society names often miss
          the master list, so those land on Unallocated unless an RM is picked. The
          per-row "Add as lead" button uses these same settings (default Qualified / Auto). */}
      {selectMode && selected.size > 0 && (
        <div className="bulk-bar">
          <span className="bulk-count">{selected.size} selected</span>
          <select value={cStage} onChange={(e) => setCStage(e.target.value)} title="Stage the new leads start in">
            {CONVERT_STAGES.map(([v, l]) => <option key={v} value={v}>Stage: {l}</option>)}
          </select>
          <select value={cRm} onChange={(e) => setCRm(e.target.value)} title="RM the new leads go to">
            <option value="">RM: Auto (by society)</option>
            {rms.map((u) => <option key={u.id} value={u.id}>RM: {u.name || u.email}</option>)}
          </select>
          <button className="btn-primary" disabled={converting} onClick={() => convert([...selected])}>
            {converting ? 'Adding…' : `Add ${selected.size} as lead${selected.size === 1 ? '' : 's'}`}
          </button>
          <button className="btn-ghost" disabled={converting} onClick={exitSelectMode}>Cancel</button>
        </div>
      )}

      <div className="filtered-header">
        <span className="muted">Showing {items.length === 0 ? 0 : page * PAGE + 1}–{page * PAGE + items.length} of {n(total)}</span>
        <span className="toolbar-spacer" />
        <button className="btn-ghost" disabled={page === 0} onClick={() => setPage((p) => Math.max(0, p - 1))}>← Prev</button>
        <span className="page-num">
          <span className="page-of">Page</span>
          <input className="page-input" type="text" inputMode="numeric" value={pageInput}
            onChange={(e) => {
              const v = e.target.value.replace(/\D/g, '');  // digits only
              if (v === '') { setPageInput(''); return; }
              setPageInput(String(Math.min(totalPages, Math.max(1, parseInt(v, 10)))));  // clamp to [1, max]
            }}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); goToPage(); } }}
            onBlur={goToPage} aria-label="Go to page" />
          <span className="page-of">/ {totalPages}</span>
        </span>
        <button className="btn-ghost" disabled={page + 1 >= totalPages} onClick={() => setPage((p) => p + 1)}>Next →</button>
        <button className="icon-btn" onClick={reload} disabled={loading} aria-label="Reload">
          <span className={`reload-icon ${loading ? 'reload-icon-spinning' : ''}`}><IconReload size={16} /></span>
        </button>
      </div>

      <div className="al-table-wrap">
        <table className="al-table">
          <thead>
            <tr>
              {selectMode && (
                <th className="al-th ai-check">
                  <input type="checkbox" checked={allOnPage} onChange={toggleAll} disabled={!selectable.length}
                    aria-label="Select all not-yet-added calls on this page" />
                </th>
              )}
              <th className="al-th">Owner</th>
              <th className="al-th">Mobile</th>
              <th className="al-th">Society</th>
              <th className="al-th">Config</th>
              <th className="al-th">Size</th>
              <th className="al-th">Asking price</th>
              <th className="al-th">Facing</th>
              <th className="al-th">WhatsApp on this no.</th>
              <th className="al-th">Call notes / RM action</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <TableLoader colSpan={COLS} label="Loading AI calls…" />
            ) : items.length === 0 ? (
              <tr><td colSpan={COLS} className="al-empty">{anyFilter ? 'No calls match these filters.' : 'No AI calls received yet.'}</td></tr>
            ) : items.map((c) => {
              const open = openId === c.id;
              const d = details[c.id];
              return (
                <Fragment key={c.id}>
                  <tr className={`ai-row${open ? ' ai-row-open' : ''}`} onClick={() => toggleOpen(c.id)}>
                    {selectMode && (
                      <td className="ai-check" onClick={(e) => e.stopPropagation()}>
                        <input type="checkbox" checked={selected.has(c.id)} disabled={!!c.converted_oh_id}
                          onChange={() => toggleOne(c.id)} aria-label={`Select ${c.owner_name || c.phone}`} />
                      </td>
                    )}
                    <td>
                      <div className="ai-owner">{c.owner_name || '—'}</div>
                      <div className="ai-sub">
                        <StagePill stage={c.lead_stage} />
                        {c.call_tag && <span>{pretty(c.call_tag)}</span>}
                        <span>{formatCallTime(c.called_at) || '—'}</span>
                      </div>
                    </td>
                    <td className="ai-mono">{c.phone || '—'}</td>
                    <td>
                      {c.society || '—'}
                      {c.city && <div className="ai-sub">{c.city}</div>}
                    </td>
                    <td>{c.configuration || '—'}</td>
                    <td>{c.size_sqft != null ? `${Math.round(c.size_sqft)} sqft` : '—'}</td>
                    <td>{c.asking_price_inr ? formatPrice(c.asking_price_inr) : (c.asking_price_raw || '—')}</td>
                    <td>{c.facing || '—'}</td>
                    <td>
                      {c.on_whatsapp == null ? <span className="muted">—</span>
                        : <span className={c.on_whatsapp ? 'cat-pill ai-yes' : 'cat-pill cat-default'}>{c.on_whatsapp ? 'Yes' : 'No'}</span>}
                    </td>
                    <td className="ai-notes" onClick={(e) => e.stopPropagation()}>
                      {c.summary ? <div className="ai-summary" title={c.summary}>{c.summary}</div> : <span className="muted">No summary</span>}
                      <div className="ai-actions">
                        {c.recording_url && <RecordingPlayer src={c.recording_url} total={c.talk_seconds || 0} />}
                        {c.converted_oh_id ? (
                          <span className="ai-added">Added · <button type="button" className="al-uid-link" onClick={() => openLead(c.converted_oh_id)}>{c.converted_oh_id}</button></span>
                        ) : c.existing_oh_id ? (
                          <span className="ai-added muted" title="This number is already a live lead — adding it would be skipped">
                            Already a lead · <button type="button" className="al-uid-link" onClick={() => openLead(c.existing_oh_id)}>{c.existing_oh_id}</button>
                          </span>
                        ) : (
                          <button type="button" className="btn-soft" disabled={converting} onClick={() => convert([c.id])}>Add as lead</button>
                        )}
                      </div>
                      {/* The cron tries each qualifying call once; say why it didn't add this one. */}
                      {!c.converted_oh_id && c.auto_push_skip && (
                        <div className="ai-sub" title="The 10-minute auto-push won't retry this call; Add as lead still works.">
                          Auto-push skipped: {c.auto_push_skip}
                        </div>
                      )}
                    </td>
                  </tr>
                  {open && (
                    <tr className="ai-expand">
                      <td colSpan={COLS}>
                        <div className="ai-expand-grid">
                          <div>
                            <h4 className="ai-h">Summary</h4>
                            <p className="ai-full-summary">{c.summary || '—'}</p>
                            <dl className="ai-meta">
                              <dt>Outcome</dt><dd>{pretty(c.outcome) || '—'}{c.outcome_detail ? ` · ${pretty(c.outcome_detail)}` : ''}</dd>
                              <dt>Talk time</dt><dd>{c.talk_seconds != null ? `${c.talk_seconds}s` : '—'}{d?.ring_seconds != null ? ` · rang ${d.ring_seconds}s` : ''}</dd>
                              <dt>Call tag</dt><dd>{pretty(c.call_tag) || '—'}{c.tag_confidence != null ? ` · ${Math.round(c.tag_confidence * 100)}% sure` : ''}</dd>
                              <dt>Timeline</dt><dd>{c.timeline || '—'}</dd>
                              <dt>Callback</dt><dd>{c.callback_at ? formatCallTime(c.callback_at) : '—'}</dd>
                              <dt>Campaign</dt><dd>{c.campaign || '—'}</dd>
                              <dt>Called from</dt><dd className="ai-mono">{d?.caller_id || '—'}</dd>
                              <dt>Cost</dt><dd>{d?.cost_usd != null ? `$${Number(d.cost_usd).toFixed(2)}` : '—'}</dd>
                            </dl>
                          </div>
                          <div>
                            <h4 className="ai-h">Transcript</h4>
                            <div className="ai-transcript">{d ? (d.transcript || 'No transcript.') : 'Loading…'}</div>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      {lead && (
        <CardDetailModal item={lead} role={user?.role} showAssignedRm
          onUpdated={(u) => setLead((p) => ({ ...p, ...u }))}
          onClose={() => setLead(null)} />
      )}
      {cityAsk && (
        <ChooseCityModal count={cityAsk.filter(unknownCity).length}
          onPick={(city) => convert(cityAsk, city)} onClose={() => setCityAsk(null)} />
      )}
    </div>
  );
}

// The portal's four lead cities (the OH-ID generator accepts only these).
const LEAD_CITIES = ['Gurgaon', 'Noida', 'Greater Noida', 'Ghaziabad'];

function ChooseCityModal({ count, onPick, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [city, setCity] = useState('');
  return (
    <div className={backdropClass} onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3>Choose city</h3>
          <button className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        <p className="modal-sub">
          The AI didn't catch a city for {count === 1 ? 'this call' : `${count} of these calls`}. Pick one to add {count === 1 ? 'it' : 'them'} as a lead.
        </p>
        <select value={city} onChange={(e) => setCity(e.target.value)} autoFocus>
          <option value="">Select city…</option>
          {LEAD_CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <div className="modal-actions">
          <span style={{ flex: 1 }} />
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={!city} onClick={() => onPick(city)}>Add as lead</button>
        </div>
      </div>
    </div>
  );
}
