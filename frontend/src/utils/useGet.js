import { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client.js';

// GET `url` and keep the last good answer on screen while the next one loads. `reload` asks again.
export default function useGet(url) {
  const [state, setState] = useState({ data: null, error: null });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let live = true;
    api.get(url).then((data) => live && setState({ data, error: null })).catch((e) => live && setState((p) => ({ ...p, error: e.data?.error || e.message })));
    return () => { live = false; };
  }, [url, turn]);
  return { ...state, reload: useCallback(() => setTurn((n) => n + 1), []) };
}
