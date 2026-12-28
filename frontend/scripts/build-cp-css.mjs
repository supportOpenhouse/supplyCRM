// Writes src/cp/cp.css: CP Inventory Portal's styles.css (../CP-Inventory-Portal at PIN), scoped to `.cp-scope` (the wrapper
// src/cp/CpSection.jsx draws around CP's screens), so it can't change any page of ours. Run it again whenever ours changes:
//   node frontend/scripts/build-cp-css.mjs           writes src/cp/cp.css
//   node frontend/scripts/build-cp-css.mjs --check   exits 1 if src/cp/cp.css is not what it would write (check-copy.mjs cp runs it)
// Rules (the counts are written at the top of the output):
//   - every selector gets `.cp-scope ` in front (selector lists split). :root / html / body / #root become `.cp-scope`;
//     a selector that starts on <html> ([data-theme='dark'] …) gets it after that part: `[data-theme='dark'] .cp-scope …`.
//     So CP's variables are set on the wrapper and every CP rule is one class stronger than it was, in CP's order.
//   - @media / @supports keep their condition; their rules are scoped the same way.
//   - a CP rule identical to one of ours is KEPT (scoped): dropping it would leave ours, one class weaker, to lose to CP's
//     other rules (CP's .btn-primary:hover is ours byte for byte; dropped, `.cp-scope .btn-primary` would beat it and CP's
//     buttons would lose their hover). Only document rules (html / body / :root / #root / [data-theme]) that ours has byte for
//     byte (whitespace normalised, same @media) and that read no var() are dropped: ours already styles the page so, and kept
//     they would land on the wrapper (`html, body, #root { height: 100% }`). One with a var() is kept, so it reads CP's values.
//   - @keyframes stay global (they can't be scoped). One identical to ours is dropped; one with a name ours also has but another
//     body is renamed `cp-<name>`, and so is every animation / animation-name here that uses it, so ours keeps its own. Of two CP
//     @keyframes with one name only the last is kept (the only one CP's browser used).
//   - CP's @import (Google Fonts) is ours byte for byte: dropped. Comments are dropped.
//   - rules whose selectors are all ::view-transition-* (CP's theme-swap curtain on the whole document, run by CP's
//     ThemeContext, which isn't copied: ours is used) are dropped; they can't be scoped.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PIN = '1a384fe';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const OURS = path.resolve(HERE, '../src/styles.css');
const OUT = path.resolve(HERE, '../src/cp/cp.css');
const CP_REPO = path.resolve(HERE, '../../../CP-Inventory-Portal');
const SCOPE = '.cp-scope';

// ---- parsing (plain CSS: rules, @media / @supports groups, @keyframes / @font-face blocks, @import statements) ----
function skipString(s, i) {
  const q = s[i];
  let j = i + 1;
  while (j < s.length && s[j] !== q) j += s[j] === '\\' ? 2 : 1;
  return j + 1;
}

function stripComments(s) {
  let out = '';
  let i = 0;
  while (i < s.length) {
    if (s[i] === '"' || s[i] === "'") { const j = skipString(s, i); out += s.slice(i, j); i = j; continue; }
    if (s[i] === '/' && s[i + 1] === '*') { const j = s.indexOf('*/', i + 2); i = j < 0 ? s.length : j + 2; out += ' '; continue; }
    out += s[i];
    i += 1;
  }
  return out;
}

function closeBrace(s, open) {
  let depth = 0;
  for (let i = open; i < s.length; i += 1) {
    if (s[i] === '"' || s[i] === "'") { i = skipString(s, i) - 1; continue; }
    if (s[i] === '{') depth += 1;
    if (s[i] === '}' && --depth === 0) return i;
  }
  throw new Error(`unclosed { at ${open}`);
}

