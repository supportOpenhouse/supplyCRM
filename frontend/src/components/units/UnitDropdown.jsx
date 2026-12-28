import { Fragment, lazy, Suspense, useState } from 'react';
import { Link } from 'react-router-dom';
import { formatDateShort, formatPrice, variation } from '../../utils/format.js';
import useGet from '../../utils/useGet.js';
import PageState from '../PageState.jsx';
import PhotoStrip from '../PhotoStrip.jsx';
import SlideTabs from '../SlideTabs.jsx';
import SlideText from '../SlideText.jsx';
import { flatName, statusColor } from './bits.jsx';
import { Mails, SellerAppBox } from './Boxes.jsx';
import FieldEdits, { StatusField } from './FieldEdits.jsx';
import FollowUp from './FollowUp.jsx';
import NoteText from '../NoteText.jsx';
import ReadOnly from '../ReadOnly.jsx';
import Notes from './Notes.jsx';

const EditProperty = lazy(() => import('./EditProperty.jsx'));
const IST = { timeZone: 'Asia/Kolkata' };
const dayOf = (iso) => new Date(iso).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', ...IST });
const timeOf = (iso) => new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', ...IST });
const sqft = (v) => (v ? `${Math.round(v).toLocaleString('en-IN')} sqft` : '—');
const perSqft = (price, area) => (price && area ? `₹${Math.round(price / area).toLocaleString('en-IN')}` : '—');
const list = (...xs) => xs.flat().filter(Boolean).join(', ');
const KIND = { call: 'Call', note: 'Comment', stage: 'Update' };
const gap = (ask, price) => (ask ? variation(ask, price)?.label : null);
const near = (area, own) => !!(area && own) && Math.abs(area - own) <= own * 0.1;      // the flat's own size band

const Fields = ({ rows }) => (
  <div className="ud-fields">{rows.map(([label, value]) => <div key={label}><span className="field-lbl">{label}</span><SlideText className="ud-val">{value || '—'}</SlideText></div>)}</div>
);

function Pills({ items, value, onPick, label }) {
  return (
    <SlideTabs className="city-tabs ud-pills" role="group" aria-label={label}>
      {items.map(([k, l, n]) => <button key={k} type="button" aria-pressed={value === k} className={value === k ? 'tab tab-active' : 'tab'} onClick={() => onPick(k)}>{l}{n != null && ` · ${n}`}</button>)}
    </SlideTabs>
  );
}

function Events({ items, empty }) {
  if (!items.length) return <div className="empty-state">{empty}</div>;
  return (
    <ol className="ud-events">
      {items.map((e, i) => {
        const day = dayOf(e.at);
        return (
          <Fragment key={`${e.at}-${i}`}>
            {(i === 0 || dayOf(items[i - 1].at) !== day) && <li className="ud-day">{day}</li>}
            <li className="ud-event">
              <span className="muted">{timeOf(e.at)}</span>
              <strong>{KIND[e.kind]}</strong>
              <span className={e.kind === 'call' ? (e.ok ? 'an-good' : 'an-bad') : ''}>{e.kind === 'note' ? <NoteText text={e.text} /> : [e.kind === 'call' && e.title === 'Call' ? null : e.title, e.text].filter(Boolean).join(': ')}</span>
              <span className="muted">{[e.who, e.source].filter(Boolean).join(' · ')}</span>
            </li>
          </Fragment>
        );
      })}
    </ol>
  );
}

function Calls({ u }) {
  const calls = u.activity.filter((e) => e.kind === 'call');
  const ok = calls.filter((e) => e.ok).length;
  return (
    <>
      {calls.length > 0 && <Fields rows={[['Calls', String(calls.length)], ['Connected', String(ok)], ['Not connected', String(calls.length - ok)], ['Last call', formatDateShort(calls[0].at)]]} />}
      <Events items={calls} empty="No calls with the seller." />
    </>
  );
}

