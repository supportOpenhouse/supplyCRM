// Local check (needs ../Direct_Inventory next to this repo): every file under src/direct/ is Direct Inventory's
// file at PIN, changed only by the edits allowed in docs/supply-merge-phase2-plan.md (Task 6):
//   path         in-app paths gain /direct ('/' -> '/direct', '/leads' -> '/direct/leads', ...), matched by pattern
//   ticket       the ticket bits, listed below by file and Direct line
//   dialer       anything that only reaches the dialer / Live Calls (none were needed)
//   switched_off the "Switched off until swap day" message on a switched-off job route's answer, listed below
// Also fails when a copied file still holds an in-app path outside /direct, when a copy is not imported by the
// kept screens, when a left-out file is present, or when a re-export points at a file of ours that is no longer
// Direct's file byte for byte.  Run: node frontend/scripts/check-direct-copy.mjs
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { DIRECT_PAGES } from '../src/direct/pages.js';

const PIN = '5ac2347';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC = path.resolve(HERE, '../src');
const ROOT = path.join(SRC, 'direct');
const DIRECT_REPO = path.resolve(HERE, '../../../Direct_Inventory');

// Byte-identical to this app's own file (checked at the final review, 26 Dec), so the copy is one line re-exporting ours.
// Checked below: the line, and that ours is still Direct's file at PIN byte for byte (else Direct's screens would change).
const REEXPORT = {
  'utils/format.js': ['utils/format.js', "export * from '../../utils/format.js';"],
  'components/icons.jsx': ['components/icons.jsx', "export * from '../../components/icons.jsx';"],
  'components/TruckLoader.jsx': ['components/TruckLoader.jsx', "export { default, TableLoader, TruckLoader } from '../../components/TruckLoader.jsx';"],
  'utils/useModalExit.js': ['utils/useModalExit.js', "export * from '../../utils/useModalExit.js';"],
  'utils/toast.js': ['utils/toast.js', "export * from '../../utils/toast.js';"],
  'utils/festive.js': ['utils/festive.js', "export * from '../../utils/festive.js';"],
};
// Written for this app, not copies: no diff check.
const SHELL = {
  'api/client.js': "an instance of this app's one client (src/api/client.js): Direct's /api/ -> /api/direct/ rewrite and TTL rules (ticket rules out), no veil, no 'Saved' toast on switched_off",
  'contexts/AuthContext.jsx': "adapter: Direct's useAuth() on top of ours (Task 5)",
  'contexts/ThemeContext.jsx': 're-exports ours (Task 5)',
  'DirectSection.jsx': "provider + Direct's topbar buttons and bells, portalled (Tasks 5, 6)",
  'pages.js': 'the page table: routes (App.jsx), sidebar + titles (Layout.jsx), kept screens + route names (here)',
  ...Object.fromEntries(Object.entries(REEXPORT).map(([rel, [ours]]) => [rel, `re-exports src/${ours} (Direct's was byte-identical to it)`])),
};
// Left out on purpose (user, 26 Dec: no Tickets, no dialer / Live Calls, no Direct Logs; Layout/Login are ours).
const LEFT_OUT = ['components/Layout.jsx', 'pages/Login.jsx', 'pages/Logs.jsx', 'pages/Tickets.jsx', 'pages/Dialer.jsx',
  'pages/DialerPrevious.jsx', 'pages/LiveCalls.jsx', 'components/CreateTicketButton.jsx', 'components/CreateTicketModal.jsx',
  'components/TicketModal.jsx', 'components/MissReasonModal.jsx', 'api/mock.js'];
// The kept screens (the page table's loaders) and Direct's topbar pieces (DirectSection.jsx): every copy must be reached from these.
function screen(p) {
  const m = String(p.load).match(/import\(\s*['"]\.\/(pages\/[^'"]+)['"]\s*\)/);
  if (!m) throw new Error(`src/direct/pages.js ${p.path}: load must be () => import('./pages/<file>')`);
  return m[1];
}
const ROOTS = ['DirectSection.jsx', ...new Set(DIRECT_PAGES.filter((p) => p.load).map(screen))];

