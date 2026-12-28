import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client.js';
import { formatDateShort } from '../../utils/format.js';
import useGet from '../../utils/useGet.js';
import ReadOnly from '../ReadOnly.jsx';

// The Supply Closure Tracker's Mails and Seller App sections (api/boxes.py), as tabs of a flat (LeadTabs in UnitDropdown.jsx).
// Non-LEGACY flats only. Only TMD links over https are followed or opened.
const safe = (url) => (typeof url === 'string' && url.startsWith('https://') ? url : null);
const when = (iso) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: '2-digit', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
const sender = (from) => String(from || '').match(/^\s*"?([^"<]+?)"?\s*<([^>]+)>/)?.[1] || from;   // the Tracker's mailSender: the name, else the address

// The flat's token and Deal Terms mails (GET /api/boxes/<id>/mails, read by LeadTabs when the flat opens).
// A thread that was sent but can't be read is said so; one not sent yet is left out (as the Tracker).
export function Mails({ data, error }) {
  if (error) return <div className="note-error">{error}</div>;
  if (!data) return <div className="empty-state">Loading…</div>;
  const missing = data.threads.filter((t) => !t.found && t.reason !== 'Not sent yet');
  return (
    <>
      {missing.map((t) => <div key={t.kind} className="muted">{t.label}: {t.reason}</div>)}
      {!data.messages.length ? <div className="empty-state">No mails found</div> : <MailViewer messages={data.messages} />}
    </>
  );
}

// One mail at a time, newest first shown: arrows, ← → keys, a touch swipe or a sideways trackpad swipe move between them.
function MailViewer({ messages }) {
  const n = messages.length;
  const [i, setI] = useState(n - 1);
  const touch = useRef(null);
  const wheel = useRef(0);
  useEffect(() => setI(n - 1), [n]);
  const go = (d) => setI((x) => Math.min(n - 1, Math.max(0, x + d)));
  const m = messages[i];
  function onWheel(e) {           // trackpad sideways swipe; one step per gesture
    if (Math.abs(e.deltaX) <= Math.abs(e.deltaY) || Math.abs(e.deltaX) < 30) return;
    const now = Date.now();
    if (now - wheel.current < 450) return;
    wheel.current = now;
    go(e.deltaX > 0 ? 1 : -1);
  }
  return (
    <div className="bx-mails" tabIndex={0} aria-label="Mails"
      onKeyDown={(e) => { if (e.key === 'ArrowLeft') go(-1); if (e.key === 'ArrowRight') go(1); }}
      onTouchStart={(e) => { touch.current = e.touches[0].clientX; }}
      onTouchEnd={(e) => { const dx = e.changedTouches[0].clientX - (touch.current ?? 0); if (Math.abs(dx) > 50) go(dx < 0 ? 1 : -1); touch.current = null; }}
      onWheel={onWheel}>
      <div className="bx-mail-nav">
        <button type="button" className="btn-ghost" disabled={i === 0} onClick={() => go(-1)} aria-label="Older mail">‹</button>
        <span className="muted">{i + 1} / {n}</span>
        <button type="button" className="btn-ghost" disabled={i === n - 1} onClick={() => go(1)} aria-label="Newer mail">›</button>
      </div>
      <article className="bx-mail" key={i}>
        <header className="bx-mail-head">
          <div className="note-meta"><span className="chip">{m.threadLabel}</span> <strong>{m.subject || '(no subject)'}</strong></div>
          <div className="note-time">{m.from && <strong>{sender(m.from)}</strong>}{m.from && m.date ? ' · ' : ''}{m.date && when(m.date)}</div>
          {m.to && <div className="note-time">To: {m.to}</div>}
          {m.cc && <div className="note-time">Cc: {m.cc}</div>}
        </header>
        <div className="note-text bx-mail-body">{m.body}</div>
        {m.attachments.length > 0 && <footer className="note-time bx-mail-foot">Attachments: {m.attachments.join(', ')}</footer>}
      </article>
    </div>
  );
}

