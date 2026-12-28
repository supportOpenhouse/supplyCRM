import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useModalExit } from '../utils/useModalExit.js';
import { IconChevron, IconClose } from './icons.jsx';

// The photos are Cloudinary's, up to a few MB as stored: ask it for the size we show. Any other address is used as it is.
const sized = (how) => (url) => url.replace('/image/upload/', `/image/upload/f_auto,q_auto,${how}/`);
const small = sized('c_fill,w_248,h_172');
const large = sized('c_limit,w_1800');

// One photo at a time, over the page. ‹ ›, the ← → keys or a swipe move between them, round and round as in the Tracker.
function Viewer({ photos, start, onClose: rawClose }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const [i, setI] = useState(start);
  const [loaded, setLoaded] = useState(null);
  const box = useRef(null);
  const touch = useRef(0);
  const n = photos.length;
  const p = photos[i];
  const go = (d) => setI((x) => (x + d + n) % n);
  const press = (d) => (e) => { e.stopPropagation(); go(d); };
  useEffect(() => { box.current.focus(); }, []);
  useEffect(() => { [1, n - 1].forEach((d) => { new Image().src = large(photos[(i + d) % n].url); }); }, [i, n, photos]);      // the ones next to it, so they show at once
  return createPortal(
    <div ref={box} className={`${backdropClass} ph-view`} role="dialog" aria-modal="true" aria-label={p.label} tabIndex={-1} onClick={onClose}
      onKeyDown={(e) => { if (e.key === 'ArrowLeft') go(-1); if (e.key === 'ArrowRight') go(1); }}
      onTouchStart={(e) => { touch.current = e.touches[0].clientX; }}
      onTouchEnd={(e) => { const dx = e.changedTouches[0].clientX - touch.current; if (Math.abs(dx) > 50) go(dx < 0 ? 1 : -1); }}>
      <figure onClick={(e) => e.stopPropagation()}>
        {loaded !== p.url && <span className="ph-wait">Loading…</span>}
        <img key={p.url} src={large(p.url)} alt={p.label} onLoad={() => setLoaded(p.url)} />
        <figcaption><strong>{p.label}</strong> <span>{i + 1} / {n}</span> <a href={p.url} target="_blank" rel="noreferrer">Full size</a></figcaption>
      </figure>
      {n > 1 && <button type="button" className="ph-nav ph-prev" onClick={press(-1)} aria-label="Previous photo"><IconChevron size={26} /></button>}
      {n > 1 && <button type="button" className="ph-nav ph-next" onClick={press(1)} aria-label="Next photo"><IconChevron size={26} /></button>}
      <button type="button" className="ph-close" onClick={onClose} aria-label="Close"><IconClose size={20} /></button>
    </div>, document.body);
}

// A visit's photos as thumbnails with their captions; a click opens the viewer. photos = [{ label, url }]
export default function PhotoStrip({ photos }) {
  const [open, setOpen] = useState(null);
  const from = useRef(null);                 // the thumbnail that was clicked gets the focus back
  return (
    <div className="ph-strip">
      {photos.map((p, i) => (
        <button key={i} type="button" className="ph-thumb" onClick={(e) => { from.current = e.currentTarget; setOpen(i); }}>
          <img src={small(p.url)} alt="" loading="lazy" width={124} height={86} />{p.label}
        </button>
      ))}
      {open != null && <Viewer photos={photos} start={open} onClose={() => { setOpen(null); from.current.focus(); }} />}
    </div>
  );
}
