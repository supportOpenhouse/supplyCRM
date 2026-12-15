import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import Toolbar, { useFilters } from '../components/units/Toolbar.jsx';
import UnitsList from '../components/units/UnitsList.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import { IconDownload } from '../components/icons.jsx';
import { toast } from '../utils/toast.js';

export default function Units() {
  const [params, set] = useFilters();
  const [data, setData] = useState(null);
  const [slot, setSlot] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);

  async function exportCsv() {
    setBusy(true);
    try {
      const url = URL.createObjectURL(await api.download(`/api/units/export.csv?${params}`));
      const a = document.createElement('a');
      a.href = url; a.download = 'units.csv'; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { toast(e.data?.error || e.message, 'error'); } finally { setBusy(false); }
  }

  const t = data?.tiles;
  const tile = (only, num, label, sub) => (
    <button type="button" key={only} className={`count-pill un-tile ${params.get('only') === only ? 'count-pill-active' : ''}`}
      aria-pressed={params.get('only') === only} onClick={() => set({ only: params.get('only') === only ? '' : only, stage: '' })} {...slideOnHover}>
      <span className="num">{num == null ? '—' : num.toLocaleString('en-IN')}</span>
      <span className="un-tile-text">
        <SlideText passive className="lbl">{label}</SlideText>
        {sub && <SlideText passive className="un-sub">{sub}</SlideText>}
      </span>
    </button>
  );
  return (
    <>
      {slot && createPortal(
        <button type="button" className="btn-ghost" onClick={exportCsv} disabled={busy}><IconDownload size={15} /> {busy ? 'Exporting…' : 'Export CSV'}</button>, slot)}
      <div className="stage-counts">
        <div className="stage-pills">
          {tile('due', t?.due, 'Follow-ups due today')}
          {tile('overdue', t?.overdue, 'Follow-ups overdue', t?.oldest_days && `oldest ${t.oldest_days} days`)}
          {tile('visits', t?.visits, 'Visits to complete', t && `${t.visits_overdue} past their date`)}
          {tile('partial', t?.partial, 'Tower or unit missing')}
        </div>
      </div>
      <Toolbar params={params} set={set} />
      <UnitsList params={params} set={set} onData={setData} />
    </>
  );
}
