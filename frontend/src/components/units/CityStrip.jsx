import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { CITIES } from '../../utils/format.js';
import SlideTabs from '../SlideTabs.jsx';

// City filter in the top strip, for pages with no toolbar. `children` sit to its left.
export default function CityStrip({ params, set, children }) {
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);
  const city = params.get('city') || '';
  return slot && createPortal(
    <>
      {children}
      <SlideTabs className="view-toggle hm-city">
        {['', ...CITIES].map((c) => <button key={c} type="button" className={city === c ? 'on' : ''} onClick={() => set({ city: c })}>{c || 'All'}</button>)}
      </SlideTabs>
    </>, slot);
}
