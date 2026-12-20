import { useCallback, useEffect, useRef, useState } from 'react';
import { useApi } from '../../hooks/useApi';

/** GET one URL. `reload` keeps the old data on screen until the new data arrives. */
export function useLoad<T>(url: string) {
  const { request } = useApi();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const turn = ++latest.current;
    try {
      const next = await request<T>('get', url);
      if (turn !== latest.current) return;
      setData(next);
      setError(null);
    } catch (e) {
      if (turn === latest.current) setError(e);
    }
  }, [request, url]);

  useEffect(() => {
    void reload();
    return () => {
      latest.current++;
    };
  }, [reload]);

  return { data, error, reload };
}
