import { useEffect, useState } from 'react';
import { api } from '../api/client.js';
import RecordingPlayer from './RecordingPlayer.jsx';
import MeetingCallModal, { CallDirArrow, CallSourceTag, isIncoming, meetingCallStatus } from './MeetingCallModal.jsx';
import { callDuration, callDurationSecs, formatCallTime } from '../utils/format.js';
import { IconPhone } from './icons.jsx';

const mmss = (s) => `${Math.floor((s || 0) / 60)}:${String((s || 0) % 60).padStart(2, '0')}`;

/* Calls to one lead, inside the row's expand panel — newest first. Bonvoice legs
   (with Bonvoice's recording inline) plus, for admins, the RMs' own phone calls from
   the Meetings app (matched by the lead's phone; tagged, recording + transcript in a
   popup). Always shows the section (with an empty state) so the drawer always has
   the call record. */
export default function CallActivityCard({ ohId }) {
  const [calls, setCalls] = useState(null);
  const [open, setOpen] = useState(null);   // Meetings-app call id in the popup

  useEffect(() => {
    let alive = true;
    api.get(`/api/bonvoice/leads/${encodeURIComponent(ohId)}/calls`)
      .then((r) => { if (alive) setCalls(r.items || []); })
      .catch(() => { if (alive) setCalls([]); });
    return () => { alive = false; };
  }, [ohId]);

  // Always render the section (with a loading state) so it doesn't pop in a
  // split second late and shift the drawer layout — mirrors the notes/RM columns.
  return (
    <div className="expand-sec expand-sec-wide call-activity">
      <h4><IconPhone size={14} /> Call activity {calls != null && <span className="muted" style={{ fontWeight: 400 }}>· {calls.length}</span>}</h4>
      {calls === null && <div className="muted" style={{ fontSize: 13 }}>Loading…</div>}
      {calls?.length === 0 && <div className="muted" style={{ fontSize: 13 }}>No calls yet.</div>}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: 320, overflowY: 'auto' }}>
        {(calls || []).map((c) => (c.source === 'meeting_app' ? (
          // Same two-line shape as a Bonvoice row: facts on line 1, the recording action below.
          <div key={`m-${c.call_id}`} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <CallSourceTag source="meeting_app" />
              <CallDirArrow incoming={isIncoming(c)} />
              <span className={c.answered ? 'cat-pill cat-sync' : 'cat-pill cat-default'}>{meetingCallStatus(c)}</span>
              <span style={{ fontSize: 12, color: 'var(--text-2)' }}>{formatCallTime(c.start_at) || '—'}</span>
              {c.rm_name && <span className="muted" style={{ fontSize: 12 }}>· {c.rm_name}</span>}
              {/* missed / 0-sec calls: just the type + time — no duration, no recording */}
              {c.answered && (
                <span style={{ fontSize: 12, fontFamily: "'Spline Sans Mono', monospace", marginLeft: 'auto' }}>{mmss(c.duration_seconds)}</span>
              )}
            </div>
            {(c.recording_url || c.has_transcript) && (
              <button type="button" className="btn-soft btn-xs" style={{ alignSelf: 'flex-start' }}
                onClick={() => setOpen(c.call_id)}>▶ Recording &amp; transcript</button>
            )}
          </div>
        ) : (
          <div key={`${c.call_id}-${c.leg}`} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <CallSourceTag source="bonvoice" />
              <CallDirArrow incoming={isIncoming(c)} />
              <span className={c.answered ? 'cat-pill cat-sync' : 'cat-pill cat-default'}>
                {c.answered ? 'connected' : 'not connected'}
              </span>
              <span style={{ fontSize: 12, color: 'var(--text-2)' }}>{formatCallTime(c.start_at) || '—'}</span>
              <span style={{ fontSize: 12, fontFamily: "'Spline Sans Mono', monospace", marginLeft: 'auto' }}>
                {c.recording_url
                  ? <a className="inv-link" href={c.recording_url} target="_blank" rel="noreferrer" title="Open recording in a new tab">{callDuration(c.start_at, c.end_at)}</a>
                  : <span style={{ color: 'var(--text-muted)' }}>{callDuration(c.start_at, c.end_at)}</span>}
              </span>
            </div>
            {/* Streams straight off Bonvoice's url. Zero-duration calls have no file. */}
            {c.recording_url && <RecordingPlayer src={c.recording_url} total={callDurationSecs(c.start_at, c.end_at)} />}
          </div>
        )))}
      </div>
      {open && <MeetingCallModal callId={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
