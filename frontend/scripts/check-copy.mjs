// Local check (needs the source repo next to this one): every file under src/<root>/ is the source app's file at its PIN,
// changed only by the edits its plan allows. One config per copied app:
//   direct  src/direct/ vs ../Direct_Inventory@5ac2347 (docs/supply-merge-phase2-plan.md, Task 6)
//   cp      src/cp/     vs ../CP-Inventory-Portal@1a384fe (docs/supply-merge-phase3-plan.md, Tasks 5-6)
// The allowed edits:
//   path         in-app paths gain the section's prefix ('/' -> '/direct', '/leads' -> '/direct/leads', ...), matched by pattern
//   ticket       the ticket bits, listed in the config by file and source line
//   dialer       anything that only reaches the dialer / Live Calls (Direct; none were needed)
//   switched_off the "Switched off until swap day" message on a switched-off job route's answer, listed in the config
//   accounts     Direct's user accounts (add, email, phone, role, active) are off its Users screen, listed in the config
//   portal       an element the source renders through a portal, outside the section's wrapper, gets its own wrapper
//                (cp: <div className="cp-scope cp-portal">, so CP's scoped styles reach it; ruling, Task 6), listed in the config
//   transport    a request the source makes by hand goes out through this app's one client instead (cp: cloudinary.js's
//                upload; ruling, Task 6), listed in the config
// Also fails when a copied file still holds an in-app path outside the prefix, when a copy is not imported by the kept
// screens, when a left-out file is present, when a re-export points at a file of ours that is no longer the source's file
// byte for byte, or when a config's own extra check fails (cp: src/cp/cp.css is what build-cp-css.mjs makes today).
// Run: node frontend/scripts/check-copy.mjs direct|cp
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { DIRECT_PAGES } from '../src/direct/pages.js';
import { CP_PAGES } from '../src/cp/pages.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC = path.resolve(HERE, '../src');

