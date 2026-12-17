import { useEffect, useState } from 'react';
import { api, setAuthToken } from '../api/client.js';
import BusyOverlay from '../components/BusyOverlay.jsx';
import { IconClose } from '../components/icons.jsx';
import PageState from '../components/PageState.jsx';
import Toaster from '../components/Toaster.jsx';
import PriceChecks, { Check } from './PriceChecks.jsx';

// Price checks inside the Supply Closure Tracker's popup: /embed/price-check#ticket=…  (docs/supply-tracker-price-check.md)
// One check when the ticket names a flat, else the person's own list. Its session lives in memory only, apart from Supply CRM's login.
const ticket = new URLSearchParams(window.location.hash.slice(1)).get('ticket');
// '*': the messages say nothing but "changed" and "close".
const tell = (what) => window.parent.postMessage(`price-check:${what}`, '*');
const changed = () => tell('changed');
const close = () => tell('close');

export default function PriceCheckEmbed() {
  const [open, setOpen] = useState();     // undefined = signing in, null = the list
  const [error, setError] = useState('');
  useEffect(() => {
    document.body.classList.add('embed');
    const ended = () => { setAuthToken(null); setError('This session has ended. Close it and open the price check again'); };
    window.addEventListener('auth:expired', ended);
    api.post('/api/price-checks/session', { ticket }, { silent: true }).then((s) => { setAuthToken(s.token); setOpen(s.open); }, (e) => setError(e.data?.error || e.message));
    return () => window.removeEventListener('auth:expired', ended);
  }, []);
  return (
    <>
      <Toaster />
      <BusyOverlay />
      {open && !error ? <Check uid={open} onClose={close} onChange={changed} /> : (
        <main className="main">
          <div className="modal-head-row ap-head pc-embed-head">
            <h3>My price checks</h3>
            <button type="button" className="modal-close" onClick={close} aria-label="Close"><IconClose /></button>
          </div>
          {error || open === undefined ? <PageState error={error} label="Opening price checks" /> : <PriceChecks onChange={changed} />}
        </main>
      )}
    </>
  );
}
