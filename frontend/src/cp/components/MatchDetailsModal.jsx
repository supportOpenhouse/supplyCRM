/**
 * Shows the records a submission matched against (the data behind the
 * Perfect / Collated / Submissions badges). Opened by clicking a badge.
 * Ported from CP verbatim (same props/behavior); retokened to Direct's
 * .modal-* classes and design tokens instead of CP's inline-styled markup.
 *
 * Props:
 *   open    — boolean; controls visibility
 *   onClose — fires on backdrop click / close button
 *   title   — heading text
 *   items   — the submission's `match_details` array. Each item:
 *             { source, match, id, ref_id?, society, tower, unit_no, floor, bhk, area }
 *   onOpenSubmission — optional (id) => void. When a match came from another
 *             CP's submission (source==='submissions' with a numeric ref_id),
 *             the row becomes clickable and calls this to open that submission's
 *             side panel.
 *
 * Rows are clickable in two different ways:
 *   - source 'submissions' -> opens that submission's panel in-app (onOpenSubmission)
 *   - source 'inventory'   -> opens the Direct Inventory lead read-only in a
 *                             stacked DirectLeadModal (below); `id` is its oh_id.
 * 'properties' rows stay inert — there's no per-record page to send anyone to.
 */

import { useEffect, useState } from 'react';
import { api } from '../api';
import { formatBhk, formatDateOnly, formatDateTime, formatPrice } from '../format';
import { useModalClose } from '../hooks/useModalClose';
import { IconChevron, IconClose } from './icons.jsx';

const SOURCE_LABELS = {
  inventory: 'External inventory',
  submissions: 'Other CP submissions',
  properties: 'Openhouse properties',
};

const SOURCE_ORDER = ['inventory', 'submissions', 'properties'];

function unitLabel(it) {
  // "Tower 13 · Unit 502" / "Unit 502" / "—" when neither is present.
  const bits = [];
  if (it.tower) bits.push(`Tower ${it.tower}`);
  if (it.unit_no) bits.push(`Unit ${it.unit_no}`);
  return bits.length ? bits.join(' · ') : 'No tower/unit';
}

