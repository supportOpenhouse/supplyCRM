import { useEffect, useState } from 'react';

// useState persisted to localStorage under `key` (JSON). Same idea as CP portal's hook.
export default function useStickyState(key, initial) {
  const [v, setV] = useState(() => {
    try { const s = localStorage.getItem(key); return s == null ? initial : JSON.parse(s); } catch { return initial; }
  });
  useEffect(() => { localStorage.setItem(key, JSON.stringify(v)); }, [key, v]);
  return [v, setV];
}
