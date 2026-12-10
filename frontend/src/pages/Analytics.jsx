import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api/client.js';
import { useAuth } from '../contexts/AuthContext.jsx';
import SlideTabs from '../components/SlideTabs.jsx';
import TruckLoader from '../components/TruckLoader.jsx';
import { IconReload } from '../components/icons.jsx';
import CpBehaviour from './analytics/CpBehaviour.jsx';
import DirectFunnel from './analytics/DirectFunnel.jsx';

const VIEWS = [['cp', 'CP Behaviour'], ['direct', 'Direct Leads']];

export default function Analytics() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const view = params.get('view') === 'direct' ? 'direct' : 'cp';
  const [res, setRes] = useState({});          // { cp: {data, as_of}, direct: {...} }
  const [error, setError] = useState(null);
  const [slot, setSlot] = useState(null);

  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);

  useEffect(() => {
    if (res[view]) return;
    setError(null);
    api.get(`/api/analytics/${view}`, { silent: true })
      .then((r) => setRes((p) => ({ ...p, [view]: r })))
      .catch((e) => setError(e.data?.error || e.message));
  }, [view, res]);

  async function refresh() {
    const r = await api.post(`/api/analytics/refresh/${view}`, undefined, { toast: 'Recomputed from live data' });
    setRes((p) => ({ ...p, [view]: r }));
  }

  const cur = res[view];
  const toggle = (
    <SlideTabs className="view-toggle">
      {VIEWS.map(([v, l]) => (
        <button key={v} type="button" className={view === v ? 'on' : ''} onClick={() => setParams({ view: v }, { replace: true })}>{l}</button>
      ))}
    </SlideTabs>
  );

  return (
    <div className="an-page">
      {slot && createPortal(toggle, slot)}
      <div className="page-head">
        <div>
          <h2>{view === 'cp' ? 'CP Behaviour Analysis' : 'Direct Inventory: lead funnel and turnaround times'}</h2>
          <div className="ph-sub">
            {cur ? `Live data, computed ${new Date(cur.as_of).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })} · refreshes every few hours` : 'Loading live data…'}
          </div>
        </div>
        <div className="page-head-spacer" />
        {user?.role === 'admin' && cur && (
          <button type="button" className="btn-ghost" onClick={refresh} title="Recompute from the live databases now">
            <IconReload size={15} /> Refresh now
          </button>
        )}
      </div>

      {error && <div className="banner">{error}</div>}
      {!cur && !error && <div className="loader-block"><TruckLoader label="Crunching the numbers" /></div>}
      {cur && view === 'cp' && <CpBehaviour data={cur.data} />}
      {cur && view === 'direct' && <DirectFunnel leads={cur.data.leads} />}
    </div>
  );
}
