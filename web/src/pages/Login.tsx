import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router";
import { AuthLayout, Field } from "../components/AuthLayout";
import { SchoolPicker } from "../components/SchoolPicker";
import { findSchools, getConfig } from "../lib/api";
import { useAuth } from "../lib/auth";
import { authErrorMessage } from "../lib/auth-errors";
import { ROLE_LABELS } from "../lib/format";
import type { PublicConfig, Role, SchoolChoice } from "../lib/types";

// Only allow returning to pages inside the app (no open redirects).
function safeNext(next: string | null) {
  return next && next.startsWith("/app") ? next : "/app";
}

const ROLES: Role[] = ["teacher", "parent", "student", "school_admin", "accountant", "staff", "super_admin"];

// Role and school are remembered on this device, so next time only the password is needed.
const LAST_KEY = "vidyro.login";
function lastChoice(): { role: Role | ""; school: SchoolChoice | null } {
  try {
    const last = JSON.parse(localStorage.getItem(LAST_KEY) ?? "null");
    if (ROLES.includes(last?.role)) return { role: last.role, school: last.school?.id && last.school.name ? last.school : null };
  } catch { /* storage blocked or old data */ }
  return { role: "", school: null };
}

// Supabase sends people back here with error_code=... (in the query or the hash) when an email link is old or already used.
const linkFailed = () =>
  [window.location.hash, window.location.search].some((part) => new URLSearchParams(part.slice(1)).has("error_code"));

export default function Login() {
  const { status, noSchool, signIn } = useAuth();
  const navigate = useNavigate();
  const passwordChanged = Boolean((useLocation().state as { passwordChanged?: boolean } | null)?.passwordChanged);
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const [last] = useState(lastChoice);
  const [role, setRole] = useState<Role | "">(last.role);
  const [school, setSchool] = useState<SchoolChoice | null>(last.school);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(() =>
    linkFailed() ? "That email link has expired or was already used. Try signing in, or sign up again for a new link." : "");
  const [demo, setDemo] = useState<PublicConfig["demo"]>();

  useEffect(() => {
    document.title = "Sign in · Vidyro";
    getConfig().then((c) => setDemo(c.demo)).catch(() => {});
  }, []);

  if (status === "signed-in") return <Navigate to={next} replace />;

  const needsSchool = role !== "super_admin";

  const fillDemo = async (account: NonNullable<PublicConfig["demo"]>["accounts"][number]) => {
    setRole(account.role);
    setEmail(account.email);
    setPassword(demo!.password);
    setError("");
    if (!account.school_code) return setSchool(null);
    if (school?.code === account.school_code) return;
    setSchool(null);
    try {
      const match = (await findSchools(account.school_code)).find((s) => s.code === account.school_code);
      if (match) setSchool(match);
      else setError("The demo school is not in this database.");
    } catch {
      setError("Could not load the demo school. Is the backend running?");
    }
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    if (!role) return;
    if (needsSchool && !school) {
      setError("Choose your school from the list.");
      return;
    }
    setBusy(true);
    const as = { role, school: needsSchool ? school : null };
    try {
      const me = await signIn(email.trim(), password, as);
      if (me) {
        try { localStorage.setItem(LAST_KEY, JSON.stringify(as)); } catch { /* storage blocked */ }
        navigate(next, { replace: true });
      }
    } catch (err) {
      setError(authErrorMessage(err));
    }
    setBusy(false);
  };

  return (
    <AuthLayout title="Welcome back" intro={<>New to Vidyro? <Link to="/signup">Create an account</Link></>}>
      <form className="auth-form" onSubmit={onSubmit}>
        {passwordChanged && !noSchool && <p className="banner banner-info" role="status">Password changed. Sign in with the new one.</p>}
        {noSchool && (
          <div className="banner banner-info auth-note" role="status">
            <strong>Your account is not linked to a school yet</strong>
            <span>Ask your school admin to add {noSchool}. You can sign in as soon as they do.</span>
          </div>
        )}
        <div className="field">
          <label htmlFor="login-role">I am a</label>
          <div className="field-box">
            <select id="login-role" required value={role} onChange={(e) => { setRole(e.target.value as Role); setError(""); }}>
              <option value="" disabled>Choose your role</option>
              {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}{r === "super_admin" ? " (Vidyro team)" : ""}</option>)}
            </select>
          </div>
        </div>
        {needsSchool && <SchoolPicker id="login-school" value={school} onChange={(s) => { setSchool(s); setError(""); }} />}
        <Field id="login-email" label="Email" type="email" value={email} onValue={setEmail}
          required autoComplete="username" placeholder="you@school.edu.np" />
        <Field id="login-password" label="Password" type="password" value={password} onValue={setPassword}
          required autoComplete="current-password" />
        <Link to="/forgot-password" className="auth-forgot">Forgot password?</Link>
        {error && <p className="banner banner-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn-lg btn-block" disabled={busy || status === "loading"}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>

      {demo && (
        <section className="auth-demo" aria-labelledby="demo-title">
          <h2 id="demo-title">Or try a demo account</h2>
          <p className="muted small">Pick one to fill in the whole form.</p>
          <div className="chips">
            {demo.accounts.map((a) => (
              <button key={a.email} type="button" className="chip" title={a.email} aria-pressed={email === a.email}
                onClick={() => void fillDemo(a)}>
                {a.label}
              </button>
            ))}
          </div>
        </section>
      )}
    </AuthLayout>
  );
}