const SLOTS = ['sale_deed', 'builder_agreement', 'allotment_letter', 'parking_allotment', 'possession_letter', 'loan_statement', 'maintenance_bill',
  'electricity_bill', 'property_tax', 'additional_documents', 'maintenance_proof', 'electricity_proof'];   // tmd_supply.UPLOAD_SLOTS
const MAX = 30 * 1024 * 1024;
const TYPES = { pdf: 'application/pdf', jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png' };
const STEP = { done: 'done', current: 'now' };
const fileName = (n) => { const s = String(n || 'File').replace(/^migrated_from_website_doc_\d+_/, ''); try { return decodeURIComponent(s); } catch { return s; } };

// A fresh short-lived link per open (D11): the tab opens inside the click so it isn't blocked, then goes to the link.
function openKyc(id, n) {
  const w = window.open('', '_blank');
  api.get(`/api/boxes/${encodeURIComponent(id)}/seller-app/kyc/${n}`, { silent: true })
    .then((r) => {
      const url = safe(r.url);
      if (!url) throw new Error("Couldn't open the file");
      if (w) { w.opener = null; w.location = url; } else window.open(url, '_blank', 'noopener');
    })
    .catch((e) => { if (w) w.close(); window.alert(e.message || "Couldn't open the file"); });
}

// Ticket from us, the file straight to TMD, then TMD's receipt back to us (or the failure, once it reached TMD).
async function upload(id, slot, label, file) {
  const ext = String(file.name || '').split('.').pop().toLowerCase();
  const type = TYPES[ext] || (['application/pdf', 'image/jpeg', 'image/png'].includes(file.type) ? file.type : '');
  if (!type) { window.alert('Only PDF, JPG or PNG files'); return false; }
  if (file.size > MAX) { window.alert('The file must be at most 30 MB'); return false; }
  if (!window.confirm(`Upload ${file.name} as the seller's ${label}?\n\nIt shows in their app as verified, so they aren't asked for it again. Legal can still flag it in TMD.`)) return false;
  const base = `/api/boxes/${encodeURIComponent(id)}/seller-app`;
  const t = await api.post(`${base}/upload`, { slot, file_name: file.name, file_size: file.size }).catch(() => null);  // the client has shown the error
  if (!t) return false;
  let out;
  const to = safe(t.upload_url);
  if (!to) { window.alert("The upload couldn't be started: TMD's address isn't https"); return false; }
  try {
    const fd = new FormData();
    fd.append('ticket', t.ticket);
    fd.append('file', new Blob([file], { type }), file.name);
    const r = await fetch(to, { method: 'POST', body: fd });
    out = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(out.error || `The upload failed (${r.status})`);
  } catch (e) {
    const msg = e instanceof TypeError || !e?.message ? 'The upload failed. Check the connection and try again.' : e.message;
    api.post(`${base}/failed`, { slot, file_name: file.name, file_size: file.size, failed: msg }, { silent: true }).catch(() => {});
    window.alert(msg);
    return false;
  }
  await api.post(`${base}/receipt`, { receipt: out.receipt }, { toast: `${label} uploaded` }).catch(() => {});
  return true;
}

function Papers({ id, papers, group, title, canUpload, reload }) {
  const [busy, setBusy] = useState(null);
  const rows = (papers || []).filter((p) => p.group === group);
  if (!rows.length) return null;
  const pick = (p) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png';
    input.onchange = () => {
      if (!input.files?.[0]) return;
      setBusy(p.slot);
      upload(id, p.slot, p.label, input.files[0]).then((ok) => { setBusy(null); if (ok) reload(); });
    };
    input.click();
  };
  return (
    <>
      <h4>{title}</h4>
      <table className="data-table bx-papers">
        <tbody>
          {rows.map((p) => (
            <tr key={p.slot || p.label}>
              <td>{p.label}</td>
              <td><span className="chip">{p.status_label || p.status}</span>{p.reason && <div className="note-error">{p.reason}</div>}</td>
              <td className="bx-files">
                {!p.files?.length ? <span className="muted">No file</span> : p.files.map((f, i) => (
                  <div key={i} className="bx-file">
                    {safe(f.url) ? <a className="inv-link" href={safe(f.url)} target="_blank" rel="noopener noreferrer">{fileName(f.name)}</a> : fileName(f.name)}
                    <div className="muted">{f.source === 'staff' ? 'added by Openhouse' : 'uploaded'}{f.uploaded_at ? ` ${formatDateShort(f.uploaded_at)}` : ''}</div>
                  </div>
                ))}
                {canUpload && SLOTS.includes(p.slot) && (busy === p.slot ? <div className="muted">Uploading…</div>
                  : <ReadOnly page="units"><button type="button" className="btn-ghost" disabled={!!busy} onClick={() => pick(p)}>Upload</button></ReadOnly>)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

export function SellerAppBox({ id }) {
  const { data: d, error, reload } = useGet(`/api/boxes/${encodeURIComponent(id)}/seller-app`, true);
  if (error) return <div className="note-error">{error}</div>;
  if (!d) return <div className="empty-state">Loading…</div>;
  const canUpload = d.can_upload && d.on_app && !d.ended;
  return (
    <>
      <div className="muted">
        <span className="chip">{d.ended ? 'Deal ended' : d.on_app ? `On the app${d.on_app_since ? ` since ${formatDateShort(d.on_app_since)}` : ''}` : 'Not on the app yet'}</span>
      </div>
      <p><strong>Where the seller is:</strong> {d.summary}</p>
      {d.last_seller_action && <div className="muted">Last seen in the app: {d.last_seller_action.action}, {formatDateShort(d.last_seller_action.at)}</div>}
      {d.has_deal && (
        <>
          {d.steps?.length > 0 && (
            <>
              <h4>Steps</h4>
              <ol className="un-steps bx-steps">
                {d.steps.map((s) => <li key={s.label} className={STEP[s.state] || ''}><strong>{s.label}</strong>{s.detail && <small>{s.detail}</small>}</li>)}
              </ol>
            </>
          )}
          {d.papers_error ? <div className="note-error">Papers couldn’t be loaded: {d.papers_error}</div>
            : !d.papers?.length && <><h4>Papers</h4><div className="muted">{d.on_app ? 'No papers yet' : 'Papers show once the home is on the Seller App'}</div></>}
          <Papers id={id} papers={d.papers} group="property" title="Property papers" canUpload={canUpload} reload={reload} />
          <Papers id={id} papers={d.papers} group="handover" title="Handover papers" canUpload={canUpload} reload={reload} />
          {d.not_copied?.length > 0 && (
            <>
              <h4>Not copied from the website</h4>
              <div className="muted">The seller uploaded these on the website, but they couldn’t be copied into the app. Ask the seller to upload them in the app.</div>
              {d.not_copied.map((n, i) => <div key={i}>{n.label}: {safe(n.url) ? <a className="inv-link" href={safe(n.url)} target="_blank" rel="noopener noreferrer">{n.name}</a> : n.name}</div>)}
            </>
          )}
          <h4>Co-owner KYC</h4>
          {!d.kyc ? <div className="muted">No co-owner, so no KYC in the app</div> : (
            <>
              <div>{d.kyc.co_owner || 'Co-owner'} <span className="chip">{d.kyc.status_label || d.kyc.status}</span>{d.kyc.submitted_at && <span className="muted"> submitted {formatDateShort(d.kyc.submitted_at)}</span>}</div>
              {d.kyc.status === 'fix_needed' && d.kyc.fix_reason && <div className="note-error">Fix asked: {d.kyc.fix_reason}</div>}
              {!d.kyc.files?.length ? <div className="muted">No files uploaded yet</div> : (
                <>
                  <div className="ud-links">{d.kyc.files.map((f) => <button key={f.id} type="button" className="btn-ghost" title={f.filename || ''} onClick={() => openKyc(id, Number(f.id))}>{f.label}</button>)}</div>
                  <div className="muted">Opens for 5 minutes. Each open is recorded.</div>
                </>
              )}
            </>
          )}
        </>
      )}
    </>
  );
}
