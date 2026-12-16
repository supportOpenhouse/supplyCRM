// Direct Inventory lead funnel & TAT maths — straight port of the report's DI module
// + dash.calc blocks ("Direct Inventory - Lead Funnel and TAT Analysis.html").
// Input: rows from GET /api/analytics/direct. Pure functions, no React.

export const H = 3600e3;
const ms = (s) => (s ? Date.parse(s) : NaN);

export function median(a) {
  const b = a.filter(Number.isFinite).sort((x, y) => x - y);
  if (!b.length) return null;
  const m = Math.floor(b.length / 2);
  return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2;
}
export const r1 = (v) => (v == null || !Number.isFinite(v) ? null : Math.round(v * 10) / 10);
export const pct = (n, d) => (d ? Math.round((n / d) * 1000) / 10 : null);

const CONNECT_STAGES = ['qualified', 'follow_up', 'pipeline', 'visit_scheduled', 'visit_cancelled', 'token_to_ama', 'onboarded', 'rejected_post_visit', 'cancelled_post_token'];
const CONNECT_REASONS = ['not_interested', 'sold', 'future_prospect'];
const VISIT_STAGES = ['visit_scheduled', 'visit_cancelled', 'pipeline', 'rejected_post_visit', 'token_to_ama', 'onboarded', 'cancelled_post_token'];
const DONE_STAGES = ['pipeline', 'rejected_post_visit', 'token_to_ama', 'onboarded', 'cancelled_post_token'];
const WON = ['token_to_ama', 'onboarded'];

export const BUCKETS = [
  ['not_called', 'Not yet called'], ['cnr', 'Call not received'], ['invalid_number', 'Invalid number'],
  ['duplicate', 'Duplicate'], ['listing_removed', 'Listing removed'], ['broker', 'Broker listing'],
  ['sold', 'Already sold'], ['not_interested', 'Not interested'], ['future', 'Future prospect'],
  ['oh_rejected', 'Rejected by OpenHouse'], ['rejected_other', 'Rejected, other'], ['follow_up', 'Follow-up'],
  ['qualified', 'Qualified'], ['visit_scheduled', 'Visit scheduled'], ['visit_cancelled', 'Visit cancelled'],
  ['post_visit', 'Post-visit pipeline'], ['rejected_post_visit', 'Rejected after visit'], ['won', 'Token / onboarded'],
];

function bucket(stage, reason) {
  switch (stage) {
    case 'lead': case 'active': return 'not_called';
    case 'call_not_received': return 'cnr';
    case 'follow_up': return 'follow_up';
    case 'qualified': return 'qualified';
    case 'visit_scheduled': return 'visit_scheduled';
    case 'visit_cancelled': return 'visit_cancelled';
    case 'pipeline': return 'post_visit';
    case 'rejected_post_visit': case 'cancelled_post_token': return 'rejected_post_visit';
    case 'token_to_ama': case 'onboarded': return 'won';
    default:
  }
  switch (reason) {
    case 'invalid_duplicate': return 'duplicate';
    case 'listing_removed': return 'listing_removed';
    case 'broker_listing': return 'broker';
    case 'invalid_number': case 'number_not_found': return 'invalid_number';
    case 'sold': return 'sold';
    case 'not_interested': return 'not_interested';
    case 'future_prospect': return 'future';
    case 'oh_rejected': case 'ground_floor': return 'oh_rejected';
    default: return 'rejected_other';
  }
}

