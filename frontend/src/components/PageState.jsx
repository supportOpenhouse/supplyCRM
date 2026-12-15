import TruckLoader from './TruckLoader.jsx';

// What a page shows before its data is there: the error, or the loader.
export default function PageState({ error, label }) {
  return error ? <div className="banner">{error}</div> : <div className="loader-block"><TruckLoader label={label} /></div>;
}
