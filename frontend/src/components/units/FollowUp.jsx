import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client.js';
import useGet from '../../utils/useGet.js';

const WAIT = 8000;   // the Tracker's wait: only the last pick in 8 s is sent
const show = (d) => (d ? new Date(`${d}T00:00:00+05:30`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' }) : 'cleared');
const when = (iso) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' });

// The flat's next follow-up date. A date input only where the server says `can_edit`; the history shows on hover.
export default function FollowUp({ id, onChange, fallback = '-' }) {
  const { data, reload } = useGet(`/api/followups/${encodeURIComponent(id)}`, true);
  const [pending, setPending] = useState(null);    // the picked value waiting to be sent, or null
  const timer = useRef(null);
  const last = useRef(null);
  const send = async (value) => {
    clearTimeout(timer.current); last.current = null;
    try { await api.put(`/api/followups/${encodeURIComponent(id)}`, { date: value }, { toast: 'Follow-up saved' }); reload(); onChange?.(); } catch { /* the client has already shown the error */ } finally { setPending(null); }
  };
  useEffect(() => () => { clearTimeout(timer.current); if (last.current !== null) send(last.current); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null;
  if (!data.linked) return <span>{fallback}</span>;   // no Forms record: nothing to edit, show what the list shows
  const hist = data.history;
  const now = hist.length ? hist[hist.length - 1].date : '';
  const tip = hist.length > 1 ? hist.map((e) => `${show(e.date)} · ${e.set_by} · ${when(e.set_at)}`).join('\n') : undefined;
  if (!data.can_edit) return <span title={tip}>{now ? show(now) : fallback}{hist.length > 1 && <span className="muted"> · {hist.length} changes</span>}</span>;
  const pick = (v) => { setPending(v); last.current = v; clearTimeout(timer.current); timer.current = setTimeout(() => send(v), WAIT); };
  return (
    <span title={tip}>
      <input type="date" aria-label="Next follow-up" value={pending ?? now} onChange={(e) => pick(e.target.value)} />
      {pending !== null && <span className="muted"> saving…</span>}
      {hist.length > 1 && pending === null && <span className="muted"> · {hist.length} changes</span>}
    </span>
  );
}