function Details({ u }) {
  const cp = u.sources.find((s) => s.cp_code);
  const { poc, followup } = u.tk || { poc: u.owner, followup: u.follow_up };      // no Forms record yet (full page only): the lead's own
  return (
    <Fields rows={[
      [u.cp_contact ? 'Contact (not the seller)' : 'Seller Name', u.seller], ['Phone', u.phone], ['Source', u.channels.join(', ') || 'CP'], ['CP Name', cp && `${cp.cp_name} (${cp.cp_code})`],
      ['POC', poc], ['Status', u.status || '—'], ['Society', u.society], ['Tower · Unit No.', flatName(u)],
      ['Config · Area (in Sqft)', [u.bhk && `${u.bhk} BHK`, u.area && sqft(u.area)].filter(Boolean).join(' · ')], ['Floor', u.floor], ['Ask', formatPrice(u.ask)], ['OH Price', formatPrice(u.oh_price)],
      ['Ask vs OH Price', gap(u.ask, u.oh_price)], ['Followup Date', followup && formatDateShort(followup)], ['Location', list(u.society_info.locality, u.city)], ['Created', formatDateShort(u.opened_at)],
    ]} />
  );
}

const Qualification = ({ u }) => (
  <Fields rows={[['Ask', formatPrice(u.ask)], ['Where the seller lives', u.seller_lives], ['Occupancy', u.occupancy], ['Registry', u.registry]]} />
);

