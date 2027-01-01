import { useState, type InputHTMLAttributes, type ReactNode } from "react";
import { Link } from "react-router";
import { Icon } from "./Icon";
import "../styles/auth.css";

// Example report card: shows what Vidyro does, line by line. Not real data.
const MARKS = [
  ["Mathematics", 78],
  ["Science", 86],
  ["Nepali", 71],
  ["English", 81],
] as const;
const TOTAL = MARKS.reduce((sum, [, mark]) => sum + mark, 0);

function Brand() {
  return (
    <Link to="/" className="brand">
      <span className="brand-mark">V</span>
      <span className="brand-text"><span>Vidyro</span><small>School AI</small></span>
    </Link>
  );
}

// Shared frame for the sign-in and sign-up pages.
export function AuthLayout({ title, intro, children }: { title: string; intro: ReactNode; children: ReactNode }) {
  return (
    <div className="auth">
      <aside className="auth-side">
        <Brand />
        <div className="auth-pitch">
          <h2>Numbers by code.<br />Words by AI.<br />Decisions by people.</h2>
          <figure className="sheet" aria-label="Example report card">
            <figcaption><strong>First terminal report</strong><span>Example · Class 8</span></figcaption>
            <dl>
              {MARKS.map(([subject, mark]) => (
                <div key={subject}><dt>{subject}</dt><dd>{mark}</dd></div>
              ))}
              <div className="sheet-total"><dt>Total</dt><dd>{TOTAL} / {MARKS.length * 100}</dd></div>
            </dl>
            <p className="sheet-comment">Strong work in Science. A little daily reading will lift the Nepali marks next term.</p>
            <p className="sheet-approved"><Icon name="check" size={16} /> Approved by class teacher</p>
          </figure>
        </div>
        <p className="auth-foot">Student names are masked before any AI call.</p>
      </aside>

      <main className="auth-main">
        <div className="auth-card">
          <Link to="/" className="back-link"><Icon name="chevron" size={14} className="flip" /> Back to home</Link>
          <header>
            <h1>{title}</h1>
            <p className="muted">{intro}</p>
          </header>
          {children}
        </div>
      </main>
    </div>
  );
}

type FieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "id"> & {
  id: string;
  label: string;
  hint?: ReactNode;
  onValue: (value: string) => void;
};

export function Field({ id, label, hint, type, onValue, ...input }: FieldProps) {
  const [shown, setShown] = useState(false);
  const isPassword = type === "password";
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="field-box">
        <input id={id} type={isPassword && shown ? "text" : type} aria-describedby={hint ? `${id}-hint` : undefined}
          onChange={(e) => onValue(e.target.value)} {...input} />
        {isPassword && (
          <button type="button" className="icon-btn" onClick={() => setShown((s) => !s)}
            aria-label={shown ? "Hide password" : "Show password"} title={shown ? "Hide password" : "Show password"}>
            <Icon name={shown ? "eyeOff" : "eye"} />
          </button>
        )}
      </div>
      {hint && <div id={`${id}-hint`} className="field-hint">{hint}</div>}
    </div>
  );
}
