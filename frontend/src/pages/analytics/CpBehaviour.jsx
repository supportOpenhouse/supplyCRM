import SlideTabs from '../../components/SlideTabs.jsx';
import useStickyState from '../../utils/useStickyState.js';
import { Kpi, Section, Table, Bars, LineChart, Legend, fmtN, fmtH, fmtP, fmtL, heat } from '../../components/analytics/ui.jsx';

const CITIES = ['All', 'Noida', 'Gurgaon', 'Ghaziabad'];
const SECTIONS = [['cp-cities', 'Cities'], ['cp-funnel', 'Funnel'], ['cp-cohorts', 'CP cohorts'], ['cp-tat', 'TAT'],
  ['cp-months', 'Month-wise'], ['cp-acq', 'Acquisition'], ['cp-soc', 'Societies'], ['cp-notes', 'Notes']];

const one = (rows, city, extra = () => true) => rows.find((r) => r.city === city && extra(r)) || {};
const monthLbl = (m) => new Date(m + '-01T00:00:00Z').toLocaleDateString('en-IN', { month: 'short', year: '2-digit', timeZone: 'UTC' });

export default function CpBehaviour({ data }) {
  const [city, setCity] = useStickyState('scrm_cp_city', 'All');
  const inCity = (rows) => rows.filter((r) => r.city === city);

  // Headline figures are always all-cities.
  const dupAll = one(data.dup_summary, 'All');
  const actAll = one(data.activation, 'All');
  const fAll = data.funnel.filter((r) => r.city === 'All');
  const stage = (name) => fAll.find((r) => r.stage === name) || {};
  const e2e = one(data.tat, 'All', (r) => r.ord === 6);
  const inTen = (v) => (v == null ? '—' : Math.round(v / 10));

  const funnel = inCity(data.funnel);
  const months = inCity(data.months);
  const cityName = city === 'All' ? 'all cities' : city;

  return (
    <>
      <div className="an-hero">
        <h2>{inTen(stage('Visit Completed').cp_pct_total)} in 10 CPs with a unique unit get a visit done; {inTen(stage('AMA Signed').cp_pct_total) < 1 ? 'fewer than 1' : inTen(stage('AMA Signed').cp_pct_total)} in 10 sign an AMA</h2>
        <p className="an-headline">
          <b>{fmtN(actAll.registered)}</b> CPs are registered, and <b>{fmtN(dupAll.all_cps)}</b> have submitted something.{' '}
          <b>{fmtN(dupAll.unique_cps)}</b> of them sent at least one unit that no other CP had already submitted. Of those,{' '}
          <b>{fmtN(stage('Visit Completed').cps)}</b> have had a visit completed and <b>{fmtN(stage('AMA Signed').cps)}</b> have signed an AMA.
        </p>
        <p className="an-note">Duplicates (the same unit already submitted by another CP) are left out of the funnel, cohorts, TAT and CP figures. A unit counts as reaching a stage if its status history or current status shows it got there.</p>
      </div>

      <div className="an-kpis">
        <Kpi label="CPs with a non-duplicate unit" value={fmtN(dupAll.unique_cps)} sub={`${fmtN(dupAll.unique_units)} unique units`} />
        <Kpi label="Duplicate submissions left out" value={fmtN(dupAll.dup_units)} sub={`${fmtP(dupAll.dup_pct)} of ${fmtN(dupAll.all_units)} submissions`} />
        <Kpi label="CPs with a completed visit" value={fmtN(stage('Visit Completed').cps)} sub={`${fmtP(stage('Visit Completed').cp_pct_total)} of submitting CPs`} />
        <Kpi label="CPs with a signed AMA" value={fmtN(stage('AMA Signed').cps)} sub={`${fmtP(stage('AMA Signed').cp_pct_total)} of submitting CPs`} />
        <Kpi label="Median days, submission → closure" value={fmtH(e2e.med)} sub={`75% close within ${fmtH(e2e.p75)} days`} />
      </div>

      <div className="an-filters an-sticky">
        <SlideTabs className="city-tabs">
          {CITIES.map((c) => <button key={c} type="button" className={`tab ${city === c ? 'tab-active' : ''}`} onClick={() => setCity(c)}>{c === 'All' ? 'All cities' : c}</button>)}
        </SlideTabs>
        <nav className="an-jump">
          {SECTIONS.map(([id, l]) => <a key={id} href={`#${id}`} className="pill">{l}</a>)}
        </nav>
      </div>

      <Section id="cp-cities" title="Cities" lede="All cities side by side (not affected by the city filter).">
        <Table rows={data.dup_summary} rowKey="city" totalKey="All" cols={[
          { key: 'city', label: 'City' }, { key: 'all_units', label: 'All submissions', fmt: fmtN }, { key: 'dup_units', label: 'Duplicates', fmt: fmtN },
          { key: 'dup_pct', label: 'Duplicate %', fmt: fmtP }, { key: 'unique_units', label: 'Unique units', fmt: fmtN },
          { key: 'all_cps', label: 'CPs who submitted', fmt: fmtN }, { key: 'unique_cps', label: 'CPs with a unique unit', fmt: fmtN },
          { key: 'only_dup_cps', label: 'CPs with only duplicates', fmt: fmtN },
        ]} />
        <Table rows={data.activation} rowKey="city" totalKey="All" cols={[
          { key: 'city', label: 'City' }, { key: 'registered', label: 'Registered CPs', fmt: fmtN }, { key: 'submitted_any', label: 'Submitted anything', fmt: fmtN },
          { key: 'submitted', label: 'With a unique unit', fmt: fmtN }, { key: 'submitted_pct', label: '% with a unique unit', fmt: fmtP },
          { key: 'visit_done_pct', label: '% visit done', fmt: fmtP }, { key: 'ama_pct', label: '% AMA', fmt: fmtP },
          { key: 'reg_to_first_med', label: 'Days reg. → 1st unit', fmt: fmtH },
        ]} />
        <p className="an-note">Percentages are of all registered CPs in that city (the city on the CP's profile). <b>{fmtN(actAll.never)}</b> registered CPs have never submitted a unique unit.</p>
        <Table rows={data.funnel.filter((r) => r.city === 'All').map((r) => {
          const o = { stage: r.stage };
          for (const c of CITIES.slice(1)) {
            const x = one(data.funnel, c, (y) => y.stage === r.stage);
            o[`${c}_cps`] = x.cps; o[`${c}_units`] = x.units;
          }
          return o;
        })} rowKey="stage" cols={[
          { key: 'stage', label: 'Stage' },
          ...CITIES.slice(1).map((c) => ({ key: `${c}_cps`, label: `${c} CPs`, fmt: fmtN })),
          ...CITIES.slice(1).map((c) => ({ key: `${c}_units`, label: `${c} units`, fmt: fmtN })),
        ]} />
        <p className="an-note">CPs are counted in the city where they submitted the most units.</p>
      </Section>

      <Section id="cp-funnel" title={`Funnel · ${cityName}`}
        lede="Submitted → Visit Requested → Scheduled → Completed → Token → AMA, counted on unique units only; duplicates never enter the funnel."
        note="Visit Requested only exists since 19 Jun 2026, so older units go straight from Submitted to Scheduled.">
        <Legend items={[{ name: 'Units', tone: 0 }, { name: 'Unique CPs reaching the stage', tone: 1 }]} />
        <Bars max={funnel[0]?.units || 1} items={funnel.flatMap((r) => [
          { label: `${r.stage}`, value: r.units, tone: 0, text: `${fmtN(r.units)} units${r.unit_conv_prev != null ? ` · ${fmtP(r.unit_conv_prev)} of prev.` : ''}` },
          { label: `${r.stage} · CPs`, value: r.cps, tone: 1, text: `${fmtN(r.cps)} CPs · ${fmtP(r.cp_pct_total)}` },
        ])} />
        <Table rows={funnel} rowKey="stage" cols={[
          { key: 'stage', label: 'Stage' }, { key: 'units', label: 'Units', fmt: fmtN }, { key: 'unit_conv_prev', label: 'Units, conv. from prev.', fmt: fmtP },
          { key: 'unit_pct_total', label: 'Units, % of submitted', fmt: fmtP }, { key: 'cps', label: 'Unique CPs', fmt: fmtN },
          { key: 'cp_conv_prev', label: 'CPs, conv. from prev.', fmt: fmtP }, { key: 'cp_pct_total', label: '% of submitting CPs', fmt: fmtP },
        ]} />
      </Section>

      <Section id="cp-cohorts" title={`Three kinds of CP · ${cityName}`}
        lede="Transacted (AMA): at least one unit reached AMA. Visit completed, no AMA: a unit was visited but none closed. Submitted only: no visit completed (CPs whose visits were only requested or scheduled count here)."
        note="Unit counts exclude duplicates; the Duplicates column is the share of each cohort's submissions another CP had already listed.">
        <Table rows={inCity(data.cohorts)} rowKey="cohort" cols={[
          { key: 'cohort', label: 'Cohort' }, { key: 'cps', label: 'CPs', fmt: fmtN }, { key: 'cp_pct', label: '% of CPs', fmt: fmtP },
          { key: 'units', label: 'Unique units', fmt: fmtN }, { key: 'unit_share', label: '% of unique units', fmt: fmtP },
          { key: 'units_med', label: 'Median unique units', fmt: fmtH }, { key: 'one_unit_pct', label: '1-unit CPs', fmt: fmtP },
          { key: 'tenure_med', label: 'Median tenure (d)', fmt: fmtH }, { key: 'active_months_avg', label: 'Active months', fmt: fmtH },
          { key: 'active_30d_pct', label: 'Active last 30d', fmt: fmtP }, { key: 'visit_done_rate', label: 'Units → visit done', fmt: fmtP },
          { key: 'dup_pct', label: 'Duplicates (of all subs)', fmt: fmtP }, { key: 'ohrej_pct', label: 'OH rejected', fmt: fmtP },
          { key: 'price_pct', label: 'Price rejected', fmt: fmtP }, { key: 'seller_pct', label: 'Seller dropped / sold', fmt: fmtP },
          { key: 'vacant_pct', label: 'Vacant', fmt: fmtP }, { key: 'indiv_pct', label: 'Individual CPs', fmt: fmtP },
          { key: 'reg_to_first_med', label: 'Days reg. → 1st unit', fmt: fmtH }, { key: 'ask_med', label: 'Median ask', fmt: fmtL },
        ]} />
      </Section>

      <Section id="cp-tat" title={`TAT per stage · ${cityName}`}
        note="Times come from each unit's status history, which starts on 18 Apr 2026. Token and AMA have no timestamps of their own, so both use the date the unit moved to Closure.">
        <Table rows={inCity(data.tat)} rowKey="step" cols={[
          { key: 'step', label: 'Stage step' }, { key: 'n', label: 'Units', fmt: fmtN }, { key: 'med', label: 'Median days', fmt: fmtH },
          { key: 'p75', label: '75th pct days', fmt: fmtH }, { key: 'within2', label: 'Within 2 days', fmt: fmtP }, { key: 'over7', label: 'Over 7 days', fmt: fmtP },
        ]} />
        <h4 className="an-h4">Open units now</h4>
        <Table rows={inCity(data.aging)} rowKey="stage" cols={[
          { key: 'stage', label: 'Open units now at' }, { key: 'units', label: 'Units', fmt: fmtN }, { key: 'med', label: 'Median days there', fmt: fmtH },
          { key: 'over14', label: 'Over 14 d', fmt: fmtN }, { key: 'over30', label: 'Over 30 d', fmt: fmtN },
        ]} />
        <p className="an-note">Days since the unit first reached its current stage, as of today.</p>
      </Section>

      <Section id="cp-months" title={`Month-wise · ${cityName}`}
        note="Each unit is counted in the month it was submitted. Recent months are still moving through the pipeline. Rows before April 2026 are legacy imports with little stage history.">
        <Legend items={[{ name: 'Unique units submitted', tone: 0 }, { name: 'New CPs', tone: 1 }, { name: 'Returning CPs', tone: 2 }]} />
        <LineChart fmtY={(v) => fmtN(Math.round(v))} yLabel="Units and CPs per month" xs={months.map((m) => monthLbl(m.month))} series={[
          { name: 'Unique units', tone: 0, points: months.map((m) => ({ y: m.units })) },
          { name: 'New CPs', tone: 1, points: months.map((m) => ({ y: m.new_cps })) },
          { name: 'Returning CPs', tone: 2, points: months.map((m) => ({ y: m.returning })) },
        ]} />
        <Table rows={[...months].reverse()} rowKey="month" cols={[
          { key: 'month', label: 'Month', fmt: monthLbl }, { key: 'units_all', label: 'All subs', fmt: fmtN }, { key: 'dups', label: 'Duplicates', fmt: fmtN },
          { key: 'units', label: 'Unique units', fmt: fmtN }, { key: 'cps', label: 'Active CPs', fmt: fmtN }, { key: 'new_cps', label: 'New', fmt: fmtN },
          { key: 'returning', label: 'Returning', fmt: fmtN }, { key: 'upc', label: 'Units / CP', fmt: fmtH },
          { key: 'visit_req_pct', label: '→ Visit req.', fmt: fmtP }, { key: 'visit_done_pct', label: '→ Visit done', fmt: fmtP },
          { key: 'token', label: 'Token', fmt: fmtN }, { key: 'ama', label: 'AMA', fmt: fmtN }, { key: 'dup_pct', label: 'Duplicate', fmt: fmtP },
          { key: 'open', label: 'Still open', fmt: fmtN }, { key: 'tat_sub_vs', label: 'Days to schedule', fmt: fmtH },
        ]} />
      </Section>

      <Section id="cp-acq" title={`Acquisition cohorts · ${cityName}`}
        lede="CPs are grouped by the month of their first unique submission. M+1 to M+6 show the share of each group that submitted again in each later month.">
        <Table rows={[...inCity(data.acq)].reverse()} rowKey="month" cols={[
          { key: 'month', label: 'First month', fmt: monthLbl }, { key: 'cps', label: 'New CPs', fmt: fmtN },
          { key: 'transacted', label: 'Transacted', fmt: fmtN }, { key: 'visited', label: 'Visit done', fmt: fmtN }, { key: 'submit_only', label: 'Submitted only', fmt: fmtN },
          ...[1, 2, 3, 4, 5, 6].map((k) => ({ key: `m${k}`, label: `M+${k}`, fmt: fmtP, cell: heat })),
        ]} />
      </Section>

      <Section id="cp-soc" title="Top societies" lede="The top 15 societies by unique units in each city.">
        <Table rows={city === 'All' ? data.societies : inCity(data.societies)} cols={[
          { key: 'soc', label: 'Society' }, { key: 'city', label: 'City' }, { key: 'units', label: 'Unique units', fmt: fmtN },
          { key: 'cps', label: 'CPs', fmt: fmtN }, { key: 'visits', label: 'Visit req.', fmt: fmtN }, { key: 'done', label: 'Visit done', fmt: fmtN },
          { key: 'visit_done_pct', label: 'Visit done %', fmt: fmtP }, { key: 'ama', label: 'AMA', fmt: fmtN }, { key: 'dup_pct', label: 'Duplicates (of all subs)', fmt: fmtP },
        ]} />
      </Section>

      <Section id="cp-notes" title="How stages are counted, data limits and outcome mix">
        <ul className="an-notes">
          <li>A unit counts as reaching a stage if its status history shows it got there (Visit Requested, Visit Scheduled, Visit Completed, Offer, Closure), even if it was rejected later, or if its current status implies it. An Offer implies a completed visit.</li>
          <li>Token and AMA come from the Closure sub-status (Token Transferred / AMA Req → token; AMA Signed, Key Handover, Listed → AMA).</li>
          <li>Duplicates (current status Rejected with reason Duplicacy or Duplicate Rejected) are excluded from every stage count, TAT and CP metric; they appear only in the duplicate figures and the outcome mix. CPs whose every submission was a duplicate are counted separately.</li>
          <li>CP cohorts use the furthest stage any of the CP's units reached.</li>
          <li>Status history starts on 18 Apr 2026, so TAT covers units submitted from then on.</li>
        </ul>
        <div className="an-two">
          <div>
            <h4 className="an-h4">Where units ended · {cityName}</h4>
            <Table rows={inCity(data.outcomes)} rowKey="outcome" cols={[
              { key: 'outcome', label: 'Outcome' }, { key: 'units', label: 'Units', fmt: fmtN }, { key: 'pct', label: 'Share', fmt: fmtP },
            ]} />
          </div>
          <div>
            <h4 className="an-h4">Current status → counted as (all cities)</h4>
            <Table rows={data.mapping} cols={[
              { key: 'status', label: 'Current status' }, { key: 'reason', label: 'Reason', fmt: (v) => v || '—' },
              { key: 'n', label: 'Units', fmt: fmtN }, { key: 'counted_as', label: 'At least' },
            ]} />
          </div>
        </div>
      </Section>
    </>
  );
}
