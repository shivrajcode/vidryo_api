import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError, cachedMe, clearSessionCache, fetchMe, getSupabase } from "./api";
import { roleLabel } from "./format";
import type { Me, Role, SchoolChoice } from "./types";

// What the person chose on the sign-in form. school is null for the platform admin.
export interface SignInAs { role: Role; school: SchoolChoice | null }

type Status = "loading" | "signed-in" | "signed-out";

interface AuthValue {
  status: Status;
  me: Me | null;
  // Email of an account that signed in fine but has no school profile yet.
  noSchool: string;
  // Resolves to null when the account has no school profile yet (see noSchool).
  // Throws when the account is not the chosen role at the chosen school.
  signIn: (email: string, password: string, as: SignInAs) => Promise<Me | null>;
  signUp: (fullName: string, email: string, password: string) => Promise<void>;
  resendConfirmation: (email: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

// /api/me answers 403 when the login is real but no school has added it yet.
const hasNoProfile = (err: unknown) => err instanceof ApiError && err.status === 403;

// The confirmation email brings people back to the sign-in page.
const emailRedirectTo = () => `${window.location.origin}/login`;

// Signed-in user for every app page. The user cached on the last visit is shown
// at once (so the sidebar is there on the first frame) and refreshed in the background.
export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(() => cachedMe());
  const [status, setStatus] = useState<Status>(() => (cachedMe() ? "signed-in" : "loading"));
  const [noSchool, setNoSchool] = useState("");

  // End the login and explain why, so the person is not left half signed in.
  const leaveWithoutSchool = useCallback(async (email: string) => {
    clearSessionCache();
    const sb = await getSupabase();
    await sb.auth.signOut({ scope: "local" });
    setMe(null);
    setNoSchool(email);
    setStatus("signed-out");
  }, []);

  useEffect(() => {
    let alive = true;
    (async () => {
      let email = "";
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
        email = data.session.user.email ?? "this email";
        const fresh = await fetchMe();
        if (!alive) return;
        setMe(fresh);
        setStatus("signed-in");
      } catch (err) {
        if (!alive) return;
        if (hasNoProfile(err)) {
          await leaveWithoutSchool(email);
          return;
        }
        // Network trouble: keep a cached user if we have one, otherwise sign out.
        setStatus(cachedMe() ? "signed-in" : "signed-out");
      }
    })();
    return () => {
      alive = false;
    };
  }, [leaveWithoutSchool]);

  const signIn = useCallback(async (email: string, password: string, as: SignInAs) => {
    setNoSchool("");
    const sb = await getSupabase();
    const { error } = await sb.auth.signInWithPassword({ email, password });
    if (error) throw error;
    clearSessionCache();
    try {
      const fresh = await fetchMe();
      // Only a helpful check: what someone can open always comes from their profile on the server.
      if (fresh.role !== as.role || fresh.school_id !== (as.school?.id ?? null)) {
        clearSessionCache();
        await sb.auth.signOut({ scope: "local" });
        throw new Error(`This account is not registered as ${roleLabel(as.role)}${as.school ? ` at ${as.school.name}` : ""}. Check the role and school.`);
      }
      setMe(fresh);
      setStatus("signed-in");
      return fresh;
    } catch (err) {
      if (!hasNoProfile(err)) throw err;
      await leaveWithoutSchool(email);
      return null;
    }
  }, [leaveWithoutSchool]);

  const signUp = useCallback(async (fullName: string, email: string, password: string) => {
    const sb = await getSupabase();
    const { error } = await sb.auth.signUp({
      email,
      password,
      options: { data: { full_name: fullName }, emailRedirectTo: emailRedirectTo() },
    });
    if (error) throw error;
  }, []);

  const resendConfirmation = useCallback(async (email: string) => {
    const sb = await getSupabase();
    const { error } = await sb.auth.resend({ type: "signup", email, options: { emailRedirectTo: emailRedirectTo() } });
    if (error) throw error;
  }, []);

  const signOut = useCallback(async () => {
    clearSessionCache();
    setMe(null);
    setStatus("signed-out");
    const sb = await getSupabase();
    await sb.auth.signOut();
  }, []);

  const value = useMemo(
    () => ({ status, me, noSchool, signIn, signUp, resendConfirmation, signOut }),
    [status, me, noSchool, signIn, signUp, resendConfirmation, signOut],
  );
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
