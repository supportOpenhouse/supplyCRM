import { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client.js';

// GET `url` and keep the last good answer on screen while the next one loads. `reload` asks again.
// silent: no loading sign, for a page that refreshes itself. No url: nothing is asked.
export default function useGet(url, silent = false) {
  const [state, setState] = useState({ data: null, error: null });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (!url) return undefined;
    let live = true;
    api.get(url, { silent }).then((data) => live && setState({ data, error: null })).catch((e) => live && setState((p) => ({ ...p, error: e.data?.error || e.message })));
    return () => { live = false; };
  }, [url, turn, silent]);
  return { ...state, reload: useCallback(() => setTurn((n) => n + 1), []) };
}