// Direct's route names = the first segment after /direct of every row in the page table.
// A quoted literal starting with one of these (or '/' itself) is an in-app path.
const ROUTES = [...new Set(DIRECT_PAGES.map((p) => p.path.split('/')[2]).filter(Boolean))];
const Q = "['\"`]";
const ROOT_RE = new RegExp(`(${Q})/(?=${Q}|[?#])`, 'g');
const ROUTE_RE = new RegExp(`(${Q})/(?=(?:${ROUTES.join('|')})(?:${Q}|[?#/]))`, 'g');
const rewrite = (s) => s.replace(ROOT_RE, '$1/direct').replace(ROUTE_RE, '$1/direct/');

const OFF = 'Switched off until swap day: this still runs in Direct Inventory.';
// Edits other than path rewrites. Line numbers are Direct's at PIN; `expect` = start of Direct's first line there.
//   { kind, del: [from, to], add: [...], expect }  replaces Direct lines from..to (inclusive) with `add`
//   { kind, after: n, add: [...], expect }        inserts `add` after Direct line n (`expect` = that line)
const EDITS = {
  'pages/Home.jsx': [
    { kind: 'ticket', del: [12, 12], expect: 'import { IconLeads,',
      add: ["import { IconLeads, IconFollowUp, IconPipeline, IconRejected, IconQualified, IconVisit, IconLock } from '../components/icons.jsx';"] },
    { kind: 'ticket', del: [87, 113], expect: "// Third Today's-Task slot: unresolved tickets", add: [] },   // TicketTaskCard
    { kind: 'ticket', del: [114, 114], expect: 'function TodaysTask({', add: ['function TodaysTask({ task, loading, role }) {'] },
    // The tickets card's slot: the two task cards take Direct Home's own 2-column grid (.home-quad) instead of a hole.
    { kind: 'ticket', del: [129, 129], expect: '      <div className="task-grid">', add: ['      <div className="task-grid home-quad">'] },
    { kind: 'ticket', del: [139, 139], expect: '        <TicketTaskCard ', add: [] },
    { kind: 'ticket', del: [270, 270], expect: '  // read. Phase 1 (above-the-fold tasks + tickets)',
      add: ['  // read. Phase 1 (above-the-fold tasks) now runs in PARALLEL with the'] },   // comment
    { kind: 'ticket', del: [332, 332], expect: '            <TodaysTask ',
      add: ['            <TodaysTask task={summary?.todays_task} loading={quickLoading} role={user?.role} />'] },
  ],
  'components/ExpandPanel.jsx': [
    { kind: 'ticket', del: [11, 11], expect: "import TicketModal, ", add: [] },
    { kind: 'ticket', del: [13, 13], expect: 'import { IconTicket, ',
      add: ["import { IconHome, IconMoney, IconUser, IconCalendar, IconClose, IconEdit, IconReload } from './icons.jsx';"] },
    { kind: 'ticket', del: [104, 194], expect: '// 5th column: tickets', add: [] },   // TicketsSection
    { kind: 'ticket', del: [197, 197], expect: ' * Distributed columns: ',
      add: [' * Distributed columns: Property Details · Pricing · Seller Details · Notes.'] },   // comment
    { kind: 'ticket', del: [203, 203], expect: '  const show = sections ||',
      add: ["  const show = sections || ['property', 'pricing', 'seller', 'notes', 'rm_history'];"] },
    { kind: 'ticket', del: [387, 388], expect: "      {show.includes('tickets') && <TicketsSection", add: [] },
  ],
  'components/AssignNewLeadsButton.jsx': [
    { kind: 'switched_off', after: 19, expect: "      const r = await api.post('/api/inventory/assign-missing'",
      add: [`      if (r.switched_off) return window.alert('${OFF}');`] },
  ],
  'components/ReassignLeadsButton.jsx': [
    { kind: 'switched_off', after: 26, expect: "      const r = await api.post('/api/inventory/assign-missing'",
      add: [`      if (r.switched_off) return window.alert('${OFF}');`] },
  ],
  'pages/CallLog.jsx': [
    { kind: 'switched_off', after: 100, expect: '      const r = await api.post(`/api/bonvoice/calls/sync',
      add: [`      if (r.switched_off) return toast('${OFF}', 'info');`] },
  ],
};