// ------------------------------------------------------------------------------------------------------------- direct
const DIRECT_OFF = 'Switched off until swap day: this still runs in Direct Inventory.';
const DIRECT_REEXPORT = {
  // Byte-identical to this app's own file (checked at the final review, 26 Dec), so the copy is one line re-exporting ours.
  // Checked below: the line, and that ours is still Direct's file at PIN byte for byte (else Direct's screens would change).
  'utils/format.js': ['utils/format.js', "export * from '../../utils/format.js';"],
  'components/icons.jsx': ['components/icons.jsx', "export * from '../../components/icons.jsx';"],
  'components/TruckLoader.jsx': ['components/TruckLoader.jsx', "export { default, TableLoader, TruckLoader } from '../../components/TruckLoader.jsx';"],
  'utils/useModalExit.js': ['utils/useModalExit.js', "export * from '../../utils/useModalExit.js';"],
  'utils/toast.js': ['utils/toast.js', "export * from '../../utils/toast.js';"],
  'utils/festive.js': ['utils/festive.js', "export * from '../../utils/festive.js';"],
};
const DIRECT = {
  label: 'Direct',
  repo: 'Direct_Inventory',
  pin: '5ac2347',
  root: 'direct',
  pages: DIRECT_PAGES,
  section: 'DirectSection.jsx',
  roots: ['DirectProfile.jsx'],   // drawn by ../pages/Profile.jsx, not by a row of the page table
  reexport: DIRECT_REEXPORT,
  // Written for this app, not copies: no diff check.
  shell: {
    'api/client.js': "an instance of this app's one client (src/api/client.js): Direct's /api/ -> /api/direct/ rewrite and TTL rules (ticket rules out), no veil, no 'Saved' toast on switched_off",
    'contexts/AuthContext.jsx': "adapter: Direct's useAuth() on top of ours (Task 5)",
    'contexts/ThemeContext.jsx': 're-exports ours (Task 5)',
    'DirectSection.jsx': "provider + Direct's topbar buttons and bells, portalled (Tasks 5, 6)",
    'DirectProfile.jsx': "Direct's My Profile, on our own profile page (user, 28 Dec)",
    'pages.js': 'the page table: routes (App.jsx), sidebar + titles (Layout.jsx), kept screens + route names (here)',
    ...Object.fromEntries(Object.entries(DIRECT_REEXPORT).map(([rel, [ours]]) => [rel, `re-exports src/${ours} (Direct's was byte-identical to it)`])),
  },
  // Left out on purpose (user, 26 Dec: no Tickets, no dialer / Live Calls, no Direct Logs; Layout/Login are ours).
  leftOut: ['components/Layout.jsx', 'pages/Login.jsx', 'pages/Logs.jsx', 'pages/Tickets.jsx', 'pages/Dialer.jsx',
    'pages/DialerPrevious.jsx', 'pages/LiveCalls.jsx', 'pages/MyProfile.jsx', 'components/CreateTicketButton.jsx', 'components/CreateTicketModal.jsx',
    'components/TicketModal.jsx', 'components/MissReasonModal.jsx', 'api/mock.js'],
  // Edits other than path rewrites. Line numbers are Direct's at PIN; `expect` = start of Direct's first line there.
  //   { kind, del: [from, to], add: [...], expect }  replaces Direct lines from..to (inclusive) with `add`
  //   { kind, after: n, add: [...], expect }        inserts `add` after Direct line n (`expect` = that line)
  edits: {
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
        add: [`      if (r.switched_off) return window.alert('${DIRECT_OFF}');`] },
    ],
    'components/ReassignLeadsButton.jsx': [
      { kind: 'switched_off', after: 26, expect: "      const r = await api.post('/api/inventory/assign-missing'",
        add: [`      if (r.switched_off) return window.alert('${DIRECT_OFF}');`] },
    ],
    // The user accounts are off Direct's own Users screen (user, 28 Dec): it is "Lead areas" here, only who gets which leads. Accounts stay in Direct's app.
    'pages/Users.jsx': [
      { kind: 'accounts', del: [4, 4], expect: 'import { CITIES, formatDateShort }', add: ["import { formatDateShort } from '../utils/format.js';"] },
      { kind: 'accounts', del: [6, 6], expect: 'import SearchableMultiSelect', add: [] },
      { kind: 'accounts', del: [9, 11], expect: 'const ROLES = ', add: [] },
      { kind: 'accounts', del: [31, 32], expect: '  const [draft, setDraft]', add: [] },
      { kind: 'accounts', del: [41, 43], expect: '  // Manager applies only to RMs', add: [] },
      { kind: 'accounts', del: [58, 59], expect: '  const sortedUsers = useMemo', add: ['  const sortedUsers = useMemo(() => {', "    const people = users.filter((u) => u.is_active && u.role !== 'admin');   // who gets or oversees leads", '    if (!sort.field) return people;'] },
      { kind: 'accounts', del: [61, 61], expect: '    return [...users].sort(', add: ["    return [...people].sort((a, b) => { const av = keyOf(a), bv = keyOf(b); if (av < bv) return sort.dir === 'asc' ? -1 : 1; if (av > bv) return sort.dir === 'asc' ? 1 : -1; return 0; });"] },
      { kind: 'accounts', del: [64, 71], expect: '  function toggleCity(c)', add: [] },
      { kind: 'accounts', del: [74, 100], expect: '      <div className="card-block">', add: [] },
      { kind: 'accounts', del: [102, 102], expect: '        <h3>All users</h3>', add: ['        <h3>Who gets which leads</h3>'] },
      { kind: 'accounts', del: [105, 105], expect: '            <SortTh field="email"', add: [] },
      { kind: 'accounts', del: [107, 108], expect: '            <th>Phone</th>', add: [] },
      { kind: 'accounts', del: [115, 115], expect: '              <TableLoader colSpan={7} />', add: ['              <TableLoader colSpan={4} />'] },
      { kind: 'accounts', del: [118, 122], expect: '                <tr key={u.id} className=', add: ['                <tr key={u.id}>', "                  <td>{u.name || u.email}{u.role === 'manager' && <> <span className=\"role-chip\">Manager</span></>}</td>"] },
      { kind: 'accounts', del: [124, 124], expect: '                  <td><span className="usr-scope"', add: ['                  <td>{scopeSummary(u)}</td>'] },
    ],
    'components/UserEditModal.jsx': [
      { kind: 'accounts', del: [24, 25], expect: '  const [phone, setPhone]', add: [] },
      { kind: 'accounts', del: [55, 55], expect: '      const body = { is_active: isActive,', add: ['      const body = { manager_ids: managerIds, cities, micro_market: microMarkets, society: societies };'] },
      { kind: 'accounts', del: [68, 72], expect: '          <div>', add: [] },
      { kind: 'accounts', del: [80, 86], expect: '          <div>', add: [] },
    ],
    'pages/CallLog.jsx': [
      { kind: 'switched_off', after: 100, expect: '      const r = await api.post(`/api/bonvoice/calls/sync',
        add: [`      if (r.switched_off) return toast('${DIRECT_OFF}', 'info');`] },
    ],
  },
  // Absolute-path literals in copies that are not in-app routes, each checked by hand.
  notRoutes: {
    'utils/reportFilters.js': ['"/g,'],                      // regex /"/g
    'components/MeetingCallModal.jsx': ["'/"],               // comment: ('incoming'/'outgoing')
    'components/SearchableMultiSelect.jsx': ['`/'],          // comment: `value`/`onChange`
    'components/NotificationBell.jsx': ['`/'],               // comment: `.length`/`.map`
    'components/CpMatchesModal.jsx': ["'/image/upload/", '`/image/upload/${t}/'],   // Cloudinary URL parts
  },
};

