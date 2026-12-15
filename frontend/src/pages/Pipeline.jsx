import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import UnitsList from '../components/units/UnitsList.jsx';
import { UNIT_FILTERS } from '../components/units/unitFilters.js';

// Open flats only; future prospects and lost ones are on Units.
export default function Pipeline() {
  const [params, set] = useFilters();
  return (
    <>
      <Toolbar params={params} set={set} filters={UNIT_FILTERS} />
      <UnitsList params={params} set={set} openOnly />
    </>
  );
}
