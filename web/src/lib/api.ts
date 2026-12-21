import { getGlobalSelectedSchoolId } from "./schoolSelection";
// Talks to the FastAPI backend. Login uses Supabase Auth in the browser
// (publishable key only); every data request goes to FastAPI with the user's token.
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Me, PublicConfig } from "./types";

const CONFIG_KEY = "vidyro.config";
const ME_KEY = "vidyro.me";

function read<T>(store: Storage, key: string): T | null {
  try {
    return JSON.parse(store.getItem(key) ?? "null") as T | null;
  } catch {
    return null;
  }
}
function write(store: Storage, key: string, value: unknown) {
  try {
    store.setItem(key, JSON.stringify(value));
  } catch {
    /* storage full or blocked */
  }
}

export const cachedMe = () => read<Me>(localStorage, ME_KEY);
export const saveMe = (me: Me) => write(localStorage, ME_KEY, me);
export function clearSessionCache() {
  try {
    localStorage.removeItem(ME_KEY);
    sessionStorage.removeItem(CONFIG_KEY);
  } catch {
    /* ignore */
  }
}

let configPromise: Promise<PublicConfig> | null = null;
export function getConfig(): Promise<PublicConfig> {
  if (!configPromise) {
    const cached = read<PublicConfig>(sessionStorage, CONFIG_KEY);
    configPromise = cached
      ? Promise.resolve(cached)
      : fetch("/api/config")
          .then((r) => {
            if (!r.ok) throw new Error(`Could not load settings (${r.status})`);
            return r.json() as Promise<PublicConfig>;
          })
          .then((cfg) => {
            write(sessionStorage, CONFIG_KEY, cfg);
            return cfg;
          })
          .catch((err) => {
            configPromise = null;
            throw err;
          });
  }
  return configPromise;
}

// supabase-js is loaded only when a page needs auth, so the landing page stays light.
let sbPromise: Promise<SupabaseClient> | null = null;
export function getSupabase(): Promise<SupabaseClient> {
  if (!sbPromise) {
    sbPromise = Promise.all([import("@supabase/supabase-js"), getConfig()]).then(([mod, cfg]) =>
      mod.createClient(cfg.supabase_url, cfg.supabase_publishable_key),
    );
  }
  return sbPromise;
}

export async function getAccessToken(): Promise<string | null> {
  const sb = await getSupabase();
  const { data } = await sb.auth.getSession();
  return data.session?.access_token ?? null;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

type Options = { method?: string; body?: unknown; signal?: AbortSignal };

// e.g. api<Me>("/api/me") or api("/api/ai/run", { method: "POST", body: {...} })
export async function api<T = unknown>(path: string, { method = "GET", body, signal }: Options = {}): Promise<T> {
  const token = await getAccessToken();
  const res = await fetch(path, {
    method,
    signal,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(getGlobalSelectedSchoolId()
        ? { "X-School-ID": getGlobalSelectedSchoolId()! }
        : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 401) {
    clearSessionCache();
    window.location.assign(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
    throw new ApiError("Please sign in again", 401);
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail ?? data?.message;
    const msg = Array.isArray(detail) ? detail.map((d: { msg: string }) => d.msg).join("; ") : detail;
    throw new ApiError(msg || `Request failed (${res.status})`, res.status, data?.code);
  }
  return data as T;
}

export async function fetchMe(): Promise<Me> {
  const me = await api<Me>("/api/me");
  saveMe(me);
  return me;
}