export default function MatchDetailsModal({ open, onClose, title = 'Matched with', items, onOpenSubmission }) {
  const { closing, close } = useModalClose(onClose, { enabled: open });
  const [lead, setLead] = useState(null); // oh_id shown in DirectLeadModal
  if (!open) return null;

  const list = Array.isArray(items) ? items : [];
  const grouped = SOURCE_ORDER
    .map((src) => ({ src, rows: list.filter((it) => it.source === src) }))
    .filter((g) => g.rows.length > 0);

  return (
    <>
    <div className={`modal-backdrop${closing ? ' is-closing-scrim' : ''}`} onClick={close}>
      <div className={`modal${closing ? ' is-closing-panel' : ''}`} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3 style={{ marginBottom: 0 }}>{title}</h3>
          <button type="button" className="modal-close" onClick={close} aria-label="Close"><IconClose size={15} /></button>
        </div>

        {list.length === 0 ? (
          <div className="muted" style={{ fontSize: 14, lineHeight: 1.5, marginTop: 8 }}>
            No stored match details for this listing. Older rows are filled in by
            the one-time backfill — run it to populate historical matches.
          </div>
        ) : (
          grouped.map(({ src, rows }) => (
            <div key={src} style={{ marginTop: 16 }}>
              <div className="muted" style={{ fontSize: 11, fontWeight: 700, letterSpacing: 0.4, textTransform: 'uppercase', marginBottom: 8 }}>
                {SOURCE_LABELS[src] || src} ({rows.length})
              </div>
              {rows.map((it, idx) => {
                const direct = it.source === 'inventory' && !!it.id;
                const internal = it.source === 'submissions' && it.ref_id != null && typeof onOpenSubmission === 'function';
                const clickable = direct || internal;
                // Direct leads get the brand accent, distinct from the purple
                // CP-submission rows.
                const accent = direct ? 'var(--brand)' : 'var(--purple)';
                const tint = direct ? 'var(--brand-softer)' : 'rgba(139, 92, 246, 0.08)';
                // A <button> for clickable rows so they're keyboard-focusable.
                const Row = clickable ? 'button' : 'div';
                return (
                  <Row
                    key={`${src}-${it.id || idx}`}
                    {...(clickable ? { type: 'button' } : {})}
                    onClick={direct ? () => setLead(it.id) : internal ? () => { close(); onOpenSubmission(it.ref_id); } : undefined}
                    title={direct ? `View Direct Inventory lead ${it.id}` : internal ? 'Open this listing' : undefined}
                    style={{
                      display: 'block',
                      width: '100%',
                      textAlign: 'left',
                      font: 'inherit',
                      textDecoration: 'none',
                      color: 'inherit',
                      border: `1px solid ${clickable ? accent : 'var(--border)'}`,
                      borderRadius: 'var(--r-sm)',
                      padding: '10px 12px',
                      marginBottom: 8,
                      background: clickable ? tint : 'var(--surface-2)',
                      cursor: clickable ? 'pointer' : 'default',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                      <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--text)' }}>
                        {it.society || '—'}
                        {clickable && <IconChevron size={12} style={{ color: accent, marginLeft: 5, verticalAlign: '-1px' }} />}
                      </div>
                      {it.match && (
                        <span
                          style={{
                            fontSize: 10, fontWeight: 700, padding: '1px 7px', borderRadius: 8,
                            // 'fuzzy' is a full 5-field hit reached via a
                            // tower/unit near-miss — same strength as 'exact',
                            // so same red. Only 'partial' is amber.
                            background: it.match === 'partial' ? 'var(--amber-bg)' : 'var(--red-bg)',
                            color: it.match === 'partial' ? 'var(--amber-fg)' : 'var(--red-fg)',
                            whiteSpace: 'nowrap', height: 'fit-content',
                          }}
                          title={it.match === 'fuzzy'
                            ? 'Tower/unit matched as a near-miss (likely typo), area corroborates'
                            : undefined}
                        >
                          {it.match}
                        </span>
                      )}
                    </div>
                    <div className="muted" style={{ fontSize: 13, marginTop: 4 }}>
                      {unitLabel(it)} · Floor {it.floor || '—'} · {it.bhk ? formatBhk(it.bhk) : '— BHK'}
                      {it.area ? ` · ${it.area} sqft` : ''}
                    </div>
                    {it.id && (
                      <div className="muted" style={{ fontSize: 12, marginTop: 2, fontFamily: 'monospace' }}>
                        {it.id}
                      </div>
                    )}
                  </Row>
                );
              })}
            </div>
          ))
        )}
      </div>
    </div>
    {/* A sibling, not a child: the backdrop's backdrop-filter would otherwise
        become the containing block of this one's position:fixed. */}
    {lead && <DirectLeadModal ohId={lead} onClose={() => setLead(null)} />}
    </>
  );
}

// Direct stage / reason slugs -> words ('token_to_ama' -> 'Token to AMA').
const words = (s) => s && (s[0].toUpperCase() + s.slice(1)).replace(/_/g, ' ').replace(/\bama\b/, 'AMA');
const LEAD_SOURCE = { scraper: 'Scraper', manual: 'Manual', ai_call: 'AI call', meta: 'Meta' };

/**
 * One Direct Inventory lead, read-only, stacked over the match list — the
 * Direct data is shown here rather than linking out to the Direct portal.
 * GET /api/admin/direct-inventory/<oh_id> (served only for leads a listing in
 * the viewer's scope matched). No seller contact.
 */
function DirectLeadModal({ ohId, onClose }) {
  const { closing, close } = useModalClose(onClose);
  const [l, setL] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let alive = true;
    api.adminGetDirectLead(ohId)
      .then((r) => { if (alive) setL(r); })
      .catch((e) => { if (alive) setError(e.data?.error || e.message); });
    return () => { alive = false; };
  }, [ohId]);

  const rows = l && [
    ['Unit', [l.tower && `Tower ${l.tower}`, l.unit_no && `Unit ${l.unit_no}`, l.floor && `Floor ${l.floor}`].filter(Boolean).join(' · ')],
    ['Config', [l.bedrooms != null && formatBhk(l.bedrooms), l.area_sqft != null && `${Number(l.area_sqft)} sqft`].filter(Boolean).join(' · ')],
    ['Price', l.price && formatPrice(l.price)],
    ['Stage', [words(l.stage), words(l.stage_reason)].filter(Boolean).join(' — ')],
    ['Source', [LEAD_SOURCE[l.lead_source], l.source?.trim()].filter(Boolean).join(' · ')],
    ['RM', l.rm_name],
    ['Manager', l.manager_name],
    ['Follow-up', l.follow_up_at && formatDateOnly(l.follow_up_at)],
    ['Visit', l.visit_at && formatDateTime(l.visit_at)],
    ['Added', l.created_at && formatDateOnly(l.created_at)],
    ['Archived', l.consider_deleted && 'Yes'],
  ].filter(([, v]) => v);

  return (
    <div className={`modal-backdrop${closing ? ' is-closing-scrim' : ''}`} onClick={close}>
      <div className={`modal${closing ? ' is-closing-panel' : ''}`} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3 style={{ marginBottom: 0 }}>Direct Inventory lead</h3>
          <span className="muted" style={{ fontSize: 12, fontFamily: 'monospace' }}>{ohId}</span>
          <button type="button" className="modal-close" onClick={close} aria-label="Close"><IconClose size={15} /></button>
        </div>
        <div className="muted" style={{ fontSize: 14, marginTop: 4, marginBottom: 14 }}>
          {[l?.society, l?.locality, l?.city].filter(Boolean).join(' · ') || '—'}
        </div>
        {error && <div className="muted" style={{ color: 'var(--red-fg)' }}>{error}</div>}
        {!error && !l && <div className="muted">Loading lead…</div>}
        {rows && (
          <dl style={{ display: 'grid', gridTemplateColumns: 'max-content 1fr', gap: '7px 16px', margin: 0, fontSize: 13.5 }}>
            {rows.map(([k, v]) => (
              <div key={k} style={{ display: 'contents' }}>
                <dt className="muted">{k}</dt>
                <dd style={{ margin: 0, fontWeight: 500 }}>{v}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
    </div>
  );
}
