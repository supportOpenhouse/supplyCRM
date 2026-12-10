// Check: src/analytics/direct.js returns exactly what the original report's maths returns.
// Run from repo root: node frontend/scripts/parity-direct.mjs
// Reads the leads + DI code embedded in "Direct Inventory - Lead Funnel and TAT Analysis.html".
import fs from 'node:fs';
import * as M from '../src/analytics/direct.js';

const html = fs.readFileSync(new URL('../../Direct Inventory - Lead Funnel and TAT Analysis.html', import.meta.url), 'utf8');
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
globalThis.window = globalThis;
(0, eval)(scripts[1].split('\n').find((l) => l.trim().startsWith('window.__DATA')));  // data line only
const { leads } = globalThis.__DATA;
const groups = (a, f) => { const m = new Map(); for (const x of a) { const k = f(x); if (!m.has(k)) m.set(k, []); m.get(k).push(x); } return [...m.entries()]; };
globalThis.d3 = { format: () => String, sum: (a, f) => a.reduce((s, x) => s + f(x), 0), groups, group: (a, f) => new Map(groups(a, f)) };
const calcs = {}; let P = {};
globalThis.dash = { calc: (n, o) => { calcs[n] = o.fn; }, params: () => P };
(0, eval)(scripts[2] + '\n' + scripts[3]);

// API shape: booleans, deleted rows already dropped, 'Unallocated' for no RM.
const prepped = M.prep(leads.filter((r) => r.deleted !== '1').map((r) => ({ ...r, has_visit: r.has_visit === '1', rm: r.rm || 'Unallocated' })));
let bad = 0;
for (const params of [{ period: '30', city: '', groupby: 'rm', rm: '' }, { period: 'all', city: 'Noida', groupby: 'city', rm: 'Disha Singh' }, { period: '90', city: 'Gurgaon', groupby: 'rm', rm: '' }]) {
  P = params;
  for (const [o, fn] of [['city_assign', M.cityAssign], ['rm_tat', M.rmTat], ['weekly_tat', M.weeklyTat], ['stage_dist', M.stageDist], ['funnel', M.funnel]]) {
    if (JSON.stringify(calcs[o](leads)) !== JSON.stringify(fn(prepped, params))) { bad++; console.error('mismatch', o, params); }
  }
}
if (bad) process.exit(1);
console.log('ok: ported Direct maths == report maths');