// One derived record per lead. `snap` = newest lead's entry time ("now" of the data).
export function prep(leads) {
  let snap = 0;
  const rows = leads.map((r) => {
    const created = ms(r.created);
    if (created > snap) snap = created;
    const posted = r.posting_date ? Date.parse(r.posting_date + 'T00:00:00+05:30') : NaN;
    const createdDayIST = Date.parse(new Date(created + 5.5 * H).toISOString().slice(0, 10) + 'T00:00:00+05:30');
    const postDays = Number.isFinite(posted) && posted <= createdDayIST ? Math.round((createdDayIST - posted) / (24 * H)) : NaN;
    const unassigned = r.rm === 'Unallocated' || !r.rm;
    const firstAsg = unassigned ? NaN : ms(r.first_assigned);
    const asgAt = ms(r.assigned_at);
    const touch = ms(r.first_touch);
    const conn = ms(r.first_connect);
    const stage = r.stage, reason = r.stage_reason || '';
    const connected = Number.isFinite(conn) || CONNECT_STAGES.includes(stage) || (stage === 'rejected' && CONNECT_REASONS.includes(reason));
    const visitSched = !!r.has_visit || VISIT_STAGES.includes(stage);
    return {
      city: r.city, rm: unassigned ? 'Unallocated' : r.rm, created, asgAt, unassigned, postDays,
      assignH: Number.isFinite(firstAsg) ? Math.max(0, (firstAsg - created) / H) : NaN,
      touchH: Number.isFinite(touch) && !unassigned ? (touch - asgAt) / H : NaN,
      entryToTouchH: Number.isFinite(touch) && !unassigned ? (touch - created) / H : NaN,
      connectH: Number.isFinite(conn) && !unassigned ? (conn - asgAt) / H : NaN,
      called: Number.isFinite(touch) || connected || !['lead', 'active'].includes(stage),
      connected, visitSched,
      // Forms knows whether the visit happened and whether the token was refunded; the lead's stage doesn't.
      visitDone: r.visited ?? (visitSched && DONE_STAGES.includes(stage)),
      won: WON.includes(stage) && !r.cancelled,
      cnr: Number(r.cnr) || 0,
      bucket: r.cancelled ? 'rejected_post_visit' : bucket(stage, reason),
    };
  });
  return { rows, snap };
}

export function since(period, snap) {
  if (period === '30') return snap - 30 * 24 * H;
  if (period === '90') return snap - 90 * 24 * H;
  return -Infinity;
}

const groupBy = (rows, key) => {
  const m = new Map();
  for (const r of rows) { const k = r[key]; if (!m.has(k)) m.set(k, []); m.get(k).push(r); }
  return [...m.entries()].sort((a, b) => b[1].length - a[1].length);
};

// §1 — posting → dashboard → assigned → first call, by city.
export function cityAssign({ rows, snap }, { period, city }) {
  const from = since(period, snap);
  const pool = rows.filter((r) => r.created >= from && (!city || r.city === city));
  const summarize = (name, rs) => {
    const elig = rs.filter((r) => !r.unassigned && snap - r.asgAt >= 24 * H);
    const withPost = rs.filter((r) => Number.isFinite(r.postDays));
    const asg = rs.filter((r) => Number.isFinite(r.assignH));
    return {
      city: name, leads: rs.length,
      med_post_days: r1(median(withPost.map((r) => r.postDays))),
      pct_post_1d: pct(withPost.filter((r) => r.postDays <= 1).length, withPost.length),
      med_assign_h: r1(median(asg.map((r) => r.assignH))),
      pct_assign_1h: pct(asg.filter((r) => r.assignH <= 1).length, asg.length),
      unassigned: rs.filter((r) => r.unassigned).length,
      med_touch_h: r1(median(rs.map((r) => r.touchH))),
      pct_touch_24h: pct(elig.filter((r) => r.touchH <= 24).length, elig.length),
      med_entry_to_touch_h: r1(median(rs.map((r) => r.entryToTouchH))),
      not_called: rs.filter((r) => !r.called).length,
    };
  };
  const cities = [...new Set(pool.map((r) => r.city))].sort();
  return [summarize('All cities', pool), ...cities.map((c) => summarize(c, pool.filter((r) => r.city === c)))];
}

