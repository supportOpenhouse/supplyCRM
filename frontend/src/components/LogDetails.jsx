import { useState } from 'react';
import { formatDateShort, formatPrice, stageLabel } from '../utils/format.js';
import { IconCalendar, IconCheck, IconClose, IconEdit, IconLock, IconReload, IconRestore, IconTicket, IconToken, IconTrash, IconUser, IconUsers } from './icons.jsx';

// The Details cell of the combined Logs: one row's `details` in words. Direct and CP rows keep their old Logs pages' wording, by action.
// Every other app names its actions and categories its own way, so those go by the shape of `details` (the Supply Tracker's wording).

const isObj = (v) => v != null && typeof v === 'object' && !Array.isArray(v);
const has = (d, ...keys) => keys.some((k) => k in d);
const list = (v) => (Array.isArray(v) ? v : v ? [v] : []);
const words = (k) => String(k).replace(/_/g, ' ');
const dots = (...parts) => parts.filter(Boolean).join(' · ');
const count = (n, one, many = `${one}s`) => `${n ?? 0} ${n === 1 ? one : many}`;

// Any value as plain words: a nested object = "a: 1, b: 2", nothing = —, a code like not_approved without its underscores.
function text(v) {
  if (v == null || v === '' || v === 'null') return '—';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (Array.isArray(v)) return v.map(text).join(', ') || '—';
  if (isObj(v)) return Object.entries(v).map(([k, x]) => `${words(k)}: ${text(x)}`).join(', ') || '—';
  const s = String(v);
  if (/^\d{4}-\d\d-\d\d$/.test(s) || /^\d{4}-\d\d-\d\dT00:00:00(\.0+)?Z$/.test(s)) return formatDateShort(s.slice(0, 10));
  if (/^\d{4}-\d\d-\d\d[T ][\d:.]+(Z|[+-]\d\d:\d\d)$/.test(s)) {
    const at = new Date(s.replace(' ', 'T'));
    return `${formatDateShort(at)}, ${at.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' })}`;
  }
  if (/^(\[\]|\{\}|[[{]["{].*[\]}])$/s.test(s)) {       // Forms saves some lists as JSON text
    try { return text(JSON.parse(s)); } catch { return s; }
  }
  return /^[a-z]+(_[a-z]+)+$/.test(s) ? words(s) : s;
}

function More({ open, set, label = 'more' }) {
  return <button type="button" className="btn-link" style={{ padding: 0, fontSize: 'inherit' }} onClick={() => set(!open)}>{open ? 'less' : label}</button>;
}

function Val({ v }) {
  const [open, setOpen] = useState(false);
  if (v === 'hidden') return <span className="muted">hidden</span>;
  if (/^https?:\/\/\S+$/.test(v)) return <a href={v} target="_blank" rel="noreferrer">{v.replace(/^https?:\/\//, '').replace(/^([^/]+)\/.*(.{12})$/, '$1/…$2')}</a>;
  const s = text(v);
  if (s.length <= 180) return s;
  return <>{open ? s : `${s.slice(0, 180).trimEnd()}…`} <More open={open} set={setOpen} /></>;
}

function Lines({ items }) {
  const [open, setOpen] = useState(false);
  return <>{open ? items : items.slice(0, 5)}{items.length > 5 && <div className="det-sub"><More open={open} set={setOpen} label={`+${items.length - 5} more`} /></div>}</>;
}

const Sub = ({ children }) => <div className="det-sub">{children}</div>;
const Title = ({ icon: Icon, b, rest, children }) => <div><div className="det-change"><strong>{Icon && <Icon size={13} />} {b}</strong>{rest ? ` · ${rest}` : ''}</div>{children}</div>;

// before → after. A side that is undefined was not recorded: then only the other one is shown, never a made-up "—".
function Change({ from, to }) {
  if (from === 'hidden' && to === 'hidden') return <Val v="hidden" />;
  if (to === undefined) return <><span className="muted">was</span> <Val v={from} /></>;
  return (
    <>{from !== undefined && <><span className={from === 'hidden' ? '' : 'det-before'}><Val v={from} /></span><span className="det-arrow"> → </span></>}
      <span className={to === 'hidden' ? '' : 'det-after'}><Val v={to} /></span></>
  );
}

function KeyValues({ d }) {
  const items = Object.entries(d).map(([k, v]) => <div key={k} style={{ fontSize: 12 }}><span className="muted">{words(k)}:</span> <Val v={v} /></div>);
  return items.length ? <div><Lines items={items} /></div> : <span className="muted">—</span>;
}

// [field, before, after] lines: what really changed first; a value saved again as it was says so.
function Changes({ rows }) {
  const same = ([, a, b]) => a !== undefined && a !== 'hidden' && b !== undefined && text(a).trim() === text(b).trim();
  const items = [...rows].sort((a, b) => same(a) - same(b)).map(([k, a, b]) => (
    <div key={k} className="det-change">{words(k)}: {same([k, a, b]) ? <><Val v={b} /> <span className="muted">(no change)</span></> : <Change from={a} to={b} />}</div>
  ));
  return <Lines items={items} />;
}

const OLD = ['old', 'from', 'previous'];
const NEW = ['new', 'to'];
const pick = (d, keys) => d[keys.find((k) => k in d)];
const isPair = (v) => isObj(v) && has(v, ...OLD, ...NEW) && Object.keys(v).every((k) => [...OLD, ...NEW].includes(k));

// Every change a record holds under field names: {changes: {f: {old, new}}}, {f: {old, new}}, {from: {f}, to: {f}}, {old_f, new_f}.
function changesOf(d) {
  if (isObj(d.changes)) return Object.entries(d.changes).map(([k, c]) => (isPair(c) ? [k, pick(c, OLD), pick(c, NEW)] : [k, undefined, c]));
  const [a, b] = [pick(d, OLD), pick(d, NEW)];
  if (isObj(a) || isObj(b)) return [...new Set([...Object.keys(a || {}), ...Object.keys(b || {})])].map((k) => [k, a?.[k], b?.[k]]);
  return Object.keys(d).flatMap((k) => {
    if (isPair(d[k])) return [[k, pick(d[k], OLD), pick(d[k], NEW)]];
    const f = k.match(/^new_(.+)$/)?.[1];
    return f ? [[f, d[`old_${f}`] ?? d[`previous_${f}`], d[k]]] : [];
  });
}

const COMMENTS = { poc_comments: 'POC', rahool_comments: 'Rahool', prashant_comments: 'Prashant', manager_comments: 'Manager', pricing_comments: 'Pricing', notes: 'Note' };
const FIELDS = { followup_date: 'Followup date', token_approval: 'Token approval' };
const WHY = ['cancel_reason', 'reason', 'why', 'remark', 'note', 'error', 'auto', 'work'];

// Who it was about and why: under any change that says so.
const About = ({ d }) => (
  <>{(d.target_name || d.target_email) && <Sub>User: {d.target_name || d.target_email}</Sub>}
    {WHY.filter((k) => d[k]).map((k) => <Sub key={k}>{words(k).replace(/^./, (c) => c.toUpperCase())}: <Val v={d[k]} /></Sub>)}</>
);

const size = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

function Paper({ d }) {
  return (
    <div><div className="det-change"><strong>{d.paper || words(d.slot)}:</strong> {d.file_name || 'file'}{d.file_size ? ` (${size(d.file_size)})` : ''}</div>
      <Sub>{{ uploaded: `In the seller's app${d.verified ? ', verified' : ''} · confirmed by TMD`, failed: `Upload failed: ${d.error || 'unknown'}` }[d.stage] || 'Upload started'}</Sub></div>
  );
}

function Email({ d }) {
  const to = [...list(d.to), ...list(d.recipients)];
  return <Title b={d.subject}>{to.length > 0 && <Sub>To: <Val v={to} /></Sub>}{list(d.cc).length > 0 && <Sub>CC: <Val v={d.cc} /></Sub>}</Title>;
}

function WhatsApp({ d }) {
  const people = d.recipients || d.results;
  const failed = people.filter((r) => r.ok === false);
  return (
    <div><div className="det-change"><strong>Template:</strong> <code>{d.template}</code></div>
      <Sub>{count(people.length - failed.length, 'recipient')} sent{failed.length > 0 && `, ${failed.length} failed`}</Sub>
      <Sub><Val v={people.map((r) => `${r.ok === false ? '✗' : '✓'}\u00a0${r.name ?? r}`)} /></Sub></div>
  );
}

// The shapes the other apps write, first match wins.
function byShape(d, category) {
  if (d.paper || (d.slot && d.stage)) return <Paper d={d} />;
  if (d.subject) return <Email d={d} />;
  if (d.template && (d.recipients || d.results)) return <WhatsApp d={d} />;
  if (Array.isArray(d.to)) return <Title b="WhatsApp" rest={`${d.sent} of ${d.total} sent`}><Sub>To: <Val v={d.to} /></Sub>{list(d.failed).length > 0 && <Sub>Failed: <Val v={d.failed} /></Sub>}</Title>;
  const changes = changesOf(d);
  if (d.form_number) {
    return <div><div className="det-change"><strong>Form {d.form_number}</strong> {'is_draft' in d && <span className="muted">({d.is_draft ? 'Draft' : d.resubmitted ? 'Submitted again' : 'Submitted'})</span>}</div><Changes rows={changes} /><About d={d} /></div>;
  }
  if (typeof d.flagged === 'boolean') return <strong>{d.flagged ? '⚑ Flagged' : '⚐ Unflagged'}</strong>;
  if (changes.length) return <div><Changes rows={changes} /><About d={d} /></div>;
  if (d.field && 'value' in d) {
    // the only price logged this way is the Demand Dashboard's listing price, in lakhs
    const price = category === 'price' && d.value != null;
    return <div><div className="det-change"><strong>{words(d.field)}:</strong> <Change from={pick(d, OLD)} to={price ? formatPrice(Number(d.value) * 1e5) : d.value} /></div><About d={d} /></div>;
  }
  if (has(d, ...NEW) || (d.field && has(d, ...OLD))) {
    const label = COMMENTS[d.field] ? `${COMMENTS[d.field]}${d.field === 'notes' ? '' : ' comment'}` : FIELDS[d.field];
    return (
      <div>{label && <Sub>{label}</Sub>}
        <div className="det-change"><Change from={label && !pick(d, OLD) ? undefined : pick(d, OLD)} to={pick(d, NEW)} /></div>
        {!label && d.field && <Sub>Field: {words(d.field)}{d.source ? ` · Source: ${words(d.source)}` : ''}</Sub>}<About d={d} /></div>
    );
  }
  return <KeyValues d={d} />;
}

const by = (m) => (m.via === 'cron' ? 'auto-push' : 'by admin');
const ticket = (b) => () => <Title icon={IconTicket} b={b} />;

const DIRECT = {
  create: () => <span className="det-after">Created</span>,
  login: () => <span className="muted">Logged in</span>,
  visit_scheduled: (m) => <Title icon={IconCalendar} b="Visit scheduled" rest={[m.schedule_date && text(m.schedule_date), m.schedule_time].filter(Boolean).join(' ')}><Sub>{dots(m.field_exec_name && `Exec: ${m.field_exec_name}`, m.assigned_by_name && `By: ${m.assigned_by_name}`)}</Sub></Title>,
  visit_cancelled: (m) => <Title icon={IconClose} b={`Visit cancelled${m.target_stage ? ` → ${stageLabel(m.target_stage)}` : ''}`}>{m.reason && <Sub><Val v={m.reason} /></Sub>}</Title>,
  ai_call_ingested: (m) => <Title b={`AI call ${m.created ? 'received' : 'updated'}`} rest={m.owner_name}><Sub>{dots(...[m.outcome, m.lead_stage, m.call_tag].map((x) => x && words(x)))}</Sub></Title>,
  ai_call_converted: (m) => <Title b="AI call → lead" rest={dots(m.oh_id, m.owner_name)}><Sub>{dots(stageLabel(m.stage), m.assign_source === 'manual' ? 'RM picked' : 'auto-assigned', by(m))}</Sub></Title>,
  ai_call_convert_skipped: (m) => <Title b="AI call not added" rest={m.owner_name}><Sub>{m.reason || '—'} · {by(m)}</Sub></Title>,
  ticket_created: ticket('Ticket created'), ticket_reply: ticket('Ticket reply'), ticket_closed: ticket('Ticket closed'),
  assign_missing: (m) => <Title b="Auto-assign run"><Sub>{m.updated ?? 0} assigned · {m.remaining ?? 0} remaining</Sub></Title>,
  sync_run: (m) => <Title b="Sheet sync"><Sub>{dots(`${m.inserted ?? 0} new`, `${m.updated ?? 0} updated`, `${m.skipped ?? 0} skipped`, m.errors > 0 && count(m.errors, 'error'))}</Sub></Title>,
  pricing_sync_run: (m) => <Title b="Pricing sync" rest={m.source_sheet}><Sub>{m.inserted ?? 0} new · {m.fetched ?? 0} fetched</Sub></Title>,
  auto_provision: (m) => <Title icon={IconUser} b="Account auto-provisioned">{m.name && <Sub>{m.name}</Sub>}</Title>,
  bulk_stage_cleanup: (m) => <Title b="Bulk stage cleanup" rest={m.from_stage && m.to_stage && `${stageLabel(m.from_stage)} → ${stageLabel(m.to_stage)}`}><Sub>{dots(`${m.updated ?? 0} updated`, m.csv)}</Sub></Title>,
};

function Direct({ row }) {
  const { field, before_value: before, after_value: after, metadata } = row.details;
  const m = metadata || {};
  if (row.category === 'cp_match_scan') return <Title b="CP match scan" rest={`${m.total ?? '?'} rows`}><Sub>perfect {m.perfect ?? 0} · partial {m.partial ?? 0} · no match {m.no_match ?? 0}</Sub></Title>;
  if (row.category === 'supply_sync') return <Title b="Supply sync" rest={`${m.updated ?? 0} updated`}><Sub>{m.matched ?? 0} matched of {m.source_rows ?? 0} source rows</Sub></Title>;
  if (row.action === 'scope_change') {
    return (
      <Title b={`${{ cities: 'City', micro_market: 'Micro-market', society: 'Society' }[field] || field} scope`} rest={m.user_name}>
        {m.added?.length > 0 && <Sub><span className="det-after">+ <Val v={m.added} /></span></Sub>}
        {m.removed?.length > 0 && <Sub><span className="det-before">− <Val v={m.removed} /></span></Sub>}
      </Title>
    );
  }
  if (row.action === 'note_added') return <div><div className="det-change"><strong>Note added</strong>{m.author_name && <span className="det-sub"> by {m.author_name}</span>}</div>{after && <div className="det-after det-note-body"><Val v={after} /></div>}</div>;
  if (field && (before != null || after != null)) {
    const show = field === 'stage' ? stageLabel : (v) => v;
    return (
      <div><div className="det-change"><Change from={show(before)} to={show(after)} /></div>
        <Sub>Field: <code>{field}</code></Sub>
        {field === 'assigned_rm_ids' && has(m, 'mgr_before', 'mgr_after') && <Sub>Manager: {m.mgr_before ?? '—'} → {m.mgr_after ?? '—'}</Sub>}</div>
    );
  }
  return DIRECT[row.action]?.(m) ?? <KeyValues d={m} />;
}

const Cp = ({ icon: Icon, children }) => <span>{Icon && <><Icon size={13} style={{ verticalAlign: '-2px' }} /> </>}{children}</span>;
const To = ({ children }) => <> → <b>{children}</b></>;
const said = (t) => t && <> · <Val v={t} /></>;
const event = (d) => <span><Val v={d.text || d.to} /></span>;

const CP = {
  system: event, comment: event, media_shared: event, visit_requested: event, counter_offer: event,
  status_change: (d) => <span>Status <Change from={d.from} to={d.to} />{said(d.to_reason || d.text)}</span>,
  status_change_bulk: (d) => <span>Bulk status<To>{d.to}</To> · {d.updated ?? 0} updated{d.skipped_same_status ? `, ${d.skipped_same_status} skipped` : ''}</span>,
  comment_added: (d) => <span>Note: <Val v={d.text} /></span>,
  submission_edited: (d) => <Cp icon={IconEdit}>Edited: <Val v={list(d.changes).slice(0, 3).join('; ')} />{d.changes?.length > 3 ? ` +${d.changes.length - 3} more` : ''}</Cp>,
  submission_created: (d) => <Cp icon={IconCheck}>{dots('Submission created', d.initial_status)}</Cp>,
  submission_created_on_behalf: (d) => <Cp icon={IconCheck}>{dots(`Submitted on behalf of ${d.target_cp_name}`, d.submitted_by_name && `by ${d.submitted_by_name}`)}</Cp>,
  cp_sheet_update: (d) => {
    const parts = Object.entries(d.fields || {}).filter(([, n]) => n).map(([k, n]) => `${words(k)} ×${n}`);
    return <Cp icon={IconUsers}>CP sheet sync: {count(d.updated, 'CP')} updated{parts.length ? ` (${parts.join(', ')})` : ''}</Cp>;
  },
  submission_cp_changed: (d) => <Cp icon={IconUsers}>CP changed: {d.from_cp_name} ({d.from_cp_code})<To>{d.to_cp_name}</To> ({d.to_cp_code})</Cp>,
  submission_deleted: () => <Cp icon={IconTrash}>Submission deleted</Cp>,
  submission_withdrawn: () => <Cp icon={IconRestore}>Withdrawn by CP</Cp>,
  asking_price_updated: (d) => <span>Asking price <Change from={formatPrice(d.old)} to={formatPrice(d.new)} /></span>,
  counter_offer_sent: (d) => <Cp icon={IconToken}>Counter offer sent: <b>{formatPrice(d.price_rupees)}</b></Cp>,
  counter_offer_broker_countered: (d) => <Cp icon={IconToken}>CP countered: <b>{formatPrice(d.counter_price)}</b>{said(d.comment)}</Cp>,
  counter_offer_accepted: (d) => <Cp icon={IconCheck}>Counter offer accepted{said(d.comment)}</Cp>,
  counter_offer_rejected: (d) => <Cp icon={IconClose}>Counter offer rejected{said(d.comment)}</Cp>,
  visit_scheduled: (d) => <Cp icon={IconCalendar}>Visit scheduled {text(d.schedule_date)} {d.schedule_time}{d.field_exec_name ? ` with ${d.field_exec_name}` : ''}</Cp>,
  visit_scheduled_bulk: (d) => <Cp icon={IconCalendar}>Bulk visit scheduled · {d.n_scheduled ?? 0} scheduled, {d.n_already_scheduled ?? 0} already set</Cp>,
  cp_visit_requested: (d) => <Cp icon={IconCalendar}>{dots('CP requested a visit', `${text(d.date)} ${d.slot || ''}`, d.rm_name)}</Cp>,
  cp_media_shared: (d) => <span>Media shared · {count(list(d.photos).length, 'photo')}, {count(list(d.videos).length, 'video')}</span>,
  cp_media_deleted: () => <Cp icon={IconTrash}>Video removed</Cp>,
  cp_rm_changed: (d) => <Cp icon={IconReload}>CP&apos;s RM changed{d.new_rm_id && <To>RM #{d.new_rm_id}</To>}</Cp>,
  cp_rm_changed_bulk: (d) => <Cp icon={IconReload}>Bulk RM reassign<To>{d.target_rm_name}</To> · {count(d.reassigned, 'CP')}</Cp>,
  listing_rm_set: (d) => <Cp icon={IconReload}>Listing RM override<To>{d.target_rm_name}</To></Cp>,
  listing_rm_cleared: () => <Cp icon={IconReload}>Listing RM override cleared</Cp>,
  listing_rm_set_bulk: (d) => <Cp icon={IconReload}>Bulk listing RM override<To>{d.target_rm_name}</To> · {count(d.updated_count, 'listing')}</Cp>,
  listing_rm_cleared_bulk: (d) => <Cp icon={IconReload}>Bulk listing RM override cleared · {count(d.updated_count, 'listing')}</Cp>,
  society_rm_mapping_set: (d) => <span>{d.society_name || 'Society'} mapped<To>{d.rm_name}</To></span>,
  society_rm_mapping_set_bulk: (d) => <span>{count(d.society_count, 'society', 'societies')} mapped<To>{d.rm_name}</To></span>,
  cp_note_added: (d) => <span>CP note: <Val v={d.text} /></span>,
  cp_note_deleted: () => <Cp icon={IconTrash}>CP note deleted</Cp>,
  staff_user_added: (d) => <Cp icon={IconUser}>Staff user added: {d.name} ({d.role})</Cp>,
  force_logout_user: () => <Cp icon={IconLock}>Force-logged-out</Cp>,
  force_logout_all: (d) => <Cp icon={IconLock}>Force-logged-out all · {count(d.admins, 'admin')}, {count(d.rms, 'RM')}</Cp>,
  cp_impersonation_started: (d) => <span>{dots('Viewed as CP', d.impersonated_by_name && `by ${d.impersonated_by_name}`)}</span>,
  ticket_created: (d) => <Cp icon={IconTicket}>Ticket &quot;{d.title}&quot; raised<To>RM #{d.assigned_rm_id}</To>{d.submission_id ? ` on submission #${d.submission_id}` : ''}</Cp>,
  ticket_reply: (d) => <span>Ticket reply: <Val v={d.body} /></span>,
  ticket_closed: (d) => <Cp icon={IconCheck}>Ticket #{d.ticket_id} closed</Cp>,
};

export default function LogDetails({ row }) {
  const d = row.details;
  if (d == null || d === '') return <span className="muted">—</span>;
  if (!isObj(d)) return <Val v={d} />;
  if (row.app === 'Direct') return <Direct row={row} />;
  return (row.app === 'CP' && CP[row.action]?.(d)) || byShape(d, row.category);
}
