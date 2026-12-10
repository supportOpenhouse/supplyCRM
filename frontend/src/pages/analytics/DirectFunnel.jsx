import { useMemo } from 'react';
import SlideTabs from '../../components/SlideTabs.jsx';
import useStickyState from '../../utils/useStickyState.js';
import * as DI from '../../analytics/direct.js';
import { Kpi, Section, Table, Bars, LineChart, Legend, fmtN, fmtH, fmtP, fmtSigned, heat, tone } from '../../components/analytics/ui.jsx';

const PERIODS = [['30', 'Last 30 days'], ['90', 'Last 90 days'], ['all', 'Since 1 Jul 2026']];

export default function DirectFunnel({ leads }) {
  const [period, setPeriod] = useStickyState('scrm_di_period', '90');
  const [city, setCity] = useStickyState('scrm_di_city', '');
  const [groupby, setGroupby] = useStickyState('scrm_di_group', 'rm');
  const [rm, setRm] = useStickyState('scrm_di_rm', '');

  const prepped = useMemo(() => DI.prep(leads), [leads]);
  const cities = useMemo(() => [...new Set(leads.map((r) => r.city).filter(Boolean))].sort(), [leads]);
  // ~10k leads: recomputing every table on any filter change is a few ms.
  const { cityRows, rmRows, weekly, stageRows, funnelRows } = useMemo(() => {
    const p = { period, city, groupby, rm };
    return {
      cityRows: DI.cityAssign(prepped, p), rmRows: DI.rmTat(prepped, p), weekly: DI.weeklyTat(prepped, p),
      stageRows: DI.stageDist(prepped, p), funnelRows: DI.funnel(prepped, p),
    };
  }, [prepped, period, city, groupby, rm]);

  const all = cityRows[0] || {};
  const fAll = funnelRows[0] || {};
  const perCity = cityRows.filter((r) => r.city !== 'All cities' && r.med_entry_to_touch_h != null);
  const slowest = perCity.length > 1 ? perCity.reduce((a, b) => (b.med_entry_to_touch_h > a.med_entry_to_touch_h ? b : a)) : null;
  const people = rmRows.filter((r) => r.rm !== 'Team').map((r) => r.rm).sort();
  const groupLbl = groupby === 'city' ? 'City' : 'Team member';

  return (
    <>
      <div className="an-filters">
        <SlideTabs className="city-tabs">
          {PERIODS.map(([v, l]) => <button key={v} type="button" className={`tab ${period === v ? 'tab-active' : ''}`} onClick={() => setPeriod(v)}>{l}</button>)}
        </SlideTabs>
        <SlideTabs className="city-tabs">
          {[['', 'All cities'], ...cities.map((c) => [c, c])].map(([v, l]) => (
            <button key={l} type="button" className={`tab ${city === v ? 'tab-active' : ''}`} onClick={() => setCity(v)}>{l}</button>
          ))}
        </SlideTabs>
        <span className="an-filter-lbl">Compare by</span>
        <SlideTabs className="city-tabs">
          {[['rm', 'Team member'], ['city', 'City']].map(([v, l]) => (
            <button key={v} type="button" className={`tab ${groupby === v ? 'tab-active' : ''}`} onClick={() => setGroupby(v)}>{l}</button>
          ))}
        </SlideTabs>
      </div>

      <p className="an-headline">
        In this period <b>{fmtN(all.leads)}</b> leads entered the dashboard. The median lead was assigned{' '}
        <b>{fmtH(all.med_assign_h)}</b> hours after it arrived and first called <b>{fmtH(all.med_touch_h)}</b> hours after
        assignment.{slowest && <> The slowest city from entry to first call is <b>{slowest.city}</b>, at a median of {fmtH(slowest.med_entry_to_touch_h)} hours.</>}
      </p>

      <div className="an-kpis">
        <Kpi label="Leads entered" value={fmtN(all.leads)} sub={`Not yet assigned: ${fmtN(all.unassigned)}`} />
        <Kpi label="Median days, posted → dashboard" value={fmtH(all.med_post_days)} sub={`Picked up within 1 day: ${fmtP(all.pct_post_1d)}`} />
        <Kpi label="Median hours, dashboard → assigned" value={fmtH(all.med_assign_h)} sub={`Assigned within 1 hour: ${fmtP(all.pct_assign_1h)}`} />
        <Kpi label="Median hours, assigned → first call" value={fmtH(all.med_touch_h)} sub={`First call within 24 hours: ${fmtP(all.pct_touch_24h)}`} />
        <Kpi label="Lead → conversion" value={fmtP(fAll.lead_to_conv_pct)} sub={`Connected: ${fmtP(fAll.connect_pct)}`} />
      </div>

      <Section id="di-city" title="1 · Posting → dashboard → assignment → first call, by city"
        note={'Hours are clock hours, including nights and Sundays. "Not yet assigned" counts leads still with the Unallocated placeholder.'}>
        <Legend items={[{ name: 'Dashboard → assigned (median h)', tone: 0 }, { name: 'Assigned → first call (median h)', tone: 1 }]} />
        <Bars
          max={Math.max(1, ...cityRows.slice(1).flatMap((r) => [r.med_assign_h || 0, r.med_touch_h || 0]))}
          items={cityRows.slice(1).flatMap((r) => [
            { label: `${r.city} · assign`, value: r.med_assign_h, text: `${fmtH(r.med_assign_h)} h`, tone: 0 },
            { label: `${r.city} · first call`, value: r.med_touch_h, text: `${fmtH(r.med_touch_h)} h`, tone: 1 },
          ])}
        />
        <Table rows={cityRows} rowKey="city" totalKey="All cities" cols={[
          { key: 'city', label: 'City' }, { key: 'leads', label: 'Leads', fmt: fmtN },
          { key: 'med_post_days', label: 'Median days posted → dashboard', fmt: fmtH }, { key: 'pct_post_1d', label: '% picked up ≤1 day', fmt: fmtP },
          { key: 'med_assign_h', label: 'Median h dashboard → assigned', fmt: fmtH }, { key: 'pct_assign_1h', label: '% assigned ≤1 h', fmt: fmtP },
          { key: 'unassigned', label: 'Not yet assigned', fmt: fmtN }, { key: 'med_touch_h', label: 'Median h assigned → first call', fmt: fmtH },
          { key: 'pct_touch_24h', label: '% first call ≤24 h', fmt: fmtP }, { key: 'med_entry_to_touch_h', label: 'Median h dashboard → first call', fmt: fmtH },
          { key: 'not_called', label: 'Not yet called', fmt: fmtN },
        ]} />
      </Section>

      <Section id="di-rm" title="2 · Time to first call and to connection, by team member"
        lede="Counts leads assigned to each person in the period, timed from when they received the lead. A first call is the person's first stage change or note on the lead. A connection is their first move to qualified, follow-up, visit or later, or a rejection as sold, not interested or future prospect. Green means faster than the team median and red means slower.">
        <Table rows={rmRows} rowKey="rm" totalKey="Team" cols={[
          { key: 'rm', label: 'Team member' }, { key: 'assigned', label: 'Leads assigned', fmt: fmtN },
          { key: 'called_pct', label: '% called', fmt: fmtP }, { key: 'med_touch_h', label: 'Median h to first call', fmt: fmtH },
          { key: 'vs_team_touch_h', label: 'vs team (h)', fmt: fmtSigned, cell: tone }, { key: 'pct_24h', label: '% called ≤24 h', fmt: fmtP },
          { key: 'connected_pct', label: '% connected', fmt: fmtP }, { key: 'med_connect_h', label: 'Median h to connect', fmt: fmtH },
          { key: 'vs_team_connect_h', label: 'vs team (h)', fmt: fmtSigned, cell: tone },
          { key: 'avg_cnr', label: 'Avg "call not received" marks', fmt: (v) => (v == null ? '—' : v.toFixed(2)) },
        ]} />
        <div className="an-subhead">
          <span>Compare a team member with the team, week by week since July (city filter applies)</span>
          <select className="an-select" value={rm} onChange={(e) => setRm(e.target.value)}>
            <option value="">Pick a team member</option>
            {people.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </div>
        <Legend items={[{ name: 'Team median h to first call', tone: 0 }, ...(rm ? [{ name: rm, tone: 1 }] : [])]} />
        <LineChart
          yLabel="Median hours to first call"
          xs={weekly.map((w) => new Date(w.week + 'T00:00:00Z').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' }))}
          series={[
            { name: 'Team', tone: 0, points: weekly.map((w) => ({ y: w.team_med_h, n: w.team_n })) },
            ...(rm ? [{ name: rm, tone: 1, points: weekly.map((w) => ({ y: w.rm_med_h, n: w.rm_n })) }] : []),
          ]}
        />
      </Section>

      <Section id="di-stage" title="3 · Where leads stand today: stage distribution"
        lede='The current stage of each lead that entered in the period, as a share of the row. Darker cells are larger shares. Compare each row with the "All" row.'>
        <Table rows={stageRows} rowKey="group" totalKey="All" cols={[
          { key: 'group', label: groupLbl }, { key: 'leads', label: 'Leads', fmt: fmtN },
          ...DI.BUCKETS.map(([k, l]) => ({ key: k, label: l, fmt: fmtP, cell: heat })),
        ]} />
      </Section>

      <Section id="di-funnel" title="4 · Lead → connect → visit → conversion"
        lede="Leads that entered in the period. Converted means token to AMA or onboarded. Recent leads are still moving through, so the last weeks will look lower.">
        <Bars max={fAll.leads || 1} items={[['leads', 'Leads'], ['called', 'Called'], ['connected', 'Connected'], ['visit_scheduled', 'Visit scheduled'], ['visit_done', 'Visit done'], ['converted', 'Converted']]
          .map(([k, l], i, arr) => ({
            label: l, value: fAll[k],
            text: `${fmtN(fAll[k])} · ${fmtP(DI.pct(fAll[k], fAll.leads))}${i ? ` (${fmtP(DI.pct(fAll[k], fAll[arr[i - 1][0]]))} of prev.)` : ''}`,
          }))} />
        <Table rows={funnelRows} rowKey="group" totalKey="All" cols={[
          { key: 'group', label: groupLbl }, { key: 'leads', label: 'Leads', fmt: fmtN }, { key: 'called', label: 'Called', fmt: fmtN },
          { key: 'connected', label: 'Connected', fmt: fmtN }, { key: 'visit_scheduled', label: 'Visits scheduled', fmt: fmtN },
          { key: 'visit_done', label: 'Visits done', fmt: fmtN }, { key: 'converted', label: 'Converted', fmt: fmtN },
          { key: 'connect_pct', label: 'Connect %', fmt: fmtP }, { key: 'connect_to_visit_pct', label: 'Connect → visit %', fmt: fmtP },
          { key: 'visit_done_pct', label: 'Visit done %', fmt: fmtP }, { key: 'done_to_conv_pct', label: 'Visit → conversion %', fmt: fmtP },
          { key: 'lead_to_conv_pct', label: 'Lead → conversion %', fmt: fmtP },
        ]} />
      </Section>

      <Section id="di-notes" title="How each number is worked out">
        <ul className="an-notes">
          <li>Live read of the Direct inventory database, covering leads that entered the dashboard from 1 Jul 2026. Leads marked as deleted are left out. "Last 30/90 days" count back from the newest lead.</li>
          <li>Posted is the listing's posting date on the portal, which is a date only. Leads from Meta and AI calls have no posting date and are left out of that measure.</li>
          <li>Assigned is when the lead first went to a named team member. Most leads are assigned automatically the moment they arrive. Leads parked under "Unallocated" count from when they were moved to a person.</li>
          <li>The team-member section times each lead from its latest assignment, so a reassigned lead counts for the person who holds it now.</li>
          <li>"Called ≤24 h" counts only leads assigned more than 24 hours ago.</li>
          <li>The auto-dialer log is almost empty, so calls are inferred from stage changes and notes, not from call records.</li>
        </ul>
      </Section>
    </>
  );
}
