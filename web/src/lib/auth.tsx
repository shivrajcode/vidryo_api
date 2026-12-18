import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { cachedMe, clearSessionCache, fetchMe, getSupabase } from "./api";
import type { Me } from "./types";

type Status = "loading" | "signed-in" | "signed-out";

interface AuthValue {
  status: Status;
  me: Me | null;
  signIn: (email: string, password: string) => Promise<Me>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

// Signed-in user for every app page. The user cached on the last visit is shown
// at once (so the sidebar is there on the first frame) and refreshed in the background.
export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(() => cachedMe());
  const [status, setStatus] = useState<Status>(() => (cachedMe() ? "signed-in" : "loading"));

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const sb = await getSupabase();
        const { data } = await sb.auth.getSession();
        if (!alive) return;
        if (!data.session) {
          clearSessionCache();
          setMe(null);
          setStatus("signed-out");
          return;
        }
        const fresh = await fetchMe();
        if (!alive) return;
        setMe(fresh);
        setStatus("signed-in");
      } catch {
        if (!alive) return;
        // Network trouble: keep a cached user if we have one, otherwise sign out.
        setStatus(cachedMe() ? "signed-in" : "signed-out");
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const sb = await getSupabase();
    const { error } = await sb.auth.signInWithPassword({ email, password });
    if (error) throw error;
    clearSessionCache();
    const fresh = await fetchMe();
    setMe(fresh);
    setStatus("signed-in");
    return fresh;
  }, []);

  const signOut = useCallback(async () => {
    clearSessionCache();
    setMe(null);
    setStatus("signed-out");
    const sb = await getSupabase();
    await sb.auth.signOut();
  }, []);

  const value = useMemo(() => ({ status, me, signIn, signOut }), [status, me, signIn, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

// The signed-in user inside app pages (RequireAuth guarantees it is set).
export function useMe(): Me {
  const { me } = useAuth();
  if (!me) throw new Error("useMe used outside a signed-in page");
  return me;
}
