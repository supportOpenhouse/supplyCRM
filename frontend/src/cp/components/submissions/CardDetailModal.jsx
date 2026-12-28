/**
 * Wide modal detail view opened from a board-card click. Same section
 * composition as ExpandPanel (via the shared <SubmissionSections>), just in
 * a `.modal-wide` overlay instead of an inline table row. Ported from
 * Direct's CardDetailModal pattern (blurred backdrop, Esc closes).
 *
 * Fetches its own copy of the full submission by `id` (board cards only
 * carry the list-level summary), independent of ExpandPanel's fetch.
 */
import { useEffect, useState } from 'react';
import { api } from '../../api';
import { stageMeta, stageLabel } from '../../format';
import { IconClose } from '../icons.jsx';
import SubmissionSections from './SubmissionSections.jsx';
import SectionsSkeleton from './SectionsSkeleton.jsx';
import { detailStore } from './submissionDetailStore.js';
import { showToast } from '../Toast.jsx';
import { useModalClose } from '../../hooks/useModalClose';

export default function CardDetailModal({ id, canAct, onClose }) {
  // Shared persisted store (with ExpandPanel) — reopening a submission shows the
  // last state instantly and reflects edits made anywhere, no re-fetch.
  const [data, setData] = useState(() => (id ? detailStore.get(id) : null) || null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!id) return undefined;
    if (detailStore.has(id)) { setData(detailStore.get(id)); setError(null); return undefined; }
    let alive = true;
    setData(null);
    setError(null);
    api.adminGetSubmission(id)
      .then((res) => {
        const merged = { ...res.submission, events: res.events };
        detailStore.set(id, merged);
        if (alive) setData(merged);
      })
      .catch((err) => { if (alive) setError(err.message || 'Failed to load'); });
    return () => { alive = false; };
  }, [id]);

  // Persist section edits to the store + confirm with a toast (optimistic).
  const handleChanged = (updated) => {
    if (id) detailStore.set(id, updated);
    setData(updated);
    showToast('Changes saved');
  };

  // Escape + the slide-down exit, shared with every other popup.
  const { closing, close } = useModalClose(onClose, { enabled: !!id });

  if (!id) return null;

  return (
    <div className={`modal-backdrop${closing ? ' is-closing-scrim' : ''}`} onClick={close}>
      <div className={`modal modal-wide${closing ? ' is-closing-panel' : ''}`} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3 style={{ marginBottom: 0 }} className={data?.society_category ? `soc-name-${data.society_category}` : undefined}>
            {data ? data.society_name : <span className="inv-skel" style={{ display: 'inline-block', width: 160 }} />}
          </h3>
          {data?.society_category ? <span className={`soc-cat soc-cat-${data.society_category}`} title="Society category">L{data.society_category}</span> : null}
          {data?.city ? <span className="city-chip">{data.city}</span> : null}
          {data?.public_id ? <span className="role-chip">{data.public_id}</span> : null}
          {data ? (
            <span style={{ fontSize: 13, color: 'var(--text-muted)', display: 'inline-flex', alignItems: 'center' }}>
              <span className="stage-dot stage-dot-lg" style={{ background: stageMeta(data.status).color }} />
              {stageLabel(data.status)}
            </span>
          ) : (
            <span className="inv-skel" style={{ display: 'inline-block', width: 90 }} />
          )}
          <button type="button" className="modal-close" onClick={close} aria-label="Close"><IconClose /></button>
        </div>

        {error ? (
          <div className="modal-error">{error}</div>
        ) : !data ? (
          <SectionsSkeleton stacked />
        ) : (
          <SubmissionSections s={data} canAct={canAct} onChanged={handleChanged} stacked />
        )}
      </div>
    </div>
  );
}
