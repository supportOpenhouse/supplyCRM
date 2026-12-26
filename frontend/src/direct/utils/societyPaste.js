// Pure logic behind pasting a society list into the Users → Edit society picker.
// Check: node frontend/src/utils/societyPaste.check.mjs

// What auto-assign compares on (case/space-insensitive).
export const lowerTrim = (s) => (s || '').trim().toLowerCase();
// Looser key for reading a paste: "Vvip Addresses" = "VVIP Addresses", "Gh-7" = "GH 7".
const key = (s) => (s || '').toLowerCase().replace(/[^a-z0-9]/g, '');

/** Pasted text → unique names. Splits on lines, tabs, commas and semicolons (no master name has one); drops "1. " / "- " bullets. */
export function splitList(text) {
  const seen = new Set();
  return (text || '').split(/[\r\n\t,;]+/)
    .map((s) => s.replace(/^\s*(?:[-•*]|\d+[.)])\s+/, '').trim())
    .filter((s) => key(s) && !seen.has(key(s)) && seen.add(key(s)));
}

/**
 * picked = real society names for the pasted ones: master names first, then names already on some
 * user's list (a few leads carry spellings the master lacks). All spellings of a name are picked,
 * because auto-assign needs the exact one. missed = pasted names that match nothing.
 */
export function matchSocieties(pasted, master, users) {
  const byKey = new Map();
  const seen = new Set();
  for (const name of [...master, ...users.flatMap((u) => u.society || [])]) {
    if (seen.has(lowerTrim(name))) continue;
    seen.add(lowerTrim(name));
    byKey.set(key(name), [...(byKey.get(key(name)) || []), name]);
  }
  const picked = [];
  const missed = [];
  for (const p of pasted) {
    const hit = byKey.get(key(p));
    if (hit) picked.push(...hit); else missed.push(p);
  }
  return { picked, missed };
}

/** [{society, rms: [name]}] for picked societies another active RM holds directly. */
export function findClashes(picked, target, users) {
  if (target.role !== 'rm') return [];
  const others = users.filter((u) => u.id !== target.id && u.role === 'rm' && u.is_active)
    .map((u) => ({ name: u.name || u.email, has: new Set((u.society || []).map(lowerTrim)) }));
  return picked
    .map((society) => ({ society, rms: others.filter((o) => o.has.has(lowerTrim(society))).map((o) => o.name) }))
    .filter((c) => c.rms.length);
}

/** current ∪ picked, without case-only duplicates. */
export function mergeSocieties(current, picked) {
  const have = new Set(current.map(lowerTrim));
  return [...current, ...picked.filter((s) => !have.has(lowerTrim(s)))];
}