// ----------------------------------------------------------------------------------------------------------------- cp
// Task 5 listed the shell; Task 6 copied the Submissions closure (pages/Submissions.jsx and every file it imports, ticket
// files left out) with the edits below. No re-exports: no file of the closure is byte-identical to one of ours (presetOrder.js
// equals Direct's copy, not ours).
const CP = {
  label: 'CP',
  repo: 'CP-Inventory-Portal',
  pin: '1a384fe',
  root: 'cp',
  pages: CP_PAGES,
  section: 'CpSection.jsx',
  reexport: {},
  shell: {
    'api.js': "one line: CP's copies import '../api', which is ./api/client.js",
    'api/client.js': "CP's api.js on an instance of this app's one client (src/api/client.js): /api/ -> /api/cp/, our token, CP's TTL rules (ticket rules and helpers out); differences listed in its header",
    'contexts/AuthContext.jsx': "adapter: CP's useAuth() from /api/cp/me on top of ours (Task 5)",
    'CpSection.jsx': "provider + the .cp-scope wrapper + what CP's Layout gave the screens: its Toast, the topbar Add Inventory button (Task 5)",
    'pages.js': 'the page table: routes (App.jsx), sidebar + titles (Layout.jsx), kept screens + route names (here)',
    'cp.css': 'CP\'s styles.css scoped to .cp-scope, generated by scripts/build-cp-css.mjs (checked below)',
    'cp-shell.css': "this app's rules for the copies: the portal wrappers draw no box; CP's own value back where our styles.css reaches in (Task 6)",
  },
  // Left out on purpose (user, 28 Dec: only the Submissions screen, tickets stay in CP; Layout/Login are ours).
  leftOut: ['components/Layout.jsx', 'pages/Login.jsx', 'pages/Home.jsx', 'pages/Tickets.jsx', 'pages/Logs.jsx', 'pages/Users.jsx',
    'pages/Impersonator.jsx', 'pages/CpApp.jsx', 'pages/Profile.jsx', 'components/tickets/CreateTicketButton.jsx',
    'components/tickets/CreateTicketModal.jsx', 'components/tickets/TicketModal.jsx', 'components/tickets/TicketsSection.jsx',
    'components/tickets/ticketStatus.js'],
  // Edits other than path rewrites (none were needed: the closure has no in-app path). Line numbers are CP's at PIN.
  edits: {
    'components/submissions/SubmissionSections.jsx': [
      { kind: 'ticket', del: [35, 35], expect: "import TicketsSection from '../tickets/TicketsSection.jsx';", add: [] },
      { kind: 'ticket', del: [254, 254], expect: '    const canCreateTickets = ', add: [] },
      { kind: 'ticket', del: [263, 263], expect: '            Column order: Status, Notes, Chat, Tickets, ',
        add: ['            Column order: Status, Notes, Chat, Unit details, Pricing,'] },   // comment
      // The row expand's Tickets column (the next column moves up, as an empty one collapses in CP).
      { kind: 'ticket', del: [284, 286], expect: '          <div className="expand-col">', add: [] },
      // The popup's / masonry's Tickets card: the cards around it close up.
      { kind: 'ticket', del: [331, 331], expect: '        <TicketsSection ', add: [] },
    ],
    'components/submissions/SectionsSkeleton.jsx': [
      { kind: 'ticket', del: [23, 23], expect: '// Chat, Tickets, Unit details',
        add: ['// Chat, Unit details, Pricing, Activity, Attachments). Counter Offer'] },   // comment
      { kind: 'ticket', del: [29, 29], expect: "  { titles: ['Tickets'], rows: 2 },", add: [] },   // the loading Tickets column
    ],
    'pages/Submissions.jsx': [
      // Select / Download CSV, portalled into our topbar's #topbar-actions.
      { kind: 'portal', del: [693, 693], expect: '        <>', add: ['        <div className="cp-scope cp-portal">'] },
      { kind: 'portal', del: [715, 715], expect: '        </>,', add: ['        </div>,'] },
    ],
    'components/SearchableMultiSelect.jsx': [
      // The dropdown menu, portalled to <body>.
      { kind: 'portal', after: 107, expect: '    ? createPortal(', add: ['        <div className="cp-scope cp-portal">'] },
      { kind: 'portal', del: [130, 130], expect: '        </div>,', add: ['        </div>', '        </div>,'] },
    ],
    'cloudinary.js': [
      // CP: XHR to VITE_API_BASE_URL/media/upload with its cookie (+ getToken()'s header in a "View as CP" tab). Here the same
      // XHR is opened by the shared client (cp/api/client.js openUpload): /api/cp/media/upload, our token, our 401 rule.
      { kind: 'transport', del: [11, 11], expect: ' *   VITE_API_BASE_URL ',
        add: [" *   (the upload POST goes through the shared client, ./api's openUpload, to /api/cp/media/upload)"] },   // comment
      { kind: 'transport', del: [14, 14], expect: "import { getToken } from './auth';", add: ["import { API_BASE, openUpload } from './api';"] },
      { kind: 'transport', del: [17, 17], expect: 'const API_BASE = import.meta.env.VITE_API_BASE_URL', add: [] },
      { kind: 'transport', del: [72, 77], expect: "    xhr.open('POST', `${API_BASE}/media/upload`, true);",
        add: ['    // Through the shared client (./api): our Bearer token, our 401 rule, sent to /api/cp/media/upload.',
          '    openUpload(xhr, `${API_BASE}/media/upload`);'] },
    ],
  },
  notRoutes: {
    'auth.js': ['`/?impersonate=1#it=<jwt>'],   // comment: CP's "View as CP" tab address (behind the partner switch, not used here)
    'cloudinary.js': ["'/image/upload/", '`/image/upload/${transform}/'],   // Cloudinary URL parts
    'components/SearchableMultiSelect.jsx': ['`/'],                         // comment: `value`/`onChange`
    'components/submissions/BulkReassignRmModal.jsx': ['`/'],               // comment: `.modal`/`.btn-*`/`.inv-table`
    'components/submissions/BulkScheduleVisitModal.jsx': ['`/'],            // comment: `.modal`/`.btn-*`/`.inv-table`
    'pages/Submissions.jsx': ['`/'],                                        // comment: `reload`/`loadMoreStage`
  },
  extra() {
    try {
      execFileSync(process.execPath, [path.join(HERE, 'build-cp-css.mjs'), '--check'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
      return [];
    } catch (e) {
      return [`cp.css: ${(e.stdout || e.message).trim()}`];
    }
  },
};

const CONFIGS = { direct: DIRECT, cp: CP };
const cfg = CONFIGS[process.argv[2]];
if (!cfg) {
  console.log(`usage: node frontend/scripts/check-copy.mjs ${Object.keys(CONFIGS).join('|')}`);
  process.exit(2);
}
const { label, pin: PIN, reexport: REEXPORT, shell: SHELL, leftOut: LEFT_OUT, edits: EDITS, notRoutes: NOT_ROUTES } = cfg;
const ROOT = path.join(SRC, cfg.root);
const REPO = path.resolve(HERE, '../../..', cfg.repo);
const PREFIX = `/${cfg.root}`;

// The kept screens (the page table's loaders) and the section's own pieces: every copy must be reached from these.
function screen(p) {
  const m = String(p.load).match(/import\(\s*['"]\.\/(pages\/[^'"]+)['"]\s*\)/);
  if (!m) throw new Error(`src/${cfg.root}/pages.js ${p.path}: load must be () => import('./pages/<file>')`);
  return m[1];
}
const ROOTS = [cfg.section, ...(cfg.roots || []), ...new Set(cfg.pages.filter((p) => p.load).map(screen))];

// The source's route names = the first segment after the prefix of every row in the page table.
// A quoted literal starting with one of these (or '/' itself) is an in-app path.
const ROUTES = [...new Set(cfg.pages.map((p) => p.path.split('/')[2]).filter(Boolean))];
const Q = "['\"`]";
const ROOT_RE = new RegExp(`(${Q})/(?=${Q}|[?#])`, 'g');
const ROUTE_RE = new RegExp(`(${Q})/(?=(?:${ROUTES.join('|')})(?:${Q}|[?#/]))`, 'g');
// A hand-checked NOT_ROUTES literal (e.g. a comment's `value`/`onChange`) is left alone: it matters in an edited copy.
const literalAt = (s, i) => s.slice(i).match(/^(['"`])\/[^'"`\s]*/)[0];
const rewrite = (s, notRoutes = []) => s
  .replace(ROOT_RE, (m, q, i, str) => (notRoutes.includes(literalAt(str, i)) ? m : `${q}${PREFIX}`))
  .replace(ROUTE_RE, (m, q, i, str) => (notRoutes.includes(literalAt(str, i)) ? m : `${q}${PREFIX}/`));

const ASSET_RE = /\.(png|gif|svg|jpe?g|webp|ico)$/;

const failures = [];
const fail = (msg) => failures.push(msg);

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? walk(p) : [path.relative(ROOT, p).split(path.sep).join('/')];
  });
}

function original(rel) {
  try {
    return execFileSync('git', ['-C', REPO, 'show', `${PIN}:frontend/src/${rel}`], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
  } catch {
    return null;
  }
}

// The source's lines with the listed edits applied: [{ text, n }] (n = source line, null for an added line).
function expected(rel, srcLines) {
  const edits = EDITS[rel] || [];
  const out = [];
  const byStart = new Map();
  for (const e of edits) {
    const at = e.del ? e.del[0] : e.after;
    const first = srcLines[at - 1];
    if (first === undefined || !first.startsWith(e.expect)) {
      fail(`${rel}: listed ${e.kind} edit at ${label} line ${at} expects "${e.expect}…", ${label} has: ${JSON.stringify(first)}`);
    }
    byStart.set(e.del ? e.del[0] : e.after + 0.5, e);
  }
  for (let i = 1; i <= srcLines.length; i += 1) {
    const e = byStart.get(i);
    if (e) {
      for (const a of e.add) out.push({ text: a, n: null, kind: e.kind });
      i = e.del[1];
      continue;
    }
    const before = srcLines[i - 1];
    const text = rewrite(before, NOT_ROUTES[rel]);
    out.push({ text, n: i, kind: text === before ? null : 'path', src: before });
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
      bad.push(`  ${rel}:${j + 1} missing ${e.n ? `(${label} line ${e.n})` : '(a listed edit)'}\n    ${`${cfg.root}:`.padEnd(8)}${e.n ? e.src ?? e.text : '-'}\n    wanted: ${e.text}`);
      i += 1;
    }
  }
  if (bad.length) fail(`${rel}: changed beyond the allowed edits\n${bad.join('\n')}`);
}

// In-app absolute paths left in a copy: anything quoted that starts with '/', other than /api/, the prefix, assets
// and the hand-checked NOT_ROUTES.
function scanPaths(rel, lines) {
  const allowed = NOT_ROUTES[rel] || [];
  const re = /(['"`])\/[^'"`\s]*/g;
  const inPrefix = new RegExp(`^${PREFIX}[/?#'"\`]`);
  lines.forEach((line, idx) => {
    for (const m of line.matchAll(re)) {
      const lit = m[0];
      const p = lit.slice(1);
      if (p.startsWith('/api/') || p === PREFIX || inPrefix.test(p) || ASSET_RE.test(p) || allowed.includes(lit)) continue;
      fail(`${rel}:${idx + 1} in-app path outside ${PREFIX}: ${lit}\n    ${line.trim()}`);
    }
  });
}

// A relative import resolved as the bundler does: the file itself, else with .js / .jsx, else its folder's index.
function resolveImport(abs) {
  for (const p of [abs, `${abs}.js`, `${abs}.jsx`, path.join(abs, 'index.js'), path.join(abs, 'index.jsx')]) {
    if (fs.existsSync(p) && fs.statSync(p).isFile()) return p;
  }
  return null;
}

// Relative imports of a file under the root that stay inside it.
function imports(rel) {
  const text = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  const out = [];
  for (const m of text.matchAll(/(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+)['"](\.{1,2}\/[^'"]+)['"]/g)) {
    // A commented-out import (CP: `// import CpThread from '../chat/CpThread.jsx';`) is not one.
    const lead = text.slice(text.lastIndexOf('\n', m.index) + 1, m.index).trim();
    if (lead.startsWith('//') || lead.startsWith('*') || lead.startsWith('/*')) continue;
    const abs = path.resolve(path.dirname(path.join(ROOT, rel)), m[1]);
    if (path.relative(ROOT, abs).startsWith('..')) continue;   // a shell file reaching this app
    const file = resolveImport(abs);
    if (!file) fail(`${rel}: import ${m[1]} does not resolve`);
    else out.push(path.relative(ROOT, file).split(path.sep).join('/'));
  }
  return out;
}

const files = walk(ROOT).sort();
const counts = { identical: 0, edited: 0, shell: 0 };
const report = [];
for (const [rel, [ours, line]] of Object.entries(REEXPORT)) {
  if (!files.includes(rel)) continue;
  if (fs.readFileSync(path.join(ROOT, rel), 'utf8') !== `${line}\n`) fail(`${rel}: must be exactly the line ${line}`);
  if (fs.readFileSync(path.join(SRC, ours), 'utf8') !== original(rel)) {
    fail(`${rel}: src/${ours} is no longer ${label}'s ${rel} at ${PIN} byte for byte, so ${label}'s screens changed with it`);
  }
}
for (const rel of files) {
  if (SHELL[rel]) { counts.shell += 1; report.push(`  shell    ${rel}: ${SHELL[rel]}`); continue; }
  const orig = original(rel);
  if (orig === null) { fail(`${rel}: no ${label} original at ${PIN} and not a listed shell file`); continue; }
  const ours = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  if (ours === orig) {
    counts.identical += 1;
    if (EDITS[rel]) fail(`${rel}: edits are listed for it but the file is identical to ${label}'s`);
  } else {
    const exp = expected(rel, orig.split('\n'));
    compare(rel, exp, ours.split('\n'));
    const paths = exp.filter((e) => e.kind === 'path').map((e) => e.n);
    const listed = (EDITS[rel] || []).map((e) => (e.del
      ? `${e.kind} ${label} ${e.del[0]}-${e.del[1]} -${e.del[1] - e.del[0] + 1} +${e.add.length}`
      : `${e.kind} after ${label} ${e.after} +${e.add.length}`));
    if (paths.length) listed.unshift(`path ${label} line${paths.length === 1 ? '' : 's'} ${paths.join(', ')}`);
    counts.edited += 1;
    report.push(`  edited   ${rel}: ${listed.join('; ')}`);
  }
  scanPaths(rel, ours.split('\n'));
}
for (const rel of Object.keys(EDITS)) if (!files.includes(rel)) fail(`${rel}: edits listed but the file is not in src/${cfg.root}/`);
for (const rel of LEFT_OUT) if (files.includes(rel)) fail(`${rel}: left out on purpose, must not be copied`);

// Every copy must be imported (directly or not) by the kept screens or the section.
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
for (const msg of cfg.extra ? cfg.extra() : []) fail(msg);

console.log(`${label} copies vs ../${cfg.repo}@${PIN}: ${files.length} files = ${counts.identical} identical, ${counts.edited} edited, ${counts.shell} shell`);
console.log(report.join('\n'));
if (failures.length) {
  console.log(`\nFAILED (${failures.length}):\n${failures.join('\n')}`);
  process.exit(1);
}
console.log(`OK: only the allowed edits; no in-app path outside ${PREFIX}; every copy is used.`);
