// Kept so the Phase 2 notes keep working: the check is check-copy.mjs now (one script, a config per copied app).
process.argv.splice(2, Infinity, 'direct');
await import('./check-copy.mjs');
