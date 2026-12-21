import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

// Small cache shared by all pages: going back to a page shows its last data at
// once and refreshes it quietly (stale-while-revalidate).
const cache = new Map<string, unknown>();

export function invalidate(prefix: string) {
  for (const key of cache.keys()) if (key.startsWith(prefix)) cache.delete(key);
}

export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | undefined>(() => (path ? (cache.get(path) as T | undefined) : undefined));
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(path));
  const latest = useRef(path);

  const load = useCallback(async () => {
    if (!path) return;
    latest.current = path;
    setLoading(true);
    setError(null);
    try {
      const result = await api<T>(path);
      cache.set(path, result);
      if (latest.current === path) setData(result);
    } catch (err) {
      if (latest.current === path) setError(err as Error);
    } finally {
      if (latest.current === path) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    setData(path ? (cache.get(path) as T | undefined) : undefined);
    if (path) void load();
    else setLoading(false);
  }, [path, load]);

  return { data, error, loading, reload: load, setData };
}