// Absolute-path literals in copies that are not in-app routes, each checked by hand.
const NOT_ROUTES = {
  'utils/reportFilters.js': ['"/g,'],                      // regex /"/g
  'components/MeetingCallModal.jsx': ["'/"],               // comment: ('incoming'/'outgoing')
  'components/SearchableMultiSelect.jsx': ['`/'],          // comment: `value`/`onChange`
  'components/NotificationBell.jsx': ['`/'],               // comment: `.length`/`.map`
  'components/CpMatchesModal.jsx': ["'/image/upload/", '`/image/upload/${t}/'],   // Cloudinary URL parts
};
const ASSET_RE = /\.(png|gif|svg|jpe?g|webp|ico)$/;

const failures = [];
const fail = (msg) => failures.push(msg);

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? walk(p) : [path.relative(ROOT, p).split(path.sep).join('/')];
  });
}

function directOriginal(rel) {
  try {
    return execFileSync('git', ['-C', DIRECT_REPO, 'show', `${PIN}:frontend/src/${rel}`], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
  } catch {
    return null;
  }
}

// Direct's lines with the listed edits applied: [{ text, n }] (n = Direct line, null for an added line).
function expected(rel, directLines) {
  const edits = EDITS[rel] || [];
  const out = [];
  const byStart = new Map();
  for (const e of edits) {
    const at = e.del ? e.del[0] : e.after;
    const first = directLines[at - 1];
    if (first === undefined || !first.startsWith(e.expect)) {
      fail(`${rel}: listed ${e.kind} edit at Direct line ${at} expects "${e.expect}…", Direct has: ${JSON.stringify(first)}`);
    }
    byStart.set(e.del ? e.del[0] : e.after + 0.5, e);
  }
  for (let i = 1; i <= directLines.length; i += 1) {
    const e = byStart.get(i);
    if (e) {
      for (const a of e.add) out.push({ text: a, n: null, kind: e.kind });
      i = e.del[1];
      continue;
    }
    const before = directLines[i - 1];
    const text = rewrite(before);
    out.push({ text, n: i, kind: text === before ? null : 'path', direct: before });
    const ins = byStart.get(i + 0.5);
    if (ins) for (const a of ins.add) out.push({ text: a, n: null, kind: ins.kind });
  }
  return out;
}

// Line diff (LCS) between what the allowed edits produce and the file on disk; prints every other change.
function compare(rel, exp, ours) {
  const n = exp.length;
  const m = ours.length;
  const dp = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      dp[i][j] = exp[i].text === ours[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  let i = 0;
  let j = 0;
  const bad = [];
  while (i < n || j < m) {
    if (i < n && j < m && exp[i].text === ours[j]) { i += 1; j += 1; continue; }
    if (j < m && (i === n || dp[i][j + 1] >= dp[i + 1][j])) {
      bad.push(`  ${rel}:${j + 1} not an allowed edit\n    ours:   ${ours[j]}`);
      j += 1;
    } else {
      const e = exp[i];
      bad.push(`  ${rel}:${j + 1} missing ${e.n ? `(Direct line ${e.n})` : '(a listed edit)'}\n    direct: ${e.n ? e.direct ?? e.text : '-'}\n    wanted: ${e.text}`);
      i += 1;
    }
  }
  if (bad.length) fail(`${rel}: changed beyond the allowed edits\n${bad.join('\n')}`);
}

// In-app absolute paths left in a copy: anything quoted that starts with '/', other than /api/, /direct, assets
// and the hand-checked NOT_ROUTES.
function scanPaths(rel, lines) {
  const allowed = NOT_ROUTES[rel] || [];
  const re = /(['"`])\/[^'"`\s]*/g;
  lines.forEach((line, idx) => {
    for (const m of line.matchAll(re)) {
      const lit = m[0];
      const p = lit.slice(1);
      if (p.startsWith('/api/') || p === '/direct' || /^\/direct[/?#'"`]/.test(p) || ASSET_RE.test(p) || allowed.includes(lit)) continue;
      fail(`${rel}:${idx + 1} in-app path outside /direct: ${lit}\n    ${line.trim()}`);
    }
  });
}

// Relative imports of a file under direct/ that stay inside direct/.
function imports(rel) {
  const text = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  const out = [];
  for (const m of text.matchAll(/(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+)['"](\.{1,2}\/[^'"]+)['"]/g)) {
    const abs = path.resolve(path.dirname(path.join(ROOT, rel)), m[1]);
    const r = path.relative(ROOT, abs).split(path.sep).join('/');
    if (r.startsWith('..')) continue;   // a shell file reaching this app
    if (!fs.existsSync(abs)) fail(`${rel}: import ${m[1]} does not resolve`);
    else out.push(r);
  }
  return out;
}

const files = walk(ROOT).sort();
const counts = { identical: 0, edited: 0, shell: 0 };
const report = [];
for (const [rel, [ours, line]] of Object.entries(REEXPORT)) {
  if (!files.includes(rel)) continue;
  if (fs.readFileSync(path.join(ROOT, rel), 'utf8') !== `${line}\n`) fail(`${rel}: must be exactly the line ${line}`);
  if (fs.readFileSync(path.join(SRC, ours), 'utf8') !== directOriginal(rel)) {
    fail(`${rel}: src/${ours} is no longer Direct's ${rel} at ${PIN} byte for byte, so Direct's screens changed with it`);
  }
}
for (const rel of files) {
  if (SHELL[rel]) { counts.shell += 1; report.push(`  shell    ${rel}: ${SHELL[rel]}`); continue; }
  const orig = directOriginal(rel);
  if (orig === null) { fail(`${rel}: no Direct original at ${PIN} and not a listed shell file`); continue; }
  const ours = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  if (ours === orig) {
    counts.identical += 1;
    if (EDITS[rel]) fail(`${rel}: edits are listed for it but the file is identical to Direct's`);
  } else {
    const exp = expected(rel, orig.split('\n'));
    compare(rel, exp, ours.split('\n'));
    const paths = exp.filter((e) => e.kind === 'path').map((e) => e.n);
    const listed = (EDITS[rel] || []).map((e) => (e.del
      ? `${e.kind} Direct ${e.del[0]}-${e.del[1]} -${e.del[1] - e.del[0] + 1} +${e.add.length}`
      : `${e.kind} after Direct ${e.after} +${e.add.length}`));
    if (paths.length) listed.unshift(`path Direct line${paths.length === 1 ? '' : 's'} ${paths.join(', ')}`);
    counts.edited += 1;
    report.push(`  edited   ${rel}: ${listed.join('; ')}`);
  }
  scanPaths(rel, ours.split('\n'));
}
for (const rel of Object.keys(EDITS)) if (!files.includes(rel)) fail(`${rel}: edits listed but the file is not in src/direct/`);
for (const rel of LEFT_OUT) if (files.includes(rel)) fail(`${rel}: left out on purpose, must not be copied`);

// Every copy must be imported (directly or not) by the kept screens or DirectSection.
const reached = new Set();
const stack = [...ROOTS];
for (const r of ROOTS) if (!files.includes(r)) fail(`${r}: kept screen missing`);
while (stack.length) {
  const r = stack.pop();
  if (reached.has(r) || !files.includes(r)) continue;
  reached.add(r);
  stack.push(...imports(r));
}
for (const rel of files) if (!reached.has(rel) && !SHELL[rel]) fail(`${rel}: copied but not imported by any kept screen`);

console.log(`Direct copies vs ../Direct_Inventory@${PIN}: ${files.length} files = ${counts.identical} identical, ${counts.edited} edited, ${counts.shell} shell`);
console.log(report.join('\n'));
if (failures.length) {
  console.log(`\nFAILED (${failures.length}):\n${failures.join('\n')}`);
  process.exit(1);
}
console.log('OK: only the allowed edits; no in-app path outside /direct; every copy is used.');