// §2 — time to first call / connection, by team member (timed from latest assignment).
export function rmTat({ rows, snap }, { period, city }) {
  const from = since(period, snap);
  const pool = rows.filter((r) => !r.unassigned && r.asgAt >= from && (!city || r.city === city));
  const sum = (rm, rs) => {
    const elig = rs.filter((r) => snap - r.asgAt >= 24 * H);
    const touched = rs.filter((r) => Number.isFinite(r.touchH));
    return {
      rm, assigned: rs.length,
      called_pct: pct(touched.length, rs.length),
      med_touch_h: r1(median(touched.map((r) => r.touchH))),
      pct_24h: pct(elig.filter((r) => r.touchH <= 24).length, elig.length),
      connected_pct: pct(rs.filter((r) => r.connected).length, rs.length),
      med_connect_h: r1(median(rs.map((r) => r.connectH))),
      avg_cnr: rs.length ? Math.round((rs.reduce((s, r) => s + r.cnr, 0) / rs.length) * 100) / 100 : null,
    };
  };
  const team = sum('Team', pool);
  const people = groupBy(pool, 'rm').map(([rm, rs]) => sum(rm, rs));
  const vs = (a, b) => (a == null || b == null ? null : Math.round((a - b) * 10) / 10);
  return [team, ...people].map((r) => ({
    ...r,
    vs_team_touch_h: r.rm === 'Team' ? null : vs(r.med_touch_h, team.med_touch_h),
    vs_team_connect_h: r.rm === 'Team' ? null : vs(r.med_connect_h, team.med_connect_h),
  }));
}

// Weekly (Mon, IST) median hours to first call: team vs one member. City filter only.
export function weeklyTat({ rows }, { city, rm }) {
  const pool = rows.filter((r) => !r.unassigned && Number.isFinite(r.touchH) && (!city || r.city === city));
  const weekOf = (t) => {
    const d = new Date(t + 5.5 * H);
    const dow = (d.getUTCDay() + 6) % 7;
    return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() - dow)).toISOString().slice(0, 10);
  };
  const by = new Map();
  for (const r of pool) { const w = weekOf(r.asgAt); if (!by.has(w)) by.set(w, []); by.get(w).push(r); }
  return [...by.keys()].sort().map((w) => {
    const rs = by.get(w);
    const mine = rm ? rs.filter((r) => r.rm === rm) : [];
    return { week: w, team_med_h: r1(median(rs.map((r) => r.touchH))), team_n: rs.length, rm_med_h: r1(median(mine.map((r) => r.touchH))), rm_n: mine.length };
  });
}

// §3 — current stage mix (share of the row).
export function stageDist({ rows, snap }, { period, city, groupby }) {
  const from = since(period, snap);
  const pool = rows.filter((r) => r.created >= from && (!city || r.city === city));
  const sum = (group, rs) => {
    const o = { group, leads: rs.length };
    for (const [b] of BUCKETS) o[b] = pct(rs.filter((r) => r.bucket === b).length, rs.length);
    return o;
  };
  return [sum('All', pool), ...groupBy(pool, groupby === 'city' ? 'city' : 'rm').map(([g, rs]) => sum(g, rs))];
}

// §4 — lead → connect → visit → conversion.
export function funnel({ rows, snap }, { period, city, groupby }) {
  const from = since(period, snap);
  const pool = rows.filter((r) => r.created >= from && (!city || r.city === city));
  const sum = (group, rs) => {
    const n = rs.length, called = rs.filter((r) => r.called).length, conn = rs.filter((r) => r.connected).length;
    const vs = rs.filter((r) => r.visitSched).length, vd = rs.filter((r) => r.visitDone).length, won = rs.filter((r) => r.won).length;
    return {
      group, leads: n, called, connected: conn, visit_scheduled: vs, visit_done: vd, converted: won,
      connect_pct: pct(conn, n), connect_to_visit_pct: pct(vs, conn), visit_done_pct: pct(vd, vs),
      done_to_conv_pct: pct(won, vd), lead_to_conv_pct: pct(won, n),
    };
  };
  return [sum('All', pool), ...groupBy(pool, groupby === 'city' ? 'city' : 'rm').map(([g, rs]) => sum(g, rs))];
}
