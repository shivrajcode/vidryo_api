import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { preloadPage } from "./lazy";
import { Icon } from "../components/Icon";
import { cachedMe } from "../lib/api";
import { AUDIENCES, CONTACT_EMAIL, FAQS, FEATURES, PLANS, STEPS } from "./landing-content";
import "../styles/landing.css";

// Fades sections in as they scroll into view (once).
function useReveal() {
  useEffect(() => {
    const els = document.querySelectorAll<HTMLElement>(".reveal");
    if (!("IntersectionObserver" in window)) {
      els.forEach((el) => el.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => entries.forEach((e) => {
        if (e.isIntersecting) {
          e.target.classList.add("in");
          io.unobserve(e.target);
        }
      }),
      { threshold: 0.15, rootMargin: "0px 0px -40px 0px" },
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);
}

// Counts up to a number when it scrolls into view.
function CountUp({ to, suffix = "" }: { to: number; suffix?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      if (reduce) return setN(to);
      const start = performance.now();
      const tick = (t: number) => {
        const p = Math.min(1, (t - start) / 1200);
        setN(Math.round(to * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    io.observe(el);
    return () => io.disconnect();
  }, [to]);
  return <span ref={ref}>{n.toLocaleString()}{suffix}</span>;
}

// Hero preview: an AI draft types itself out, then waits for the teacher.
const DRAFT =
  "Aarav has shown excellent progress this term, improving from 64.6% to 76.4%. Social Studies and Nepali are real strengths, and his 100% attendance is commendable. Next term, focus on English and Science.";

function HeroPreview() {
  const [chars, setChars] = useState(0);
  const [approved, setApproved] = useState(false);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setChars(DRAFT.length);
      return;
    }
    let i = 0;
    let timer: number;
    const step = () => {
      i += 2;
      setChars(i);
      if (i < DRAFT.length) timer = window.setTimeout(step, 28);
      else timer = window.setTimeout(() => setApproved(true), 1400);
    };
    timer = window.setTimeout(step, 700);
    return () => window.clearTimeout(timer);
  }, []);
  const done = chars >= DRAFT.length;

  return (
    <div className="preview" aria-hidden="true">
      <div className="preview-window">
        <div className="preview-bar"><i /><i /><i /><span>Report-card comments · Grade 8 A</span></div>
        <div className="preview-body">
          <div className="preview-row">
            <div>
              <strong>1. Aarav Shrestha</strong>
              <span className="muted small"> VDA-8-001</span>
            </div>
            <span className={`pill ${approved ? "pill-ok" : "pill-draft"}`}>{approved ? "approved" : "draft"}</span>
          </div>
          <p className="preview-facts">
            Average <b>76.4%</b> · improved +11.8 pts · attendance 100% · strong: Social Studies, Nepali
          </p>
          <div className="preview-text">
            {DRAFT.slice(0, chars)}
            {!done && <span className="caret" />}
          </div>
          <div className="preview-actions">
            <span className={`fake-btn ${done && !approved ? "pulse" : ""} ${approved ? "is-done" : ""}`}>
              {approved ? <><Icon name="check" size={14} /> Approved by teacher</> : "Approve"}
            </span>
            <span className="fake-btn ghost">Edit</span>
          </div>
        </div>
      </div>
      <div className="float-card fc-1">
        <Icon name="mask" size={16} />
        <div><b>Name masked</b><span>Aarav Shrestha → [STUDENT_1]</span></div>
      </div>
      <div className="float-card fc-2">
        <Icon name="calc" size={16} />
        <div><b>Computed by code</b><span>76.4% average · 11.8 pt rise</span></div>
      </div>
      <div className="float-card fc-3">
        <Icon name="gauge" size={16} />
        <div><b>$0.0003</b><span>this comment · 4% of limit</span></div>
      </div>
    </div>
  );
}

// Transport: a school shuttle drives past the stops while a parent gets the alert.
function Shuttle() {
  return (
    <div className="shuttle-scene" aria-hidden="true">
      <div className="sky">
        <span className="cloud c1" /><span className="cloud c2" /><span className="cloud c3" />
        <svg className="hills" viewBox="0 0 1200 160" preserveAspectRatio="none">
          <path d="M0 120 C150 40 300 40 420 100 S700 20 860 90 S1100 60 1200 100 V160 H0z" />
        </svg>
      </div>
      <div className="stops">
        {["School", "Baneshwor", "Koteshwor", "Thimi"].map((s, i) => (
          <div key={s} className={`stop s${i}`}><span className="stop-pin" /><span className="stop-name">{s}</span></div>
        ))}
      </div>
      <div className="road"><span className="lane" /></div>
      <div className="bus">
        <svg viewBox="0 0 200 90" width="160" height="72">
          <rect x="6" y="10" width="178" height="58" rx="12" fill="#f5b301" />
          <rect x="6" y="48" width="178" height="8" fill="#e09a00" />
          <rect x="18" y="20" width="26" height="20" rx="3" fill="#cfe6ff" />
          <rect x="50" y="20" width="26" height="20" rx="3" fill="#cfe6ff" />
          <rect x="82" y="20" width="26" height="20" rx="3" fill="#cfe6ff" />
          <rect x="114" y="20" width="26" height="20" rx="3" fill="#cfe6ff" />
          <path d="M150 20h18a10 10 0 0 1 10 10v12h-28z" fill="#cfe6ff" />
          <rect x="180" y="52" width="8" height="8" rx="2" fill="#fff3c4" />
          <text x="64" y="64" fontSize="9" fontWeight="700" fill="#5b3b00" fontFamily="system-ui">SCHOOL BUS</text>
          <g className="wheel" style={{ transformOrigin: "48px 72px" }}>
            <circle cx="48" cy="72" r="12" fill="#1d2330" /><circle cx="48" cy="72" r="4" fill="#9aa3b5" />
            <path d="M48 62v20M38 72h20" stroke="#9aa3b5" strokeWidth="2" />
          </g>
          <g className="wheel" style={{ transformOrigin: "150px 72px" }}>
            <circle cx="150" cy="72" r="12" fill="#1d2330" /><circle cx="150" cy="72" r="4" fill="#9aa3b5" />
            <path d="M150 62v20M140 72h20" stroke="#9aa3b5" strokeWidth="2" />
          </g>
        </svg>
      </div>
      <div className="phone-toast">
        <span className="toast-icon"><Icon name="bus" size={16} /></span>
        <div><b>Bus reached Baneshwor</b><span>Aarav boarded at 7:42 AM</span></div>
      </div>
    </div>
  );
}

function Section({ id, eyebrow, title, intro, children, className = "" }: {
  id?: string; eyebrow: string; title: ReactNode; intro?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section id={id} className={`l-section ${className}`}>
      <div className="l-container">
        <div className="l-head reveal">
          <span className="eyebrow">{eyebrow}</span>
          <h2>{title}</h2>
          {intro && <p className="l-intro">{intro}</p>}
        </div>
        {children}
      </div>
    </section>
  );
}

const npr = (n: number) => "Rs " + n.toLocaleString("en-IN");

export default function Landing() {
  useReveal();
  const signedIn = Boolean(cachedMe());
  const [audience, setAudience] = useState(AUDIENCES[0].id);
  const [yearly, setYearly] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [menu, setMenu] = useState(false);
  const active = AUDIENCES.find((a) => a.id === audience)!;

  useEffect(() => {
    document.title = "Vidyro — AI for schools, with teachers in control";
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const appCta = signedIn ? { to: "/app", label: "Open dashboard" } : { to: "/login", label: "Try the live demo" };

  return (
    <div className="landing">
      <header className={`l-nav ${scrolled ? "scrolled" : ""} ${menu ? "open" : ""}`}>
        <div className="l-container l-nav-inner">
          <Link to="/" className="brand">
            <span className="brand-mark">V</span>
            <span className="brand-text"><span>Vidyro</span><small>School AI</small></span>
          </Link>
          <nav className="l-links" onClick={() => setMenu(false)}>
            <a href="#features">Features</a>
            <a href="#how">How it works</a>
            <a href="#who">Who it's for</a>
            <a href="#pricing">Pricing</a>
            <a href="#faq">FAQ</a>
          </nav>
          <div className="l-actions">
            {!signedIn && <Link to="/login" className="l-signin" onMouseEnter={() => preloadPage("login")} onFocus={() => preloadPage("login")}>Sign in</Link>}
            <Link to={appCta.to} className="btn">{appCta.label}</Link>
            <button className="icon-btn l-menu" onClick={() => setMenu((m) => !m)} aria-label="Menu" aria-expanded={menu}>
              <Icon name={menu ? "close" : "menu"} />
            </button>
          </div>
        </div>
      </header>

      <main>
        {/* ------------------------------------------------------------ hero */}
        <section className="hero-l">
          <div className="blob b1" /><div className="blob b2" /><div className="blob b3" />
          <div className="l-container hero-grid">
            <div className="hero-copy">
              <span className="eyebrow chip-eyebrow"><Icon name="spark" size={14} /> Built for Nepali schools · English & नेपाली</span>
              <h1>
                AI that saves your teachers hours, <span className="grad">and never makes the decision for them.</span>
              </h1>
              <p className="hero-sub">
                Vidyro writes report-card comments, answers parents and drafts admin work. Numbers come from your
                records, student names stay private, and nothing is printed or sent until a person approves it.
              </p>
              <div className="hero-ctas">
                <Link to={appCta.to} className="btn btn-lg">{appCta.label} <Icon name="arrow" /></Link>
                <a href="#pricing" className="btn btn-lg btn-secondary">See pricing</a>
              </div>
              <ul className="trust">
                <li><Icon name="calc" size={16} /> Numbers by code</li>
                <li><Icon name="mask" size={16} /> Names masked</li>
                <li><Icon name="shield" size={16} /> Human approval</li>
              </ul>
            </div>
            <HeroPreview />
          </div>
        </section>

        {/* ------------------------------------------------------------ numbers */}
        <section className="numbers">
          <div className="l-container numbers-grid reveal">
            <div><strong><CountUp to={100} suffix="%" /></strong><span>of comments and messages approved by a person before they go out</span></div>
            <div><strong><CountUp to={0} /></strong><span>student names, IDs or phone numbers sent to the AI provider</span></div>
            <div><strong><CountUp to={3} /></strong><span>checks before every AI call: role, school limits and privacy masking</span></div>
            <div><strong><CountUp to={2} /></strong><span>languages for every draft: English and नेपाली</span></div>
          </div>
        </section>

        {/* ------------------------------------------------------------ audiences */}
        <Section id="who" eyebrow="Who it's for" title="One platform, a clear win for everyone in the school"
          intro="Pick your role to see what changes for you.">
          <div className="aud reveal">
            <div className="aud-tabs" role="tablist">
              {AUDIENCES.map((a) => (
                <button key={a.id} role="tab" aria-selected={a.id === audience}
                  className={`aud-tab ${a.id === audience ? "active" : ""}`} onClick={() => setAudience(a.id)}>
                  <Icon name={a.icon} /> {a.label}
                </button>
              ))}
            </div>
            <div className="aud-panel" key={active.id} role="tabpanel">
              <h3>{active.headline}</h3>
              <ul>
                {active.points.map((p) => <li key={p}><span className="tick"><Icon name="check" size={14} /></span>{p}</li>)}
              </ul>
              <Link to={appCta.to} className="text-link">See it in the demo <Icon name="arrow" size={14} /></Link>
            </div>
          </div>
        </Section>

        {/* ------------------------------------------------------------ features */}
        <Section id="features" eyebrow="Features" className="alt"
          title="Everything your school needs from AI, nothing it shouldn't do"
          intro="Live today, with more modules arriving every few weeks.">
          <div className="feature-grid">
            {FEATURES.map((f, i) => (
              <article key={f.title} className="feature reveal" style={{ transitionDelay: `${(i % 3) * 80}ms` }}>
                <div className="feature-top">
                  <span className="feature-icon"><Icon name={f.icon} size={20} /></span>
                  <span className={`status ${f.status}`}>{f.status === "live" ? "Live" : "Coming soon"}</span>
                </div>
                <h3>{f.title}</h3>
                <p>{f.text}</p>
              </article>
            ))}
          </div>
        </Section>

        {/* ------------------------------------------------------------ how */}
        <Section id="how" eyebrow="How it works" title="Facts first. Words second. People decide."
          intro="The same three steps for every report card, reminder and reply.">
          <ol className="steps">
            {STEPS.map((s, i) => (
              <li key={s.title} className="step reveal" style={{ transitionDelay: `${i * 120}ms` }}>
                <span className="step-num">{i + 1}</span>
                <span className="step-icon"><Icon name={s.icon} size={22} /></span>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </li>
            ))}
          </ol>
        </Section>

        {/* ------------------------------------------------------------ shuttle */}
        <Section eyebrow="Transport · coming soon" className="alt shuttle-section"
          title="Parents know the moment the school bus arrives"
          intro="Live bus stops, boarding checks and pickup alerts, so the office phone stops ringing at 7:45 every morning.">
          <div className="reveal"><Shuttle /></div>
        </Section>

        {/* ------------------------------------------------------------ safety */}
        <section className="safety">
          <div className="l-container safety-grid reveal">
            <div>
              <span className="eyebrow light">Safety by design</span>
              <h2>Your students' data stays your school's data.</h2>
              <p>Every request goes through one gateway that checks permissions, applies your limits, masks personal details and records an audit log.</p>
            </div>
            <ul className="safety-list">
              <li><Icon name="shield" /><div><b>Role and school checks</b><span>Every query is limited to the user's own school and role.</span></div></li>
              <li><Icon name="mask" /><div><b>Masking before AI</b><span>Names, IDs and phone numbers never reach the AI provider.</span></div></li>
              <li><Icon name="pulse" /><div><b>Full audit log</b><span>Who asked, which tool, tokens, cost and result: all recorded.</span></div></li>
              <li><Icon name="check" /><div><b>Human approval</b><span>Drafts stay drafts until a person approves them.</span></div></li>
            </ul>
          </div>
        </section>

        {/* ------------------------------------------------------------ pricing */}
        <Section id="pricing" eyebrow="Pricing" title="Simple pricing per school"
          intro="AI usage is included up to your plan's limit, and you can always see what you've used.">
          <div className="billing reveal">
            <span className={!yearly ? "on" : ""}>Monthly</span>
            <button className={`switch ${yearly ? "on" : ""}`} role="switch" aria-checked={yearly}
              aria-label="Bill yearly" onClick={() => setYearly((y) => !y)}><span /></button>
            <span className={yearly ? "on" : ""}>Yearly <em>2 months free</em></span>
          </div>
          <div className="plans">
            {PLANS.map((p, i) => (
              <article key={p.name} className={`plan reveal ${p.featured ? "featured" : ""}`} style={{ transitionDelay: `${i * 100}ms` }}>
                {p.featured && <span className="plan-badge">Most popular</span>}
                <h3>{p.name}</h3>
                <p className="plan-tag">{p.tagline}</p>
                <div className="price">
                  {p.monthly === null ? (
                    <strong>Custom</strong>
                  ) : (
                    <>
                      <strong>{npr(yearly ? p.monthly * 10 : p.monthly)}</strong>
                      <span>/ {yearly ? "year" : "month"}</span>
                    </>
                  )}
                </div>
                <p className="plan-students">{p.students}</p>
                <ul>
                  {p.features.map((f) => <li key={f}><Icon name="check" size={16} />{f}</li>)}
                </ul>
                <Link to="/login" className={`btn ${p.featured ? "" : "btn-secondary"} btn-block`}>{p.cta}</Link>
              </article>
            ))}
          </div>
          <p className="plans-note reveal">Prices in Nepali rupees, excluding VAT. Every plan starts with a free 30-day pilot.</p>
        </Section>

        {/* ------------------------------------------------------------ faq */}
        <Section id="faq" eyebrow="FAQ" className="alt" title="Questions schools ask us">
          <div className="faq reveal">
            {FAQS.map((f) => (
              <details key={f.q}>
                <summary>{f.q}<span className="faq-plus"><Icon name="plus" size={16} /></span></summary>
                <p>{f.a}</p>
              </details>
            ))}
          </div>
        </Section>

        {/* ------------------------------------------------------------ cta */}
        <section className="cta">
          <div className="l-container cta-inner reveal">
            <h2>See Vidyro with your own eyes in two minutes.</h2>
            <p>Sign in with a demo account as a teacher, admin or parent. No setup, no card.</p>
            <div className="hero-ctas centered">
              <Link to={appCta.to} className="btn btn-lg btn-light">{appCta.label} <Icon name="arrow" /></Link>
              {CONTACT_EMAIL && (
                <a href={`mailto:${CONTACT_EMAIL}`} className="btn btn-lg btn-outline-light">Book a school demo</a>
              )}
            </div>
          </div>
        </section>
      </main>

      <footer className="l-footer">
        <div className="l-container footer-inner">
          <div className="brand">
            <span className="brand-mark">V</span>
            <span className="brand-text"><span>Vidyro</span><small>School AI</small></span>
          </div>
          <nav>
            <a href="#features">Features</a>
            <a href="#pricing">Pricing</a>
            <a href="#faq">FAQ</a>
            <Link to="/login">Sign in</Link>
            <Link to="/signup">Create account</Link>
          </nav>
          <span className="muted small">© {new Date().getFullYear()} Vidyro. Made in Nepal.</span>
        </div>
      </footer>
    </div>
  );
}
