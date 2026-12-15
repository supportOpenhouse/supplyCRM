import { useEffect, useState } from 'react';
import { api } from '../../api/client.js';
import TruckLoader from '../TruckLoader.jsx';
import Pager from './Pager.jsx';
import StageBoxes from './StageBoxes.jsx';
import UnitsTable from './UnitsTable.jsx';

// Stage boxes + paged flats table. `onData` hands the tile counts to the page around it.
export default function UnitsList({ params, set, onData, openOnly = false }) {
  const query = params.toString();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    setError(null);
    api.get(`/api/units?${query}`)
      .then((r) => { if (live) { setData(r); onData?.(r); } })
      .catch((e) => { if (live) setError(e.data?.error || e.message); });
    return () => { live = false; };
  }, [query]); // onData is a state setter
  return (
    <>
      <StageBoxes data={data} params={params} set={set} openOnly={openOnly} />
      {error ? <div className="banner">{error}</div>
        : !data ? <div className="loader-block"><TruckLoader label="Loading flats" /></div>
          : (
            <>
              <Pager data={data} set={set} />
              <UnitsTable items={data.items} sort={params.get('sort')} onSort={(sort) => set({ sort })} />
            </>
          )}
    </>
  );
}