function Grid({ cols, rows, empty }) {
  if (!rows.length) return <div className="empty-state">{empty}</div>;
  return (
    <div className="an-table-wrap">
      <table className="data-table un-strict">
        <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{rows.map((r) => <tr key={r.key} className={r.on ? 'src-on' : ''}>{r.cells.map((c, i) => <td key={cols[i]}><SlideText>{c ?? '—'}</SlideText></td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function Society({ u, tab }) {
  const { sizes, homes, locality, possession_year: year } = u.society_info;
  // The price row behind the OH price: same size of home, nearest area. Without a match there is nothing to compare with.
  const row = u.oh_price ? sizes.filter((s) => s.bhk === u.bhk).reduce((a, b) => (!a || Math.abs(b.area - u.area) < Math.abs(a.area - u.area) ? b : a), null) : null;
  return (
    <>
      {tab === 'price' && <Fields rows={[
        ['Selling price', row && formatPrice(row.price)], ['Selling rate / sq ft', row && perSqft(row.price, row.area)], ['OH Price', formatPrice(u.oh_price)], ['Priced size', row && sqft(row.area)],
        ['Ask', formatPrice(u.ask)], ['Ask vs OH Price', gap(u.ask, u.oh_price)], ['Ask vs selling', row && gap(u.ask, row.price)], ['Tier', u.tier && `L${u.tier}`],
        ['Location', locality], ['Micromarket', u.micro_market], ['Possession year', year && String(year)],
      ]} />}
      {tab === 'sizes' && <Grid empty="This society is not on the price list." cols={['Config', 'Size', 'Selling', 'Selling / sq ft', 'OH Price', 'Our homes']}
        rows={sizes.map((s) => ({ key: `${s.bhk}-${s.area}-${s.price}`, on: near(s.area, u.area), cells: [`${s.bhk} BHK`, sqft(s.area), formatPrice(s.price), perSqft(s.price, s.area), formatPrice(s.acq_price), String(homes.filter((h) => near(h.area, s.area)).length)] }))} />}
      {tab === 'homes' && <Grid empty="We have no homes in this society." cols={['Home', 'Config', 'Size', 'Floor', 'Exit facing', 'Price', 'Price / sq ft', 'Status', 'Listed']}
        rows={homes.map((h) => ({ key: h.uid, on: near(h.area, u.area), cells: [[h.tower, h.unit].filter(Boolean).join('-') || h.uid, h.bhk && `${h.bhk} BHK`, sqft(h.area), h.floor || '—', h.facing, formatPrice(h.price), perSqft(h.price, h.area), h.status, h.listed_at ? formatDateShort(h.listed_at) : '—'] }))} />}
    </>
  );
}

function Visit({ u }) {
  const r = u.report;
  const v = u.visits.find((x) => x.ref === r?.uid) || u.visits[0];
  const n = (x) => (x == null ? null : String(x));
  return (
    <>
      <Fields rows={[
        ['Visit', [formatDateShort(v.visit_date), v.visit_time].filter(Boolean).join(', ')], ['Field Exec', v.field_exec], ['Forms ID', v.ref], ['Report', r ? `Submitted ${formatDateShort(r.at)}` : 'Not submitted yet'],
        ...(r ? [
          ['Toilets', n(r.bathrooms)], ['Balconies', n(r.balconies)], ['Extra rooms', list(r.extra_area || [])], ['Gas pipeline', r.gas_pipeline], ['Parking', r.parking], ['Furnishing', r.furnishing],
          ['Furnishing details', list(r.furnishing_details || [])], ['Exit Facing', r.exit_facing], ['Lifts', n(r.total_lifts)], ['Floors in tower', n(r.total_floors_tower)], ['Flats per floor', n(r.total_flats_floor)], ['Carpet area', r.carpet_area ? sqft(r.carpet_area) : null],
          ...r.balcony_details.map((b, i) => [`Balcony ${i + 1}`, [b.attached_to, b.facing, b.view].filter(Boolean).join(' · ')]),
        ] : []),
      ]} />
      {r?.visit_remarks && <p className="ud-remarks">{r.visit_remarks}</p>}
      {r?.video_link && <div className="ud-links"><a className="city-chip" href={r.video_link} target="_blank" rel="noreferrer">▶ Video/Photos</a></div>}
      {r?.photos.length > 0 && <PhotoStrip photos={r.photos} />}
      {!r?.photos?.length && <p className="ud-remarks muted">Visit not completed — no images available</p>}
      {u.visits.length > 1 && <Grid cols={['Forms ID', 'Visit', 'Field Exec', 'POC', 'Status']} rows={u.visits.map((x) => ({ key: x.ref, on: x.ref === v.ref,
        cells: [x.ref, formatDateShort(x.visit_date), x.field_exec, x.owner, <><span className="stage-dot" style={{ background: statusColor(x.status) }} />{x.status || '—'}</>] }))} />}
    </>
  );
}

// Status, Followup Date and Edit (u.edit: who gets it), on any flat with a Forms record: in the dropdown's tool row, and beside the flat's name on its full page.
export function LeadTools({ u, onChange }) {
  const [editing, setEditing] = useState(false);
  if (!u.linked?.visit) return null;
  return (
    <div className="ud-tools">
      <ReadOnly page="units"><StatusField id={u.id} onChange={onChange} /></ReadOnly>
      <ReadOnly page="units"><label className="muted">Followup Date <FollowUp id={u.id} onChange={onChange} /></label></ReadOnly>
      {u.edit && <button type="button" className="btn-ghost" onClick={() => setEditing(true)}>Edit</button>}
      {editing && <Suspense fallback={null}><EditProperty u={u} onClose={() => setEditing(false)} onSaved={onChange} /></Suspense>}
    </div>
  );
}

// A flat's lead as tabs, with the Supply Closure Tracker's edits: under a row of the Supply Tracker list (UnitDropdown below), and on the
// flat's full page (pages/UnitPage.jsx), which adds its own two: `overview` (called with a way to go to another tab) and `closure`.
// `lead` = useGet of /api/units/<id>. The dropdown's tool row sits in one place on every tab.
export function LeadTabs({ id, lead: { data: u, error, reload }, onChange, overview, closure }) {
  const [tab, setTab] = useState(overview ? 'overview' : 'timeline');
  const [kind, setKind] = useState('all');                  // the Timeline filter
  const [view, setView] = useState('price');                // Society & pricing: Pricing / Sizes in society / Our inventory
  const visit = u?.linked?.visit;                          // the flat's current Forms record: notes and edits go on it
  const forms = !!visit && !visit.startsWith('LEGACY-');   // the Tracker shows Mails / Seller App on non-legacy rows only
  // both read when the row opens (the Tracker does too): the notes thread (its count is on the tab), and the mails, whose tab
  // shows only when the answer has a mail thread
  const notes = useGet(!u || visit ? `/api/notes/${encodeURIComponent(id)}` : null, true);
  const mails = useGet(forms ? `/api/boxes/${encodeURIComponent(id)}/mails` : null, true);
  if (!u || error) return <PageState error={error} label="Loading the lead" />;
  const changed = () => { reload(); onChange?.(); };        // an edit: the lead and the list read again
  const open = (k) => { if (k !== tab) { setKind('all'); setView('price'); } setTab(k); };
  const count = (k) => u.activity.filter((e) => e.kind === k).length;
  const TABS = [
    ...(overview ? [['overview', 'Overview']] : []),
    ['timeline', 'Timeline'], ['details', 'Lead details'], ['qual', 'Qualification'], ['calls', 'Call trail', count('call')], ['society', 'Society & pricing'],
    ...(u.visits.length ? [['visit', 'Visit report']] : []), ...(visit ? [['notes', 'Notes', notes.data?.notes.length || null]] : []),   // the Tracker's "Notes {n}"
    ...(closure ? [['closure', 'Closure']] : []), ...(visit ? [['edits', 'Closure edits']] : []), ...(forms ? [['seller', 'Seller App']] : []),
    ...(mails.error || mails.data?.has_mail_thread ? [['mails', 'Mails', mails.data?.messages.length || null]] : []),   // last: it appears after its read, and no other tab moves
  ];
  const pills = tab === 'timeline' || tab === 'society';
  const section = (
    <>
      {tab === 'timeline' && <Events items={kind === 'all' ? u.activity : u.activity.filter((e) => e.kind === kind)} empty="Nothing here yet." />}
      {tab === 'details' && <Details u={u} />}
      {tab === 'qual' && <Qualification u={u} />}
      {tab === 'calls' && <Calls u={u} />}
      {tab === 'society' && <Society u={u} tab={view} />}
      {tab === 'visit' && <Visit u={u} />}
      {tab === 'notes' && <Notes id={u.id} data={notes.data} error={notes.error} reload={notes.reload} onChange={changed} />}
      {tab === 'edits' && <ReadOnly page="units"><FieldEdits id={u.id} onChange={changed} /></ReadOnly>}
      {tab === 'seller' && <SellerAppBox id={u.id} />}
      {tab === 'mails' && <Mails data={mails.data} error={mails.error} />}
    </>
  );
  return (
    <>
      <div className={overview ? 'ud-head un-tabs' : 'ud-head'}><Pills label="Lead sections" items={TABS} value={tab} onPick={open} /></div>
      {/* a tab's own pills share the tool row: the Timeline filter, Society & pricing's views */}
      {(pills || !overview) && (
        <div className={pills ? 'ud-head' : 'ud-head ud-head-end'}>
          {tab === 'society' && <Pills label="Society and pricing" value={view} onPick={setView}
            items={[['price', 'Pricing'], ['sizes', 'Sizes in society', u.society_info.sizes.length], ['homes', 'Our inventory', u.society_info.homes.length]]} />}
          {tab === 'timeline' && <Pills label="Filter timeline" value={kind} onPick={setKind} items={[['all', 'ALL', u.activity.length], ['call', 'Calls', count('call')], ['note', 'Comments', count('note')], ['stage', 'Stages & updates', count('stage')]]} />}
          {!overview && <><LeadTools u={u} onChange={changed} /><Link className="btn-link" to={`/units/${u.id}`}>Open full page</Link></>}
        </div>
      )}
      {tab === 'overview' ? overview(open) : tab === 'closure' ? closure : overview ? <div className="card-block ud un-lead">{section}</div> : section}
    </>
  );
}

// What drops down under a flat in the Supply Tracker list.
export default function UnitDropdown({ id, onChange }) {
  const lead = useGet(`/api/units/${encodeURIComponent(id)}`, true);
  return <div className="ud"><LeadTabs id={id} lead={lead} onChange={onChange} /></div>;
}
