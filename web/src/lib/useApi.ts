import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { api } from "./api";
import {
  getGlobalSelectedSchoolId,
  subscribeToSchoolSelection,
} from "./schoolSelection";
// Cache is separated by school to prevent cross-school data leakage.
const cache = new Map<string, unknown>();

function getCacheKey(path: string, schoolId: string | null) {
  return `${schoolId ?? "no-school"}:${path}`;
}

export function invalidate(prefix: string) {
  for (const key of cache.keys()) {
    if (key.endsWith(`:${prefix}`) || key.includes(`:${prefix}`)) {
      cache.delete(key);
    }
  }
}

export function useApi<T>(path: string | null) {
const schoolId = useSyncExternalStore(
  subscribeToSchoolSelection,
  getGlobalSelectedSchoolId,
  getGlobalSelectedSchoolId,
);
  const cacheKey = path ? getCacheKey(path, schoolId) : null;

  const [data, setData] = useState<T | undefined>(() =>
    cacheKey ? (cache.get(cacheKey) as T | undefined) : undefined,
  );
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(path));
  const latest = useRef(cacheKey);

  const load = useCallback(async () => {
    if (!path || !cacheKey) return;

    latest.current = cacheKey;
    setLoading(true);
    setError(null);

    try {
      const result = await api<T>(path);
      cache.set(cacheKey, result);

      if (latest.current === cacheKey) {
        setData(result);
      }
    } catch (err) {
      if (latest.current === cacheKey) {
        setError(err as Error);
      }
    } finally {
      if (latest.current === cacheKey) {
        setLoading(false);
      }
    }
  }, [path, cacheKey]);

  useEffect(() => {
    latest.current = cacheKey;
    setData(cacheKey ? (cache.get(cacheKey) as T | undefined) : undefined);

    if (path) {
      void load();
    } else {
      setLoading(false);
    }
  }, [path, cacheKey, load]);

  return { data, error, loading, reload: load, setData };
}
