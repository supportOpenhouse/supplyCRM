import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client.js';
import { formatDateShort } from '../../utils/format.js';
import useGet from '../../utils/useGet.js';

const WAIT = 8000;   // the Tracker's wait: only the last pick in 8 s is sent

// The flat's next follow-up date. A date input only where the server says `can_edit`; the history shows on hover (the Tracker's words).
export default function FollowUp({ id, onChange }) {
  const { data, reload } = useGet(`/api/followups/${encodeURIComponent(id)}`, true);
  const [pending, setPending] = useState(null);    // the picked value waiting to be sent, or null
  const timer = useRef(null);
  const last = useRef(null);
  const send = async (value) => {
    clearTimeout(timer.current); last.current = null;
    try { await api.put(`/api/followups/${encodeURIComponent(id)}`, { date: value }, { toast: 'Followup saved' }); reload(); onChange?.(); } catch { /* the client has already shown the error */ } finally { setPending(null); }
  };
  useEffect(() => () => { clearTimeout(timer.current); if (last.current !== null) send(last.current); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null;
  if (!data.linked) return <span>—</span>;   // no Forms record: nothing to edit
  const hist = data.history;
  const now = hist.length ? hist[hist.length - 1].date : '';
  const tip = hist.length > 1
    ? `History:\n${hist.map((e, i) => `${i + 1}. ${e.date || '—'}${e.set_at ? ` (set ${new Date(e.set_at).toLocaleDateString('en-IN')})` : ''}`).join('\n')}` : undefined;
  if (!data.can_edit) return <span title={tip}>{now ? formatDateShort(now) : '—'}{hist.length > 1 && <span className="muted"> · {hist.length} changes</span>}</span>;
  const pick = (v) => { setPending(v); last.current = v; clearTimeout(timer.current); timer.current = setTimeout(() => send(v), WAIT); };
  return (
    <span title={tip}>
      <input type="date" aria-label="Followup Date" value={pending ?? now} onChange={(e) => pick(e.target.value)} />
      {pending !== null && <span className="muted"> saving…</span>}
      {hist.length > 1 && pending === null && <span className="muted"> · {hist.length} changes</span>}
    </span>
  );
}
