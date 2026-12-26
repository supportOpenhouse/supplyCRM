import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import RecordingPlayer from './RecordingPlayer.jsx';
import { formatCallTime } from '../utils/format.js';
import { IconClose } from './icons.jsx';
import { useModalExit } from '../utils/useModalExit.js';

/* Source tag for a call row — Bonvoice (PBX, call_logs) vs the RM's own phone as
   synced by the Meetings app (meeting_app_calls). */
export function CallSourceTag({ source }) {
  return source === 'meeting_app'
    ? <span className="call-src call-src-meet">MEETINGS APP</span>
    : <span className="call-src call-src-bv">BONVOICE</span>;
}

/* Direction arrow, phone-log style: ↗ outgoing, ↙ incoming. `incoming` from Bonvoice's
   direction ('incoming'/'outgoing') or a Meetings-app call_type (anything but 'out'). */
export function CallDirArrow({ incoming }) {
  return (
    <span className={`call-dir ${incoming ? 'call-dir-in' : 'call-dir-out'}`}
      title={incoming ? 'Incoming' : 'Outgoing'} aria-label={incoming ? 'Incoming' : 'Outgoing'}>
      {incoming ? '↙' : '↗'}
    </span>
  );
}
export const isIncoming = (c) => (c.source === 'meeting_app'
  ? c.call_type !== 'out'
  : (c.direction || '').toLowerCase().startsWith('in'));

/* Status pill text for a Meetings-app call: connected, else its phone call type. */
export function meetingCallStatus(c) {
  if (c.answered) return 'connected';
  return ({ missed: 'missed', rejected: 'rejected', blocked: 'blocked', other: 'other' })[c.call_type] || 'not connected';
}

const mmss = (s) => `${Math.floor((s || 0) / 60)}:${String((s || 0) % 60).padStart(2, '0')}`;
const TYPE_LABEL = { out: 'Outgoing', in: 'Incoming', missed: 'Missed', rejected: 'Rejected', blocked: 'Blocked', other: 'Other' };
const pretty = (k) => k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

/**
 * One Meetings-app call: recording + transcript + the AI summary.
 * GET /api/bonvoice/meeting-calls/<id> (admin-only, like the rest of that data).
 */
export default function MeetingCallModal({ callId, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [c, setC] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let alive = true;
    api.get(`/api/bonvoice/meeting-calls/${encodeURIComponent(callId)}`, { silent: true })
      .then((r) => { if (alive) setC(r); })
      .catch((e) => { if (alive) setError(e.data?.error || e.message); });
    return () => { alive = false; };
  }, [callId]);

  // engagement recordings → summary.engagement; Direct 'call' recordings → summary.call
  // (the Meetings app's buyer-discovery survey). Its *_placeholder keys are prompt scaffolding.
  const eng = c?.summary?.engagement || c?.summary?.call || null;

  // Portaled to <body>: it opens from inside table rows / the expand panel.
  return createPortal(
    <div className={backdropClass} onClick={onClose}>
      <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row">
          <h3>Call</h3>
          <CallSourceTag source="meeting_app" />
          {c?.oh_id && <span className="role-chip">{c.oh_id}</span>}
          <button className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        {c && (
          <p className="modal-sub">
            {[TYPE_LABEL[c.call_type] || c.call_type, formatCallTime(c.started_at), mmss(c.duration_seconds),
              c.rm_name, c.contact_name].filter(Boolean).join(' · ')}
            <br />
            <span style={{ fontFamily: "'Spline Sans Mono', monospace" }}>{c.from_number || '—'} → {c.to_number || '—'}</span>
          </p>
        )}

        {error && <div className="modal-error">{error}</div>}
        {!error && !c && <div className="muted">Loading call…</div>}

        {c && (
          <>
            {c.recording_url
              ? <div className="mcm-player"><RecordingPlayer src={c.recording_url} total={c.duration_seconds} /></div>
              : <div className="muted">No recording for this call.</div>}

            {eng && (
              <>
                <h4 className="edit-sec-h">Summary {eng.sentiment && <span className={`mcm-sent mcm-sent-${eng.sentiment}`}>{eng.sentiment}</span>}</h4>
                <dl className="mcm-sum">
                  {Object.entries(eng).filter(([k, v]) => k !== 'sentiment' && !k.endsWith('_placeholder') && v && v !== 'Not discussed' && (!Array.isArray(v) || v.length)).map(([k, v]) => (
                    <div key={k}>
                      <dt>{pretty(k)}</dt>
                      <dd>{Array.isArray(v) ? <ul>{v.map((x, i) => <li key={i}>{typeof x === 'string' ? x : JSON.stringify(x)}</li>)}</ul>
                        : typeof v === 'object' ? JSON.stringify(v) : String(v)}</dd>
                    </div>
                  ))}
                </dl>
              </>
            )}

            <h4 className="edit-sec-h">Transcript</h4>
            {c.transcript_turns?.length ? (
              <div className="mcm-transcript mcm-turns">
                {/* Speakers come from the recording's diarization; which one is the RM is
                    inferred at sync time (self-intro / "Open House" / who answered). */}
                {c.transcript_turns.map((t, i) => (
                  <div key={i} className={`mcm-turn mcm-turn-${t.role}`}>
                    <span className="mcm-who">{t.role === 'rm' ? (c.rm_name || 'RM')
                      : t.role === 'seller' ? (c.seller_name || c.contact_name || 'Seller') : 'Other'}</span>
                    <span>{t.text}</span>
                  </div>
                ))}
              </div>
            ) : c.transcript
              ? <div className="mcm-transcript">{c.transcript}</div>
              : <div className="muted">{c.meeting_status === 'processing' ? 'Transcript is still being processed.' : 'No transcript for this call.'}</div>}
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
