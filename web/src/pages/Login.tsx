import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { Icon } from "../components/Icon";
import { getConfig } from "../lib/api";
import { useAuth } from "../lib/auth";
import { errorMessage } from "../lib/format";
import type { PublicConfig } from "../lib/types";
import "../styles/login.css";

// Only allow returning to pages inside the app (no open redirects).
function safeNext(next: string | null) {
  return next && next.startsWith("/app") ? next : "/app";
}

export default function Login() {
  const { status, signIn } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [demo, setDemo] = useState<PublicConfig["demo"]>();

  useEffect(() => {
    document.title = "Sign in · Vidyro";
    getConfig().then((c) => setDemo(c.demo)).catch(() => {});
  }, []);

  if (status === "signed-in") return <Navigate to={next} replace />;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await signIn(email.trim(), password);
      navigate(next, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-art" aria-hidden="true">
        <div className="login-art-inner">
          <Link to="/" className="brand light">
            <span className="brand-mark">V</span>
            <span className="brand-text"><span>Vidyro</span><small>School AI</small></span>
          </Link>
          <h2>Numbers by code.<br />Words by AI.<br />Decisions by people.</h2>
          <ul>
            <li><Icon name="calc" /> Marks, totals and fees are calculated, never guessed</li>
            <li><Icon name="mask" /> Student names are masked before any AI call</li>
            <li><Icon name="shield" /> Nothing is sent or printed without approval</li>
          </ul>
        </div>
        <div className="login-orb one" />
        <div className="login-orb two" />
      </div>

      <main className="login-main">
        <form className="login-card" onSubmit={onSubmit}>
          <Link to="/" className="back-link"><Icon name="chevron" size={14} className="flip" /> Back to home</Link>
          <h1>Welcome back</h1>
          <p className="muted">Sign in with your school account.</p>
          <label>
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
              required autoComplete="username" placeholder="you@school.edu.np" />
          </label>
          <label>
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
              required autoComplete="current-password" />
          </label>
          {error && <p className="banner banner-error" role="alert">{error}</p>}
          <button type="submit" className="btn btn-lg" disabled={busy || status === "loading"}>
            {busy ? "Signing in…" : "Sign in"}
          </button>

          {demo && (
            <section className="demo">
              <div className="demo-head">
                <strong>Try a demo account</strong>
                <span className="muted small">Choose a role, then enter its password</span>
              </div>
              <div className="chips">
                {demo.accounts.map((a) => (
                  <button key={a.email} type="button" className="chip" title={a.email}
                    onClick={() => { setEmail(a.email); setPassword(""); setError(""); }}>
                    {a.label}
                  </button>
                ))}
              </div>
            </section>
          )}
        </form>
      </main>
    </div>
  );
}
