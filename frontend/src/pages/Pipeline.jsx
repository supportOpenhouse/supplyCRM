import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import UnitsList from '../components/units/UnitsList.jsx';

// Open flats only; future prospects and lost ones are on Units.
export default function Pipeline() {
  const [params, set] = useFilters();
  return (
    <>
      <Toolbar params={params} set={set} />
      <UnitsList params={params} set={set} openOnly />
    </>
  );
}