const GROUPS = new Set(['media', 'supports']);
const BLOCKS = new Set(['keyframes', 'font-face']);
function parse(s, i = 0, nested = false) {
  const nodes = [];
  let start = i;
  let paren = 0;
  for (; i < s.length; i += 1) {
    const c = s[i];
    if (c === '"' || c === "'") { i = skipString(s, i) - 1; continue; }
    if (c === '(') paren += 1;
    if (c === ')') paren -= 1;
    if (paren) continue;
    if (c === ';') {
      const text = ws(s.slice(start, i));
      if (!/^@import\b/.test(text)) throw new Error(`unexpected statement: ${text}`);
      nodes.push({ type: 'import', text });
      start = i + 1;
    } else if (c === '{') {
      const prelude = ws(s.slice(start, i));
      const at = prelude.match(/^@([\w-]+)/);
      if (at && GROUPS.has(at[1])) {
        const r = parse(s, i + 1, true);
        nodes.push({ type: 'group', prelude, nodes: r.nodes });
        i = r.i;
      } else if (at && BLOCKS.has(at[1])) {
        const j = closeBrace(s, i);
        nodes.push({ type: at[1], prelude, body: s.slice(i + 1, j) });
        i = j;
      } else if (at) {
        throw new Error(`unhandled at-rule: ${prelude}`);
      } else {
        const j = closeBrace(s, i);
        const body = s.slice(i + 1, j);
        if (body.includes('{')) throw new Error(`nested rule in ${prelude}`);
        nodes.push({ type: 'rule', selector: prelude, body });
        i = j;
      }
      start = i + 1;
    } else if (c === '}') {
      if (!nested) throw new Error(`stray } at ${i}`);
      if (ws(s.slice(start, i))) throw new Error(`text before } at ${i}`);
      return { nodes, i };
    }
  }
  if (nested) throw new Error('unclosed group');
  if (ws(s.slice(start))) throw new Error('trailing text');
  return { nodes, i };
}

// ---- normalising (whitespace only) ----
function ws(s) { return s.replace(/\s+/g, ' ').trim(); }
// Split on `sep` outside (), [] and strings.
function splitTop(s, sep) {
  const out = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < s.length; i += 1) {
    const c = s[i];
    if (c === '"' || c === "'") { i = skipString(s, i) - 1; continue; }
    if (c === '(' || c === '[') depth += 1;
    if (c === ')' || c === ']') depth -= 1;
    if (c === sep && depth === 0) { out.push(s.slice(start, i)); start = i + 1; }
  }
  out.push(s.slice(start));
  return out;
}
const selectors = (sel) => splitTop(sel, ',').map(ws);
const declarations = (body) => splitTop(body, ';').map(ws).filter(Boolean).map((d) => {
  const k = d.indexOf(':');
  return k < 0 ? d : `${ws(d.slice(0, k))}: ${ws(d.slice(k + 1))}`;
});
const keyOfRule = (ctx, n) => `${ctx}\u0000${selectors(n.selector).join(',')}\u0000${declarations(n.body).join(';')}`;
const kfName = (n) => n.prelude.replace(/^@keyframes\s+/, '');
const kfBody = (n) => ws(n.body).replace(/\s*([{};:,])\s*/g, '$1');

// What ours has: its rules (for the document-rule check), @keyframes by name (the last wins), @imports.
function index(nodes, ours = { rules: new Set(), keyframes: new Map(), imports: new Set() }, ctx = '') {
  for (const n of nodes) {
    if (n.type === 'rule') ours.rules.add(keyOfRule(ctx, n));
    else if (n.type === 'group') index(n.nodes, ours, `${ctx}${n.prelude}|`);
    else if (n.type === 'keyframes') ours.keyframes.set(kfName(n), kfBody(n));
    else if (n.type === 'import') ours.imports.add(n.text);
  }
  return ours;
}

