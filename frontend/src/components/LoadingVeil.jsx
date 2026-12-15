import { useEffect, useState } from 'react';

// While a page reloads its data (a filter, a page, a sort), the old rows are faded and a spinner turns over them
// (styles.css "loading veil"). A page still showing its own truck loader hides this one.
export default function LoadingVeil() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const onLoad = (e) => setOn(e.detail > 0);
    window.addEventListener('api:loading', onLoad);
    return () => window.removeEventListener('api:loading', onLoad);
  }, []);
  return on ? <div className="load-veil" role="status"><div className="busy-card"><span className="busy-spinner" />Loading…</div></div> : null;
}
