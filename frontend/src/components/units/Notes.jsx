import { useRef, useState } from 'react';
import { api } from '../../api/client.js';
import { toast } from '../../utils/toast.js';
import { lookOnly, useAuth } from '../../contexts/AuthContext.jsx';
import NoteText from '../NoteText.jsx';
import PageState from '../PageState.jsx';
import ReadOnly from '../ReadOnly.jsx';

const IST = { timeZone: 'Asia/Kolkata' };
const when = (iso) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: false, ...IST });
const day = (d) => new Date(`${d}T00:00:00+05:30`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', ...IST });
const thumb = (url) => url.replace('/upload/', '/upload/f_auto,q_auto,c_limit,w_600/');
const MAX = 10 * 1024 * 1024;

// The flat's notes (the Supply Closure Tracker's thread, with its words), oldest first. Add box only where the server says `can_post`.
// The thread (GET /api/notes/<id>: data, error, reload) is read by LeadTabs (UnitDropdown.jsx) when the flat opens, for the tab's count.
export default function Notes({ id, data, error, reload, onChange }) {
  const { user } = useAuth();
  const [text, setText] = useState('');
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(null);
  const [draft, setDraft] = useState('');
  const picker = useRef(null);
  if (!data || error) return <PageState error={error} label="Loading…" />;
  const done = () => { reload(); onChange?.(); };

  async function upload() {
    const t = await api.post('/api/notes/upload-ticket', {}, { toast: false });
    const form = new FormData();
    Object.entries(t.fields).forEach(([k, v]) => form.append(k, v));
    form.append('file', file);
    const res = await fetch(t.url, { method: 'POST', body: form });
    const r = await res.json();
    if (!res.ok) throw new Error(r.error?.message || 'Upload failed');
    return { url: r.secure_url, name: file.name, size: file.size, image: r.resource_type === 'image' && r.format !== 'pdf' };
  }

  async function post() {
    if (!text.trim() && !file) return;
    setBusy(true);
    try {
      await api.post(`/api/notes/${encodeURIComponent(id)}`, { note: text, attachment: file ? await upload() : undefined }, { toast: 'Note added' });
      setText(''); setFile(null); done();
    } catch (e) { if (!e.status) toast(e.message, 'error'); } finally { setBusy(false); }
  }

  async function save(n) {
    setBusy(true);
    try {
      await api.patch(`/api/notes/${n.id}`, { note: draft }, { toast: 'Note updated' });
      setEditing(null); done();
    } catch { /* the client has already shown the error */ } finally { setBusy(false); }
  }

  return (
    <>
      {data.notes.length === 0 && <div className="empty-state">No notes yet</div>}
      <ol className="ud-events">
        {data.notes.map((n) => (
          <li key={n.id} className="ud-note">
            <div><strong>{n.author_name}</strong><span className="muted"> · {n.source === 'imported' ? (n.note_date ? day(n.note_date) : 'undated') : when(n.created_at)}{n.updated_at && ' (edited)'}{n.source === 'imported' && [' · imported', n.kind, n.author_source].filter(Boolean).join(' · ').replace(' · imported · ', ' · imported ')}</span>
              {n.author_email && n.author_email.toLowerCase() === user.email.toLowerCase() && editing !== n.id && <> <button type="button" className="btn-link" onClick={() => { const why = lookOnly(user, 'units'); if (why) { toast(why); return; } setEditing(n.id); setDraft(n.note); }}>Edit</button></>}
            </div>
            {editing === n.id ? (
              <>
                <textarea rows={2} value={draft} onChange={(e) => setDraft(e.target.value)} />
                <div className="modal-actions">
                  <button type="button" className="btn-primary" disabled={busy || !draft.trim()} onClick={() => save(n)}>Save</button>
                  <button type="button" className="btn-link" onClick={() => setEditing(null)}>Cancel</button>
                </div>
              </>
            ) : (
              <>
                {!(n.attachment && n.attachment.name === n.note) && <div className="ud-remarks"><NoteText text={n.note} /></div>}
                {n.attachment && (n.attachment.image
                  ? <a href={n.attachment.url} target="_blank" rel="noreferrer"><img src={thumb(n.attachment.url)} alt={n.attachment.name} loading="lazy" /></a>
                  : <a className="city-chip" href={n.attachment.url} target="_blank" rel="noreferrer">{n.attachment.name}</a>)}
              </>
            )}
          </li>
        ))}
      </ol>
      {data.can_post && (
        <ReadOnly page="units"><div className="ud-note ud-add">
          <label htmlFor={`note-${id}`}>Add a note</label>
          <textarea id={`note-${id}`} rows={2} value={text} placeholder="Write a note… (Enter to send, Shift+Enter for new line)" onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (!busy) post(); } }} />
          <div className="modal-actions">
            <button type="button" className="btn-primary" disabled={busy || (!text.trim() && !file)} onClick={post}>{busy ? 'Sending…' : 'Send'}</button>
            <input ref={picker} type="file" hidden onChange={(e) => { const f = e.target.files[0]; if (f && f.size > MAX) { toast('File is over 10 MB', 'error'); e.target.value = ''; } else setFile(f || null); }} />
            <button type="button" className="btn-ghost" title="Attach a file (max 10 MB)" aria-label={file ? undefined : 'Attach a file'} onClick={() => picker.current.click()}>{file ? file.name : '📎'}</button>
            {file && <button type="button" className="btn-link" onClick={() => { setFile(null); picker.current.value = ''; }}>Remove</button>}
          </div>
        </div></ReadOnly>
      )}
    </>
  );
}
