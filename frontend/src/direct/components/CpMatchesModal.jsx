import { useEffect, useState } from 'react';
import { api } from '../api/client.js';
import { formatDateShort, formatPrice } from '../utils/format.js';
import { IconChevron, IconClose } from './icons.jsx';
import { useModalExit } from '../utils/useModalExit.js';

// CP submission photos are Cloudinary — bare publicIds (admin uploads) and full
// URLs (CP "Share media") coexist, same as the CP portal handles them. The cloud
// name is public (it's in every image URL), so hardcoded rather than an env var.
const CLOUDINARY = 'https://res.cloudinary.com/dwdlsuy61/image/upload/';
const photoUrl = (p, t) => (p.startsWith('https://')
  ? p.replace('/image/upload/', `/image/upload/${t}/`) : `${CLOUDINARY}${t}/${p}`);

/**
 * Every CP submission behind a lead's cp_match verdict — perfect first, then
 * partial. Opened from the star's tick ring (StarCell). The ids come from
 * inventory.cp_match_ids (stored by the CP scan); details are read live from
 * the CP DB, so a submission's status/price here is current.
 */
export default function CpMatchesModal({ item, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [data, setData] = useState(null); // null = loading
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(null); // the CP submission shown in the detail modal

  useEffect(() => {
    let alive = true;
    api.get(`/api/inventory/${encodeURIComponent(item.oh_id)}/cp-matches`, { silent: true })
      .then((r) => { if (alive) setData(r); })
      .catch((e) => { if (alive) setError(e.data?.error || e.message); });
    return () => { alive = false; };
  }, [item.oh_id]);

  const items = data?.items || [];
  const perfect = items.filter((m) => m.match === 'perfect').length;

  return (
    <>
    <div className={backdropClass} onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3>CP Matches</h3>
          <span className="role-chip">{item.oh_id}</span>
          <button className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        <p className="modal-sub">
          {item.society || '—'}
          {data?.scanned && items.length > 0 && ` · ${perfect} perfect · ${items.length - perfect} partial`}
        </p>

        {error && <div className="modal-error">{error}</div>}
        {!error && data === null && <div className="muted">Loading matches…</div>}
        {data && !data.scanned && (
          <div className="muted">Not scanned yet — run <strong>CP Scan</strong> to list the matching submissions.</div>
        )}
        {data?.scanned && items.length === 0 && <div className="muted">No matching CP submissions.</div>}

        {items.length > 0 && (
          <ul className="cpm-list">
            {items.map((m) => {
              // Live submissions open read-only in the detail modal below; missing ones stay inert.
              const Card = m.missing ? 'div' : 'button';
              return (
              <li key={m.id}>
                <Card className={`cpm-item${m.missing ? '' : ' cpm-link'}`}
                  {...(!m.missing && { type: 'button', onClick: () => setOpen(m), title: 'View this CP submission' })}>
                <span className={`cpm-kind cpm-kind-${m.match}`}>{m.match === 'perfect' ? 'Perfect' : 'Partial'}</span>
                {m.missing ? (
                  <div className="cpm-body muted">Submission #{m.id} no longer exists in CP.</div>
                ) : (
                  <div className="cpm-body">
                    <div className="cpm-title">
                      {[m.tower && `Tower ${m.tower}`, m.unit_no && `Unit ${m.unit_no}`, m.floor && `Floor ${m.floor}`]
                        .filter(Boolean).join(' · ') || <span className="muted">No tower / unit on file</span>}
                    </div>
                    <div className="cpm-meta">
                      {[m.bhk != null && `${m.bhk} BHK`, m.sqft != null && `${m.sqft} sqft`,
                        m.asking_price ? formatPrice(m.asking_price) : null, m.status]
                        .filter(Boolean).join(' · ')}
                    </div>
                    <div className="cpm-meta">
                      {m.public_id || `#${m.id}`} · {formatDateShort(m.submitted_at)}
                      {m.submitted_by_name && ` · by ${m.submitted_by_name}`}
                    </div>
                  </div>
                )}
                {!m.missing && <span className="cpm-go"><IconChevron size={14} /></span>}
                </Card>
              </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
    {/* A sibling, not a child: the backdrop's backdrop-filter would otherwise
        become the containing block of this one's position:fixed. */}
    {open && <CpSubmissionModal ohId={item.oh_id} match={open} onClose={() => setOpen(null)} />}
    </>
  );
}

// CP's 'Offer' stage reads "Offer Given" on the CP portal too.
const cpStatus = (s) => (s === 'Offer' ? 'Offer Given' : s);

/**
 * One matched CP submission, read-only, stacked over the matches popup — the
 * CP data is shown here rather than linking out to the CP portal. Read live
 * from the CP DB (GET /api/inventory/<oh_id>/cp-matches/<id>); no seller contact.
 */
function CpSubmissionModal({ ohId, match, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [s, setS] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let alive = true;
    api.get(`/api/inventory/${encodeURIComponent(ohId)}/cp-matches/${match.id}`, { silent: true })
      .then((r) => { if (alive) setS(r); })
      .catch((e) => { if (alive) setError(e.data?.error || e.message); });
    return () => { alive = false; };
  }, [ohId, match.id]);

  const rows = s && [
    ['Unit', [s.tower && `Tower ${s.tower}`, s.unit_no && `Unit ${s.unit_no}`, s.floor && `Floor ${s.floor}`].filter(Boolean).join(' · ')],
    ['Config', [s.bhk != null && `${s.bhk} BHK`, s.sqft != null && `${s.sqft} sqft`].filter(Boolean).join(' · ')],
    ['Asking', s.asking_price && formatPrice(s.asking_price)],
    ['Counter offer', s.counter_offer_price && formatPrice(s.counter_offer_price)],
    ['Status', [cpStatus(s.status), s.status_reason].filter(Boolean).join(' — ')],
    ['Occupancy', s.occupancy_status],
    ['Registry', s.registry_status],
    ['Visit', s.scheduled_date && formatDateShort(s.scheduled_date)],
    ['CP', [s.cp_name, s.cp_company].filter(Boolean).join(' · ')],
    ['RM', s.rm_name],
    ['Submitted', s.submitted_at && `${formatDateShort(s.submitted_at)}${s.submitted_by_name ? ` · by ${s.submitted_by_name}` : ''}`],
    ['Withdrawn', s.deleted_at && [formatDateShort(s.deleted_at), s.withdraw_reason].filter(Boolean).join(' — ')],
  ].filter(([, v]) => v);

  return (
    <div className={backdropClass} onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3>CP Submission</h3>
          <span className="role-chip">{match.public_id || `#${match.id}`}</span>
          <span className={`cpm-kind cpm-kind-${match.match}`}>{match.match === 'perfect' ? 'Perfect' : 'Partial'}</span>
          <button className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        <p className="modal-sub">{[s?.society_name || match.society_name, s?.city].filter(Boolean).join(' · ') || '—'}</p>

        {error && <div className="modal-error">{error}</div>}
        {!error && !s && <div className="muted">Loading submission…</div>}
        {rows && (
          <dl className="cpd-grid">
            {rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
          </dl>
        )}
        {s?.photos?.length > 0 && (
          <div className="cpd-photos">
            {s.photos.map((p) => (
              <a key={p} href={photoUrl(p, 'q_auto,f_auto')} target="_blank" rel="noreferrer">
                <img src={photoUrl(p, 'w_168,h_128,c_fill,q_auto,f_auto')} alt="" loading="lazy" />
              </a>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
