import { useEffect, useState } from 'react';
import { api } from '../../api/client.js';
import TruckLoader from '../TruckLoader.jsx';
import Pager from './Pager.jsx';
import StageBoxes from './StageBoxes.jsx';
import UnitsTable from './UnitsTable.jsx';

// Stage boxes + paged flats table. `onData` hands the tile counts to the page around it.
export default function UnitsList({ params, set, onData, openOnly = false, refresh = 0 }) {
  const query = params.toString();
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
  return (
    <>
      <StageBoxes data={data} params={params} set={set} openOnly={openOnly} />
      {error ? <div className="banner">{error}</div>
        : !data ? <div className="loader-block"><TruckLoader label="Loading flats" /></div>
          : (
            <>
              <Pager data={data} set={set} />
              <UnitsTable onChange={() => setTurn((n) => n + 1)} items={data.items} sort={params.get('sort')} onSort={(sort) => set({ sort })} />
            </>
          )}
    </>
  );
}
