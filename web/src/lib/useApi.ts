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

  const [storedData, setStoredData] = useState<{
    key: string;
    value: T;
  } | null>(() => {
    if (!cacheKey || !cache.has(cacheKey)) return null;

    return {
      key: cacheKey,
      value: cache.get(cacheKey) as T,
    };
  });

  const data = storedData?.key === cacheKey
    ? storedData.value
    : undefined;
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
        setStoredData({ key: cacheKey, value: result });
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
    setStoredData(
      cacheKey && cache.has(cacheKey)
        ? { key: cacheKey, value: cache.get(cacheKey) as T }
        : null,
    );

    if (path) {
      void load();
    } else {
      setLoading(false);
    }
  }, [path, cacheKey, load]);

  const updateData = useCallback(
    (
      updater:
        | T
        | undefined
        | ((prev: T | undefined) => T | undefined),
    ) => {
      if (!cacheKey) {
        setStoredData(null);
        return;
      }

      // Read the latest value synchronously from the cache.
      const previous = cache.has(cacheKey)
        ? (cache.get(cacheKey) as T)
        : storedData?.key === cacheKey
          ? storedData.value
          : undefined;

      // Resolve the update outside React's state updater.
      const next =
        typeof updater === "function"
          ? (updater as (prev: T | undefined) => T | undefined)(
              previous,
            )
          : updater;

      if (next === undefined) {
        cache.delete(cacheKey);
        setStoredData(null);
        return;
      }

      cache.set(cacheKey, next);
      setStoredData({ key: cacheKey, value: next });
    },
    [cacheKey, storedData],
  );

  return { data, error, loading, reload: load, setData: updateData };
}
