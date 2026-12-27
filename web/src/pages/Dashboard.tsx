import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { usePageTitle } from "../components/AppShell";
import { Icon, type IconName } from "../components/Icon";
import { ErrorBanner, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { fmtInt, fmtUsd, humanize, roleLabel, timeAgo } from "../lib/format";
import { preloadPage } from "./lazy";
import type { AiRequestRow, AiTool, ClassRow, CommentRow, ExamRow, Me, Role, SchoolUsage } from "../lib/types";

const ADMIN: Role[] = ["super_admin", "school_admin"];

const MODULES: { title: string; desc: string; to?: string; page?: string; icon: IconName; owner?: string; roles: Role[] }[] = [
  { title: "Report-card comments", desc: "Facts by code, wording by AI, teacher approval before printing.",
    to: "/app/report-cards", page: "report-cards", icon: "doc", roles: ["super_admin", "school_admin", "teacher"] },
  { title: "AI playground", desc: "Try the AI gateway: routing, name masking, tokens and cost.",
    to: "/app/playground", page: "playground", icon: "spark", roles: ["super_admin"] },
  { title: "AI cost meter", desc: "Usage and limits per school; block AI when a limit is reached.",
    to: "/app/cost-meter", page: "cost-meter", icon: "gauge", roles: ADMIN },
  { title: "Parent & student assistant", desc: "Attendance, fees, homework and notices in EN / NE.",
    to: "/app/assistant", page: "assistant", icon: "chat", owner: "Samir", roles: ["parent", "student"] },
  { title: "Notifications", desc: "View your school notifications.",
    to: "/app/notifications", page: "notifications", icon: "bell", owner: "Samir", roles: ["school_admin", "teacher", "parent", "student"] },
  { title: "Transport, reception, library, canteen", desc: "Bus alerts, pickups, book search, allergens.",
    icon: "bus", owner: "Anuj", roles: ["parent", "student", "staff", "school_admin", "teacher"] },
  { title: "Finance & HR drafts", desc: "Fee reminders, vouchers, payroll checks, leave cover.",
    to: "/app/finance-hr", page: "finance-hr", icon: "wallet", roles: ["accountant", "school_admin"] },
  { title: "Monitoring & test runner", desc: "AI response times and shared test results.",
    icon: "pulse", owner: "Raj Krishna", roles: ["super_admin"] },
];

interface Stat { label: string; value: string; hint?: string; tone?: "ok" | "warn" }

function StatCard({ label, value, hint, tone }: Stat) {
  return (
    <div className={`stat ${tone ? `tone-${tone}` : ""}`}>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      <span className="stat-hint">{hint}</span>
    </div>
  );
}

interface PanelData { title: string; body: ReactNode; link?: { to: string; label: string } }

function greeting(name: string) {
  const h = new Date().getHours();
  const part = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  return `${part}, ${name.split(" ")[0]}`;
}

// ------------------------------------------------------------------ role views

async function loadAdmin(me: Me): Promise<{ stats: Stat[]; panel: PanelData }> {
  const [usage, recent] = await Promise.all([
    api<SchoolUsage[]>("/api/ai/usage"),
    api<AiRequestRow[]>("/api/ai/requests?limit=8"),
  ]);
  const sum = (k: keyof SchoolUsage) => usage.reduce((a, s) => a + Number(s[k] || 0), 0);
  const total = sum("total_requests");
  const saved = sum("rule_based_calls") + sum("no_ai_calls");
  const attention = usage.filter((s) => s.state !== "ok").length;
  const isSuper = me.role === "super_admin";
  const blocked = sum("blocked_requests");

  const stats: Stat[] = [
    { label: "AI calls this month", value: fmtInt(sum("ai_calls")), hint: `${fmtInt(sum("today_ai_calls"))} today` },
    { label: "AI cost this month", value: fmtUsd(sum("total_cost_usd")),
      hint: isSuper ? `${usage.length} school(s)` : `limit ${fmtUsd(usage[0]?.monthly_cost_limit_usd)}` },
    { label: "Answered without AI", value: total ? `${Math.round((saved * 100) / total)}%` : "–",
      hint: `${fmtInt(saved)} of ${fmtInt(total)} requests`, tone: "ok" },
    isSuper
      ? { label: "Schools needing attention", value: fmtInt(attention), hint: "at or over alert threshold", tone: attention ? "warn" : undefined }
      : { label: "Blocked requests", value: fmtInt(blocked), hint: "permission or limit", tone: blocked ? "warn" : undefined },
  ];

  const body = (
    <>
      <div className="schools-list">
        {usage.map((s) => {
          const pct = Math.max(s.pct_cost_limit, s.pct_request_limit, s.pct_daily_limit);
          const cls = s.state === "over_limit" ? "over" : s.state === "warning" ? "warn" : "ok";
          return (
            <div className="school-row" key={s.school_id}>
              <div className="row-between">
                <strong>{s.school_name}</strong>
                <span className="small muted">{pct.toFixed(0)}% of limit</span>
              </div>
              <div className="meter-track"><div className={`meter-fill ${cls}`} style={{ width: `${Math.min(pct, 100)}%` }} /></div>
              <span className="small muted">
                {fmtInt(s.ai_calls)} AI calls · {fmtUsd(s.total_cost_usd)} · {fmtInt(s.blocked_requests)} blocked
              </span>
            </div>
          );
        })}
      </div>
      <h4 className="sub">Recent activity</h4>
      {recent.length ? (
        <ul className="activity">
          {recent.map((r, i) => (
            <li key={r.id ?? i}>
              <span className={`dot status-${r.status}`} />
              <span className="activity-main">
                <strong>{r.tool_key || "unknown tool"}</strong>
                <span className="muted small">{humanize(r.route)} · {humanize(r.status)} · {r.role ?? ""}</span>
              </span>
              <span className="muted small">{timeAgo(r.created_at)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">No AI requests yet this month.</p>
      )}
    </>
  );
  return {
    stats,
    panel: { title: isSuper ? "Schools & recent AI activity" : "Your school & recent AI activity", body,
      link: { to: "/app/cost-meter", label: "Open cost meter →" } },
  };
}

async function loadTeacher(): Promise<{ stats: Stat[]; panel: PanelData }> {
  const classes = await api<ClassRow[]>("/api/report-cards/classes");
  const perClass = await Promise.all(
    classes.map(async (c) => {
      const exams = await api<ExamRow[]>(`/api/report-cards/exams?class_id=${encodeURIComponent(c.id)}`);
      if (!exams.length) return { c, exam: null as ExamRow | null, rows: [] as CommentRow[] };
      const rows = await api<CommentRow[]>(
        `/api/report-cards?class_id=${encodeURIComponent(c.id)}&exam_id=${encodeURIComponent(exams[0].id)}`,
      );
      return { c, exam: exams[0], rows };
    }),
  );
  const all = perClass.flatMap((p) => p.rows);
  const count = (rows: CommentRow[], ...st: string[]) => rows.filter((r) => st.includes(r.status ?? "")).length;
  const toReview = count(all, "draft", "rejected");

  const stats: Stat[] = [
    { label: "Classes", value: fmtInt(classes.length), hint: "you teach" },
    { label: "Students", value: fmtInt(all.length), hint: "in those classes" },
    { label: "Waiting for review", value: fmtInt(toReview), hint: "draft or rejected comments", tone: toReview ? "warn" : undefined },
    { label: "Approved", value: fmtInt(count(all, "approved", "printed")), hint: `${fmtInt(count(all, "printed"))} printed`, tone: "ok" },
  ];

  const body = perClass.length ? (
    <>
      {perClass.map(({ c, exam, rows }) => {
        const n = rows.length || 1;
        const seg = (k: string, st: string[]) => (
          <span className={`seg ${k}`} style={{ width: `${(count(rows, ...st) * 100) / n}%` }} />
        );
        return (
          <div className="class-row" key={c.id}>
            <div className="row-between">
              <strong>{c.label}</strong>
              <span className="small muted">{exam ? exam.name : "No exams"}</span>
            </div>
            <div className="stack-bar">{seg("printed", ["printed"])}{seg("approved", ["approved"])}{seg("draft", ["draft", "rejected"])}</div>
            <span className="small muted">
              {rows.length} students · {count(rows, "approved", "printed")} approved · {count(rows, "draft", "rejected")} to review ·{" "}
              {rows.filter((r) => !r.status).length} not started
            </span>
          </div>
        );
      })}
      <div className="legend small">
        <span><i className="seg printed" />Printed</span>
        <span><i className="seg approved" />Approved</span>
        <span><i className="seg draft" />To review</span>
        <span><i className="seg empty" />Not started</span>
      </div>
    </>
  ) : (
    <p className="muted">You are not assigned to any class yet.</p>
  );
  return { stats, panel: { title: "Report-card progress", body, link: { to: "/app/report-cards", label: "Open report cards →" } } };
}

async function loadOther(me: Me): Promise<{ stats: Stat[]; panel: PanelData }> {
  const tools = await api<AiTool[]>("/api/ai/tools");
  return {
    stats: [
      { label: "Your role", value: roleLabel(me.role), hint: me.school_name ?? "" },
      { label: "AI tools available", value: fmtInt(tools.length), hint: "for your role" },
    ],
    panel: {
      title: "What's coming for you",
      body: (
        <>
          <p className="muted">The features for your role are being built by the Vidyro team.</p>
          <ul className="plain">
            {tools.map((t) => (
              <li key={t.key}><Icon name="spark" /> {t.name} <span className="muted small">({humanize(t.max_route)})</span></li>
            ))}
          </ul>
        </>
      ),
    },
  };
}

// Keeps the last result per user so coming back to the dashboard is instant.
const lastView = new Map<string, { stats: Stat[]; panel: PanelData }>();

export default function Dashboard() {
  usePageTitle("Dashboard");
  const me = useMe();
  const [view, setView] = useState(() => lastView.get(me.id));
  const [error, setError] = useState<unknown>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let alive = true;
    setError(null);
    const load = ADMIN.includes(me.role) ? loadAdmin(me) : me.role === "teacher" ? loadTeacher() : loadOther(me);
    load.then((v) => { if (alive) { lastView.set(me.id, v); setView(v); } })
      .catch((err) => alive && setError(err));
    return () => { alive = false; };
    // Reload only when the user or role changes, not when the cached user object is refreshed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me.id, me.role, nonce]);

  const subtitle: Partial<Record<Role, string>> = {
    super_admin: "Here is how AI is being used across all schools.",
    school_admin: "Here is your school's AI usage and activity.",
    teacher: "Here is where your report-card comments stand.",
  };

  const actions: [string, string, IconName, string][] = [];
  if (["teacher", "school_admin", "super_admin"].includes(me.role))
    actions.push(["/app/report-cards", "Write report-card comments", "doc", "report-cards"]);
  if (["accountant", "school_admin"].includes(me.role))
    actions.push(["/app/finance-hr", "Open Finance & HR", "wallet", "finance-hr"]);
  if (ADMIN.includes(me.role)) actions.push(["/app/cost-meter", "Check AI usage", "gauge", "cost-meter"]);
  if (me.role === "super_admin") actions.push(["/app/playground", "Try the AI gateway", "spark", "playground"]);

  const mine = MODULES.filter((m) => m.roles.includes(me.role));

  return (
    <div className="page">
      <section className="hero">
        <div>
          <p className="muted small">
            {new Date().toLocaleDateString(undefined, { weekday: "long", year: "numeric", month: "long", day: "numeric" })}
          </p>
          <h2>{greeting(me.full_name)}</h2>
          <p className="muted">{subtitle[me.role] ?? "Here is what is available for you."}</p>
        </div>
        <div className="quick-actions">
          {actions.map(([to, label, icon, page], i) => (
            <Link key={to} className={`btn ${i ? "btn-secondary" : ""}`} to={to} onMouseEnter={() => preloadPage(page)}>
              <Icon name={icon} /><span>{label}</span>
            </Link>
          ))}
        </div>
      </section>

      <ErrorBanner error={error} onRetry={() => setNonce((n) => n + 1)} />

      <section className="stat-grid">
        {view
          ? view.stats.map((s) => <StatCard key={s.label} {...s} />)
          : [0, 1, 2, 3].map((i) => <Skeleton key={i} className="stat" />)}
      </section>

      <div className="dash-cols">
        <section className="panel">
          <div className="panel-head">
            <h3>{view?.panel.title ?? "Overview"}</h3>
            {view?.panel.link && <Link className="small" to={view.panel.link.to}>{view.panel.link.label}</Link>}
          </div>
          <div className="panel-body">
            {view ? view.panel.body : (<><Skeleton className="line" /><Skeleton className="line" /><Skeleton className="line" /></>)}
          </div>
        </section>

        <section className="panel">
          <div className="panel-head"><h3>Modules</h3></div>
          <div className="module-list">
            {mine.length ? mine.map((m) => {
              const inner = (
                <>
                  <span className="module-icon"><Icon name={m.icon} /></span>
                  <span className="module-text"><strong>{m.title}</strong><span className="muted small">{m.desc}</span></span>
                  <span className={`tag ${m.to ? "tag-ok" : ""}`}>{m.to ? "Open" : "Coming soon"}</span>
                </>
              );
              return m.to ? (
                <Link key={m.title} className="module" to={m.to} onMouseEnter={() => m.page && preloadPage(m.page)}>{inner}</Link>
              ) : (
                <div key={m.title} className="module disabled" title={`Being built by ${m.owner}`}>{inner}</div>
              );
            }) : <p className="muted">No modules for your role yet.</p>}
          </div>
        </section>
      </div>
    </div>
  );
}
