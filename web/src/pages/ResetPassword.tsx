import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { AuthLayout, Field } from "../components/AuthLayout";
import { Icon } from "../components/Icon";
import { PageLoader } from "../components/ui";
import { clearSessionCache, getSupabase } from "../lib/api";
import { authErrorMessage } from "../lib/auth-errors";
import { MIN_PASSWORD } from "../lib/auth-rules";

// Opened from the reset email. Being signed in is not enough to get the form: only
// Supabase's PASSWORD_RECOVERY event counts. Otherwise anyone using a shared demo
// login could change its password here and lock the whole team out.
export default function ResetPassword() {
  const navigate = useNavigate();
  const [state, setState] = useState<"checking" | "ready" | "expired">("checking");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    document.title = "Choose a new password · Vidyro";
    let alive = true;
    let timer = 0;
    let stop = () => {};
    (async () => {
      try {
        const sb = await getSupabase();
        if (!alive) return;
        const { data } = sb.auth.onAuthStateChange((event) => {
          if (event === "PASSWORD_RECOVERY" && alive) setState("ready");
        });
        stop = () => data.subscription.unsubscribe();
        await sb.auth.getSession(); // waits until the link has been read
        // The event follows right after; without it the link was old, used or missing.
        if (alive) timer = window.setTimeout(() => setState((s) => (s === "checking" ? "expired" : s)), 1000);
      } catch {
        if (alive) setState("expired");
      }
    })();
    return () => {
      alive = false;
      window.clearTimeout(timer);
      stop();
    };
  }, []);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const sb = await getSupabase();
      const { error: failed } = await sb.auth.updateUser({ password });
      if (failed) throw failed;
      clearSessionCache();
      await sb.auth.signOut({ scope: "local" });
      navigate("/login", { replace: true, state: { passwordChanged: true } });
    } catch (err) {
      setError(authErrorMessage(err));
      setBusy(false);
    }
  };

  if (state === "checking") return <PageLoader />;
  if (state === "expired") {
    return (
      <AuthLayout title="This link does not work" intro="It may be old or already used.">
        <Link to="/forgot-password" className="btn btn-lg btn-block">Get a new link</Link>
      </AuthLayout>
    );
  }
  const longEnough = password.length >= MIN_PASSWORD;
  return (
    <AuthLayout title="Choose a new password" intro="You will sign in with it next.">
      <form className="auth-form" onSubmit={onSubmit}>
        <Field id="reset-password" label="New password" type="password" value={password} onValue={setPassword}
          required minLength={MIN_PASSWORD} autoComplete="new-password"
          hint={<span className={longEnough ? "rule ok" : "rule"}>{longEnough && <Icon name="check" size={14} />}At least {MIN_PASSWORD} characters</span>} />
        {error && <p className="banner banner-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn-lg btn-block" disabled={busy}>{busy ? "Saving…" : "Save new password"}</button>
      </form>
    </AuthLayout>
  );
}
