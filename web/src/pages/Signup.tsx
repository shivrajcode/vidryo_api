import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router";
import { AuthLayout, Field } from "../components/AuthLayout";
import { Icon } from "../components/Icon";
import { useAuth } from "../lib/auth";
import { authErrorMessage } from "../lib/auth-errors";
import { MIN_PASSWORD } from "../lib/auth-rules";

// Creates a login only. School and role are never asked for here: they come from
// the profile row that a school admin adds (see app/core/auth.py).
export default function Signup() {
  const { status, signUp, resendConfirmation } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sentTo, setSentTo] = useState("");
  const [resent, setResent] = useState(false);

  useEffect(() => {
    document.title = "Create account · Vidyro";
  }, []);

  if (status === "signed-in") return <Navigate to="/app" replace />;

  const run = async (action: () => Promise<void>) => {
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (err) {
      setError(authErrorMessage(err));
    }
    setBusy(false);
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const fullName = name.trim();
    if (!fullName) {
      setError("Enter your full name.");
      return;
    }
    void run(async () => {
      const address = email.trim();
      await signUp(fullName, address, password);
      setPassword("");
      setSentTo(address);
    });
  };

  if (sentTo) {
    return (
      <AuthLayout title="Check your email" intro={<>We sent a confirmation link to <strong className="auth-email">{sentTo}</strong></>}>
        <ol className="auth-steps">
          <li><strong>Open the link in the email</strong><span>Look in spam if it is not there in a few minutes.</span></li>
          <li><strong>Ask your school admin to add you</strong><span>They link your account to your school and set your role.</span></li>
          <li><strong>Sign in</strong><span>Use the email and password you just chose.</span></li>
        </ol>
        {error && <p className="banner banner-error" role="alert">{error}</p>}
        {resent && !error && <p className="banner banner-info" role="status">If the address still needs confirming, a new link is on its way.</p>}
        <div className="auth-actions">
          <Link to="/login" className="btn btn-lg btn-block">Go to sign in</Link>
          <button type="button" className="link" disabled={busy}
            onClick={() => void run(async () => { await resendConfirmation(sentTo); setResent(true); })}>
            {busy ? "Sending…" : "Send the link again"}
          </button>
          <button type="button" className="link" onClick={() => { setSentTo(""); setResent(false); setError(""); }}>
            Use a different email
          </button>
        </div>
        <p className="muted small">Already had an account with this email? No new link is sent. Just sign in.</p>
      </AuthLayout>
    );
  }

  const longEnough = password.length >= MIN_PASSWORD;
  return (
    <AuthLayout title="Create your account" intro={<>Already have one? <Link to="/login">Sign in</Link></>}>
      <form className="auth-form" onSubmit={onSubmit}>
        <Field id="signup-name" label="Full name" type="text" value={name} onValue={setName}
          required maxLength={120} autoComplete="name" />
        <Field id="signup-email" label="Email" type="email" value={email} onValue={setEmail}
          required autoComplete="username" placeholder="you@school.edu.np" hint="Use the email your school knows you by." />
        <Field id="signup-password" label="Password" type="password" value={password} onValue={setPassword}
          required minLength={MIN_PASSWORD} autoComplete="new-password"
          hint={<span className={longEnough ? "rule ok" : "rule"}>{longEnough && <Icon name="check" size={14} />}At least {MIN_PASSWORD} characters</span>} />
        {error && <p className="banner banner-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn-lg btn-block" disabled={busy || status === "loading"}>
          {busy ? "Creating account…" : "Create account"}
        </button>
        <p className="muted small auth-fine">Your school admin links you to your school and sets what you can open.</p>
      </form>
    </AuthLayout>
  );
}
