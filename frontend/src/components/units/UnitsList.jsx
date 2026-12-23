import { useEffect, useState } from 'react';
import { api } from '../../api/client.js';
import { useAuth } from '../../contexts/AuthContext.jsx';
import TruckLoader from '../TruckLoader.jsx';
import Pager from './Pager.jsx';
import StageBoxes from './StageBoxes.jsx';
import UnitsTable from './UnitsTable.jsx';

// Status boxes + paged flats table. `onData` hands the response to the page around it.
export default function UnitsList({ params, set, onData, refresh = 0 }) {
  const query = params.toString();
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [turn, setTurn] = useState(0);    // bumped by a change made in an open row
  useEffect(() => {
    let live = true;
    setError(null);
    api.get(`/api/units?${query}`)
      .then((r) => { if (live) { setData(r); onData?.(r); } })
      .catch((e) => { if (live) setError(e.data?.error || e.message); });
    return () => { live = false; };
  }, [query, turn, refresh]); // onData is a state setter
  // the Tracker's empty states
  const empty = user.role !== 'admin' && data?.visible === 0
    ? <>🔒 No records visible to you<br /><span className="muted">You are not assigned to any properties yet. Contact your manager or admin for access.</span></>
    : 'No properties match the current filters';
  return (
    <>
      <StageBoxes data={data} params={params} set={set} />
      {error ? <div className="banner">{error}</div>
        : !data ? <div className="loader-block"><TruckLoader label="Loading dashboard..." /></div>
          : (
            <>
              <Pager data={data} set={set} tracker />
              <UnitsTable onChange={() => setTurn((n) => n + 1)} items={data.items} sort={params.get('sort')} onSort={(sort) => set({ sort })} empty={empty} />
            </>
          )}
    </>
  );
}