// ---- scoping one selector ----
// The first compound selector (up to the first combinator or space outside [] and ()).
function firstCompound(sel) {
  let depth = 0;
  for (let i = 0; i < sel.length; i += 1) {
    const c = sel[i];
    if (c === '"' || c === "'") { i = skipString(sel, i) - 1; continue; }
    if (c === '(' || c === '[') depth += 1;
    if (c === ')' || c === ']') depth -= 1;
    if (depth === 0 && (c === ' ' || c === '>' || c === '+' || c === '~')) return [sel.slice(0, i), sel.slice(i)];
  }
  return [sel, ''];
}
// A selector for the document itself: html / body / :root / #root, or <html> with a [data-theme] attribute.
function isDocument(sel) {
  const [first, rest] = firstCompound(sel);
  return !rest && (/^(:root|html|body|#root)$/.test(first) || /^(:root|html)?\[data-theme[^\]]*\]$/.test(first));
}
function scope(sel) {
  if (/::view-transition/.test(sel)) return null;
  const [first, rest] = firstCompound(sel);
  if (/^(:root|html|body|#root)$/.test(first)) return SCOPE + rest;
  if (/^(:root|html)?\[data-theme/.test(first)) return `${first} ${SCOPE}${rest}`;
  if (/^(:root|html|body)\b/.test(first)) throw new Error(`unhandled document selector: ${sel}`);
  return `${SCOPE} ${sel}`;
}

// ---- building ----
function build() {
  const cpText = execFileSync('git', ['-C', CP_REPO, 'show', `${PIN}:frontend/src/styles.css`], { encoding: 'utf8' });
  const cp = parse(stripComments(cpText)).nodes;
  const ours = index(parse(stripComments(fs.readFileSync(OURS, 'utf8'))).nodes);
  const stats = { rules: 0, kept: 0, documentSame: 0, viewTransition: 0, keyframes: 0, keyframesKept: 0, renamed: [], imports: 0 };

  // @keyframes: CP's last definition per name; renamed when ours has the name with another body.
  const cpKeyframes = new Map();
  (function walk(nodes) { for (const n of nodes) { if (n.type === 'keyframes') cpKeyframes.set(kfName(n), kfBody(n)); if (n.type === 'group') walk(n.nodes); } })(cp);
  const rename = new Map();
  for (const [name, body] of cpKeyframes) if (ours.keyframes.has(name) && ours.keyframes.get(name) !== body) rename.set(name, `cp-${name}`);
  stats.renamed = [...rename].map(([a, b]) => `${a} -> ${b}`);
  const renameRe = rename.size ? new RegExp(`(^|[\\s,])(${[...rename.keys()].join('|')})(?=$|[\\s,])`, 'g') : null;
  const renameIn = (decl) => (renameRe && /^(animation|animation-name)\s*:/.test(decl)
    ? decl.replace(/:(.*)$/, (m, v) => `:${v.replace(renameRe, (x, pre, name) => pre + rename.get(name))}`) : decl);
  const emittedKf = new Set();

  function emit(nodes, ctx, indent) {
    const out = [];
    for (const n of nodes) {
      if (n.type === 'import') {
        stats.imports += 1;
        if (!ours.imports.has(n.text)) out.push(`${indent}${n.text};`);
      } else if (n.type === 'rule') {
        stats.rules += 1;
        const decls = declarations(n.body).map(renameIn);
        const sels = [...new Set(selectors(n.selector).map(scope).filter(Boolean))];
        if (!sels.length) { stats.viewTransition += 1; continue; }
        if (selectors(n.selector).every(isDocument) && !decls.some((d) => d.includes('var('))
            && ours.rules.has(keyOfRule(ctx, { selector: n.selector, body: decls.join(';') }))) { stats.documentSame += 1; continue; }
        stats.kept += 1;
        out.push(`${indent}${sels.join(', ')} { ${decls.join('; ')}; }`);
      } else if (n.type === 'group') {
        const inner = emit(n.nodes, `${ctx}${n.prelude}|`, `${indent}  `);
        if (inner.length) out.push(`${indent}${n.prelude} {`, ...inner, `${indent}}`);
      } else if (n.type === 'keyframes') {
        stats.keyframes += 1;
        const name = kfName(n);
        const body = kfBody(n);
        // Only CP's last definition of a name counts; an identical one in ours already serves it.
        if (cpKeyframes.get(name) !== body || emittedKf.has(name)) continue;
        if (ours.keyframes.get(name) === body) continue;
        emittedKf.add(name);
        stats.keyframesKept += 1;
        out.push(`${indent}@keyframes ${rename.get(name) || name} { ${ws(n.body)} }`);
      } else {
        out.push(`${indent}${n.prelude} { ${ws(n.body)} }`);   // @font-face: global, as CP has it
      }
    }
    return out;
  }
  const body = emit(cp, '', '');
  const head = [
    `/* GENERATED by frontend/scripts/build-cp-css.mjs from ../CP-Inventory-Portal@${PIN} frontend/src/styles.css: do not edit, run the script.`,
    '   CP\'s styles scoped to .cp-scope (src/cp/CpSection.jsx), so nothing outside it changes. Every selector starts with .cp-scope;',
    '   :root / html / body / #root = .cp-scope; [data-theme=…] X = [data-theme=…] .cp-scope X. Rules identical to ours are kept (see the script).',
    `   ${stats.rules} CP rules: ${stats.kept} kept, ${stats.documentSame} dropped (document rules ours has byte for byte, no var()), `
      + `${stats.viewTransition} dropped (::view-transition-*, whole document).`,
    `   ${stats.keyframes} @keyframes: ${stats.keyframesKept} kept, the rest identical to ours or overridden in CP; renamed: ${stats.renamed.join(', ') || 'none'}.`,
    `   @import: ${stats.imports} (ours byte for byte, dropped). Comments dropped. */`,
  ];
  return { css: `${[...head, ...body].join('\n')}\n`, stats };
}

const { css, stats } = build();
if (process.argv.includes('--check')) {
  const now = fs.existsSync(OUT) ? fs.readFileSync(OUT, 'utf8') : '';
  if (now !== css) {
    console.log('FAILED: src/cp/cp.css is not what build-cp-css.mjs makes from CP\'s styles.css and ours today: run node frontend/scripts/build-cp-css.mjs');
    process.exit(1);
  }
  console.log('OK: src/cp/cp.css is up to date.');
} else {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, css);
  console.log(`wrote src/cp/cp.css: ${JSON.stringify(stats)}`);
}
