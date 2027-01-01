import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { AuthLayout, Field } from "../components/AuthLayout";
import { getSupabase } from "../lib/api";
import { authErrorMessage } from "../lib/auth-errors";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sentTo, setSentTo] = useState("");

  useEffect(() => {
    document.title = "Reset password · Vidyro";
  }, []);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const address = email.trim();
      const sb = await getSupabase();
      const { error: failed } = await sb.auth.resetPasswordForEmail(address, {
        redirectTo: `${window.location.origin}/reset-password`,
      });
      if (failed) throw failed;
      setSentTo(address);
    } catch (err) {
      setError(authErrorMessage(err));
    }
    setBusy(false);
  };

  if (sentTo) {
    return (
      <AuthLayout title="Check your email"
        intro={<>If <strong className="auth-email">{sentTo}</strong> has an account, a reset link is on its way.</>}>
        <p>Open the link to choose a new password. Look in spam if it is not there in a few minutes.</p>
        <div className="auth-actions">
          <Link to="/login" className="btn btn-lg btn-block">Back to sign in</Link>
          <button type="button" className="link" onClick={() => setSentTo("")}>Try another email</button>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Forgot your password?" intro={<>Remembered it? <Link to="/login">Sign in</Link></>}>
      <form className="auth-form" onSubmit={onSubmit}>
        <Field id="forgot-email" label="Email" type="email" value={email} onValue={setEmail}
          required autoComplete="username" placeholder="you@school.edu.np" hint="We will email you a link to choose a new one." />
        {error && <p className="banner banner-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn-lg btn-block" disabled={busy}>{busy ? "Sending…" : "Send reset link"}</button>
      </form>
    </AuthLayout>
  );
}
