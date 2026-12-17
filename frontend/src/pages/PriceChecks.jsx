import { Fragment, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { api, EMBEDDED } from '../api/client.js';
import { IconClose } from '../components/icons.jsx';
import PageState from '../components/PageState.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import Pager from '../components/units/Pager.jsx';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import { STAGE_DOT_COLOR as DOT, formatCallTime, formatDateShort, formatPrice } from '../utils/format.js';
import useGet from '../utils/useGet.js';
import { useModalExit } from '../utils/useModalExit.js';

const QUEUE = { todo: ['To do', DOT.follow_up], unassigned: ['Needs a POC', DOT.rejected], done: ['Done', DOT.qualified] };
const FILTERS = {
  optionsUrl: '/api/price-checks/options',
  fields: [
    { type: 'pick', key: 'poc', label: 'POC', options: 'pocs', placeholder: 'Pick POCs…' },
    { type: 'pick', key: 'mm', label: 'Micro market', options: 'micro_markets', placeholder: 'Pick micro markets…' },
    { type: 'pills', key: 'late', label: 'Due', fallback: '', options: [['', 'Any time'], ['1', 'Late']] },
  ],
};
const CONFIDENCE = { low: 'Low', medium: 'Medium', high: 'High' };
const LAKH = 100_000;
const psf = (v) => `₹${Math.round(v).toLocaleString('en-IN')}`;
const band = (r) => `${psf(r.psf_low)} – ${Math.round(r.psf_high).toLocaleString('en-IN')}`;
const size = (r) => [r.bhk && `${r.bhk} BHK`, r.area && `${Math.round(r.area).toLocaleString('en-IN')} sqft`].filter(Boolean).join(' · ');
const flat = (r) => [r.tower, r.unit].filter(Boolean).join('-');
const failed = () => {};   // the client has already shown the error

const site = (url) => url.split('/')[2].replace(/^www\./, '');
const inLakh = (v) => (v ? String(v / LAKH) : '');
const rupees = (v) => (v ? Math.round(Number(v) * LAKH) : null);

// One broker's listing: what the portal shows, then what they said on the call.
function ListingForm({ uid, listing, locked, onSaved, onCancel }) {
  const [f, setF] = useState({ ...listing, asking_price: inLakh(listing?.asking_price), quoted_price: inLakh(listing?.quoted_price) });
  const [seen, setSeen] = useState(null);
  const [busy, setBusy] = useState(false);
  const on = (k) => ({ value: f[k] ?? '', disabled: locked, onChange: (e) => setF((p) => ({ ...p, [k]: e.target.value })) });
  const look = () => !locked && api.get(`/api/price-checks/${uid}/seen?${new URLSearchParams({ phone: f.broker_phone || '', url: f.url || '' })}`, { silent: true }).then((d) => setSeen(d.seen), failed);
  const save = (e) => {
    e.preventDefault();
    setBusy(true);
    const body = { ...f, area_sqft: Number(f.area_sqft), asking_price: rupees(f.asking_price), quoted_price: rupees(f.quoted_price) };
    const url = `/api/price-checks/${uid}/listings`;
    (listing ? api.put(`${url}/${listing.id}`, body) : api.post(url, body)).then(onSaved, failed).finally(() => setBusy(false));
  };
  return (
    <form className="pc-form" onSubmit={save}>
      <label className="pc-full">Listing link<input type="url" required maxLength={2000} placeholder="https://" {...on('url')} onBlur={look} /></label>
      <label>Broker<input type="text" required maxLength={200} {...on('broker_name')} /></label>
      <label>Phone<input type="tel" required {...on('broker_phone')} onBlur={look} /></label>
      <label>Size (sq ft)<input type="number" required min="1" max="100000" step="1" {...on('area_sqft')} /></label>
      {seen && <div className="pc-full an-bad">{seen.poc || 'Someone'} already used this {seen.same_broker ? 'broker' : 'listing'} for {seen.society} on {formatDateShort(seen.at)}</div>}
      <label>Asking price (₹ lakh)<input type="number" min="1" max="100000" step="0.01" {...on('asking_price')} /></label>
      <label>Quoted on call (₹ lakh)<input type="number" required min="1" max="100000" step="0.01" {...on('quoted_price')} /></label>
      <label>Best towers<input type="text" {...on('best_towers')} /></label>
      <label>Best views<input type="text" {...on('best_views')} /></label>
      <label className="pc-wide">Negatives<input type="text" {...on('negatives')} /></label>
      <label className="pc-full">Recent deals<textarea rows={2} {...on('recent_deals')} /></label>
      <label className="pc-full">Gist of the call<textarea rows={2} {...on('gist')} /></label>
      {!locked && <div className="modal-actions pc-full">{onCancel && <button type="button" className="btn-link" onClick={onCancel}>Cancel</button>}<button type="submit" className="btn-primary" disabled={busy}>Save listing</button></div>}
    </form>
  );
}

const LISTING_COLS = [['Broker', null], ['Listing', 170], ['Size', 110], ['Asking', 110, true], ['Quoted', 110, true], ['Quoted / sq ft', 130, true]];

function Listings({ c, reload }) {
  const [open, setOpen] = useState(null);     // a listing's id, or 'new'
  const saved = () => { setOpen(null); reload(); };
  const locked = !!c.submitted_at || !c.can.work;
  return (
    <>
      {!c.listings.length ? open !== 'new' && <div className="card-block"><div className="empty-state">{c.submitted_at || c.assigned_to ? 'No listings yet.' : c.can.manage ? 'Pick a POC first.' : 'Nobody is on this check yet.'}</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table pc-list">
            <colgroup>{LISTING_COLS.map(([l, w]) => <col key={l} style={w ? { width: w } : undefined} />)}</colgroup>
            <thead><tr>{LISTING_COLS.map(([l, , right]) => <th key={l} className={`inv-th ${right ? 'inv-th-right' : ''}`}>{l}</th>)}</tr></thead>
            <tbody>
              {c.listings.map((x) => {
                const shown = open === x.id;
                const flip = () => setOpen(shown ? null : x.id);
                return (
                  <Fragment key={x.id}>
                    <tr className={`inv-row ${shown ? 'inv-row-open' : ''}`} tabIndex={0} aria-expanded={shown} onClick={flip} onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) flip(); }}>
                      <td><SlideText className="inv-td-society">{x.broker_name}</SlideText><SlideText className="un-sub">{x.broker_phone}</SlideText></td>
                      <td><a className="btn-link pc-id" href={x.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}><SlideText>{site(x.url)}</SlideText></a></td>
                      <td>{x.area_sqft.toLocaleString('en-IN')} sqft</td>
                      <td className="inv-td-num">{formatPrice(x.asking_price)}</td>
                      <td className="inv-td-num">{formatPrice(x.quoted_price)}</td>
                      <td className="inv-td-num">{psf(x.quoted_price / x.area_sqft)}</td>
                    </tr>
                    {shown && <tr className="pc-open"><td colSpan={LISTING_COLS.length}><ListingForm uid={c.uid} listing={x} locked={locked} onSaved={saved} /></td></tr>}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {open === 'new' && <div className="card-block pc-new"><ListingForm uid={c.uid} onSaved={saved} onCancel={() => setOpen(null)} /></div>}
      {!locked && c.assigned_to && open !== 'new' && <button type="button" className="btn-soft pc-add" onClick={() => setOpen('new')}>Add listing</button>}
    </>
  );
}

function Band({ c, done, assign }) {
  const [f, setF] = useState({ psf_low: '', psf_high: '', confidence: '', reason: '' });
  const on = (k) => ({ value: f[k], onChange: (e) => setF((p) => ({ ...p, [k]: e.target.value })) });
  const [low, high] = [Number(f.psf_low), Number(f.psf_high)];
  const short = c.needed - c.brokers;
  const [early, setEarly] = useState(false);
  const send = (e) => { e.preventDefault(); api.post(`/api/price-checks/${c.uid}/submit`, { psf_low: low, psf_high: high, confidence: f.confidence, reason: f.reason }, { toast: 'Price check submitted' }).then(done, failed); };
  return (
    <form className="pc-band" onSubmit={send}>
      {c.can.manage && <label>POC<select value={c.assigned_to || ''} onChange={assign}>
        {!c.pocs.some((p) => p.id === c.assigned_to) && <option value={c.assigned_to || ''} disabled>{c.poc || 'Pick a POC'}</option>}
        {c.pocs.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.city} · {p.open} open</option>)}
      </select></label>}
      <label>From (₹ / sq ft)<input type="number" min="1" max="200000" step="1" required {...on('psf_low')} /></label>
      <label>To (₹ / sq ft)<input type="number" min={f.psf_low || 1} max="200000" step="1" required {...on('psf_high')} /></label>
      <label>Confidence<select required {...on('confidence')}><option value="">Pick one</option>{Object.entries(CONFIDENCE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      {low > 0 && high >= low && c.area && <span className="pc-total">Total <strong>{formatPrice(low * c.area)} – {formatPrice(high * c.area)}</strong></span>}
      {short > 0 && early && <label className="pc-reason">Why with fewer than {c.needed}<input type="text" maxLength={500} required {...on('reason')} /></label>}
      <span className="pc-end">
        {short > 0 && c.can.manage && <button type="button" className="btn-link" onClick={() => setEarly(!early)}>{early ? 'Cancel' : 'Close with fewer'}</button>}
        <button type="submit" className="btn-primary" disabled={short > 0 && !early}>{short <= 0 ? 'Submit price band' : early ? 'Close check' : `${short} more to go`}</button>
      </span>
    </form>
  );
}

export function Check({ uid, onClose: rawClose, onChange }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const { data: c, error, reload } = useGet(`/api/price-checks/${uid}`, true);
  const refresh = () => { reload(); onChange(); };
  const assign = (e) => api.post(`/api/price-checks/${uid}/assign`, { user_id: Number(e.target.value) }, { toast: 'POC changed' }).then(refresh, failed);
  return createPortal(
    <div className={backdropClass} onClick={onClose}>
      <div className="modal pc-modal" role="dialog" aria-modal="true" aria-label={`Price check ${uid}`} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head-row ap-head">
          <h3>{c ? `${c.society} · ${flat(c)}` : uid}</h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        {!c ? <PageState error={error} label="Loading the price check" /> : (
          <>
            <div className="ap-sub muted">{EMBEDDED ? <strong className="pc-id">{c.uid} </strong> : <Link className="btn-link pc-id" to={`/units/${c.uid}`}>{c.uid}</Link>}{[c.micro_market || c.city, size(c), c.covers.length && `also covers ${c.covers.join(', ')}`].filter(Boolean).join(' · ')}</div>
            <div className="ap-prices pc-prices">
              <div><span className="field-lbl">Seller ask</span><strong>{formatPrice(c.ask)}</strong></div>
              <div><span className="field-lbl">OH price</span><strong>{formatPrice(c.oh_price)}</strong></div>
              <div><span className="field-lbl">Seller listings, 90 days{c.seller_asks ? ` (${c.seller_asks.count})` : ''}</span><strong>{c.seller_asks ? `${psf(c.seller_asks.mid)} / sq ft` : '—'}</strong></div>
              <div><span className="field-lbl">{c.submitted_at ? `Price band · ${CONFIDENCE[c.confidence]} confidence` : 'Brokers done'}</span><strong>{c.submitted_at ? `${band(c)} / sq ft` : `${c.brokers} of ${c.needed}`}</strong></div>
            </div>
            <Listings c={c} reload={refresh} />
            {c.submitted_at
              ? <div className="pc-band"><span className="pc-total">Submitted {formatDateShort(c.submitted_at)}, checked by {c.poc || '—'}{c.area ? <> · total <strong>{formatPrice(c.psf_low * c.area)} – {formatPrice(c.psf_high * c.area)}</strong></> : null}{c.reason && <><br />Closed with {c.brokers} of {c.needed}: {c.reason}</>}</span></div>
              : c.can.work ? <Band c={c} done={refresh} assign={assign} /> : c.poc && <div className="pc-band"><span className="pc-total">With {c.poc}, due {formatCallTime(c.due_at)}</span></div>}
          </>
        )}
      </div>
    </div>, document.body);
}

const COLS = [['Flat', null], ['Micro market', 190], ['POC', 150], ['Brokers done', 120], ['Visit done', 120], ['Due', 130], ['Price band / sq ft', 180]];

export default function PriceChecks({ onChange }) {
  const [params, set] = useFilters();
  const query = new URLSearchParams(params);
  query.delete('open');
  const { data, error, reload } = useGet(`/api/price-checks?${query}`);
  const queue = params.get('queue') || 'todo';
  const open = params.get('open');
  const keep = { page: params.get('page') || '' };
  if (!data || error) return <PageState error={error} label="Loading price checks" />;
  return (
    <>
      <Toolbar params={params} set={set} filters={FILTERS} placeholder="Search society, unit, ID, POC" />
      <div className="stage-counts un-boxes">
        <div className="stage-pills">
          {data.boxes.map((b) => (
            <button key={b.queue} type="button" aria-pressed={queue === b.queue} className={queue === b.queue ? 'count-pill count-pill-active' : 'count-pill'} onClick={() => set({ queue: b.queue === 'todo' ? '' : b.queue })} {...slideOnHover}>
              <div className="num" style={{ color: QUEUE[b.queue][1] }}>{b.count.toLocaleString('en-IN')}</div><SlideText passive className="lbl">{QUEUE[b.queue][0].toUpperCase()}</SlideText>
            </button>
          ))}
        </div>
      </div>
      <Pager data={data} set={set} />
      {!data.items.length ? <div className="card-block"><div className="empty-state">No price checks here.</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table">
            <colgroup>{COLS.map(([l, w]) => <col key={l} style={w ? { width: w } : undefined} />)}</colgroup>
            <thead><tr>{COLS.map(([l]) => <th key={l} className="inv-th">{l}</th>)}</tr></thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.uid} className="inv-row" tabIndex={0} onClick={() => set({ open: r.uid, ...keep })} onKeyDown={(e) => { if (e.key === 'Enter') set({ open: r.uid, ...keep }); }}>
                  <td><SlideText className="inv-td-society">{r.society} · {flat(r)}</SlideText><SlideText className="un-sub">{[r.uid, r.city, size(r)].filter(Boolean).join(' · ')}</SlideText></td>
                  <td><SlideText>{r.micro_market || '—'}</SlideText></td>
                  <td><SlideText>{r.poc || '—'}</SlideText></td>
                  <td>{r.brokers} of {r.needed}</td>
                  <td>{formatDateShort(r.done_at)}</td>
                  <td className={r.late ? 'an-bad' : ''}><SlideText>{formatCallTime(r.due_at)}</SlideText></td>
                  <td><SlideText>{r.submitted_at ? band(r) : '—'}</SlideText>{r.submitted_at && <SlideText className="un-sub">{CONFIDENCE[r.confidence]} confidence</SlideText>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && <Check key={open} uid={open} onClose={() => set({ open: '', ...keep })} onChange={() => { reload(); onChange?.(); }} />}
    </>
  );
}
