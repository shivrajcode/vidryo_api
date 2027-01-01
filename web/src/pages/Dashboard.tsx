import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { usePageTitle } from "../components/AppShell";
import { Icon, type IconName } from "../components/Icon";
import { ErrorBanner, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { fmtInt, fmtUsd, humanize, timeAgo } from "../lib/format";
import { preloadPage } from "./lazy";
import type { AiRequestRow, AttendanceToday, ChildSummary, ClassRow, CommentRow, ExamRow, Me, Role, SchoolCounts, SchoolUsage } from "../lib/types";

const ADMIN: Role[] = ["super_admin", "school_admin"];

const MODULES: { title: string; desc: string; to?: string; page?: string; icon: IconName; owner?: string; roles: Role[] }[] = [
  { title: "Report-card comments", desc: "Facts by code, wording by AI, teacher approval before printing.",
    to: "/app/report-cards", page: "report-cards", icon: "doc", roles: ["school_admin", "teacher"] },
  { title: "Attendance", desc: "Take attendance, see reports and ask the assistant.",
    to: "/app/attendance", page: "attendance", icon: "check", roles: ["teacher", "school_admin"] },
  { title: "AI playground", desc: "Try the AI gateway: routing, name masking, tokens and cost.",
    to: "/app/playground", page: "playground", icon: "spark", roles: ["super_admin"] },
  { title: "AI cost meter", desc: "Usage and limits per school; block AI when a limit is reached.",
    to: "/app/cost-meter", page: "cost-meter", icon: "gauge", roles: ADMIN },
  { title: "Parent & student assistant", desc: "Attendance, fees, homework and notices in EN / NE.",
    to: "/app/assistant", page: "assistant", icon: "chat", owner: "Samir", roles: ["parent", "student"] },
  { title: "Notifications", desc: "View your school notifications.",
    to: "/app/notifications", page: "notifications", icon: "bell", owner: "Samir", roles: ["school_admin", "teacher", "staff", "accountant", "parent", "student"] },
  { title: "Transport, reception, library, canteen", desc: "Bus alerts, pickups, book search, allergens.",
    icon: "bus", owner: "Anuj", roles: ["parent", "student", "staff", "school_admin", "teacher"] },
  { title: "Finance & HR drafts", desc: "Fee reminders, vouchers, payroll checks, leave cover.",
    to: "/app/finance-hr", page: "finance-hr", icon: "wallet", roles: ["accountant", "school_admin"] },
  { title: "Users", desc: "Add people to the school and choose what they can open.",
    to: "/app/users", page: "users", icon: "user", roles: ["school_admin"] },
  { title: "School admins", desc: "Choose who runs each school.",
    to: "/app/users", page: "users", icon: "user", roles: ["super_admin"] },
  { title: "Monitoring", desc: "AI response times, errors and test results.",
    to: "/app/monitoring", page: "monitoring", icon: "pulse", roles: ADMIN },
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

interface View { stats: Stat[]; panel: PanelData }

// Today's attendance, shared by the teacher and school admin dashboards.
function attendanceStats(today: AttendanceToday): Stat[] {
  const sum = (k: "students" | "marked" | "present" | "absent") => today.classes.reduce((a, c) => a + c[k], 0);
  const waiting = today.classes.filter((c) => c.students && c.marked < c.students).length;
  const marked = sum("marked");
  return [
    { label: "Students", value: fmtInt(sum("students")), hint: `in ${fmtInt(today.classes.length)} ${today.classes.length === 1 ? "class" : "classes"}` },
    { label: "Present today", value: marked ? `${fmtInt(sum("present"))} of ${fmtInt(marked)}` : "–",
      hint: marked ? `${fmtInt(sum("absent"))} absent` : "attendance not taken yet", tone: marked ? "ok" : undefined },
    { label: "Classes to mark", value: fmtInt(today.is_holiday ? 0 : waiting), hint: today.is_holiday ? "Saturday, school is closed" : "for today",
      tone: waiting && !today.is_holiday ? "warn" : undefined },
  ];
}

function AttendanceList({ today }: { today: AttendanceToday }) {
  return (
    <ul className="activity">
      {today.classes.map((c) => (
        <li key={c.id}>
          <span className={`dot ${c.marked && c.marked >= c.students ? "status-success" : "status-blocked_limit"}`} />
          <span className="activity-main">
            <strong>{c.label}</strong>
            <span className="muted small">{c.marked ? `${c.present} present · ${c.absent} absent` : `${c.students} students · not marked`}</span>
          </span>
          <Link className="small" to={`/app/attendance?class=${c.id}`}>{c.marked ? "View" : "Take attendance"}</Link>
        </li>
      ))}
    </ul>
  );
}

// The platform admin sees how big and how busy each school is, never who is in it.
async function loadPlatform(): Promise<View> {
  const [schools, usage] = await Promise.all([
    api<SchoolCounts[]>("/api/dashboard/platform"),
    api<SchoolUsage[]>("/api/ai/usage"),
  ]);
  const sum = (k: "students" | "logins") => schools.reduce((a, s) => a + s[k], 0);
  const active = schools.filter((s) => s.is_active).length;
  const attention = usage.filter((s) => s.state !== "ok").length;
  const aiOf = new Map(usage.map((u) => [u.school_id, u]));
  const used = (id: string) => { const ai = aiOf.get(id); return ai ? Math.max(ai.pct_cost_limit, ai.pct_request_limit, ai.pct_daily_limit) : 0; };
  // There can be hundreds of schools: show the ones closest to their limit.
  const top = [...schools].sort((a, b) => used(b.id) - used(a.id) || b.students - a.students).slice(0, 6);
  return {
    stats: [
      { label: "Schools", value: fmtInt(schools.length), hint: `${fmtInt(active)} active` },
      { label: "Students", value: fmtInt(sum("students")), hint: "across all schools" },
      { label: "People with a login", value: fmtInt(sum("logins")), hint: "across all schools" },
      { label: "AI cost this month", value: fmtUsd(usage.reduce((a, s) => a + Number(s.total_cost_usd || 0), 0)),
        hint: attention ? `${fmtInt(attention)} ${attention === 1 ? "school" : "schools"} near or over the limit` : "all schools within limits",
        tone: attention ? "warn" : "ok" },
    ],
    panel: {
      title: schools.length > top.length ? "Schools using the most AI" : "Schools", link: { to: "/app/cost-meter", label: `See all ${fmtInt(schools.length)} →` },
      body: schools.length ? (
        <div className="schools-list">
          {top.map((s) => {
            const ai = aiOf.get(s.id);
            const pct = used(s.id);
            const cls = ai?.state === "over_limit" ? "over" : ai?.state === "warning" ? "warn" : "ok";
            return (
              <div className="school-row" key={s.id}>
                <div className="row-between">
                  <strong>{s.name}</strong>
                  <span className="small muted">{s.code} · {s.is_active ? "active" : "not active"} · since {s.joined}</span>
                </div>
                <span className="small">{fmtInt(s.students)} students · {fmtInt(s.classes)} classes · {fmtInt(s.staff)} staff · {fmtInt(s.logins)} logins</span>
                <div className="meter-track"><div className={`meter-fill ${cls}`} style={{ width: `${Math.min(pct, 100)}%` }} /></div>
                <span className="small muted">{fmtInt(ai?.ai_calls ?? 0)} AI calls this month · {pct.toFixed(0)}% of limit</span>
              </div>
            );
          })}
        </div>
      ) : <p className="muted">No schools yet.</p>,
    },
  };
}

async function loadSchoolAdmin(): Promise<View> {
  const [usage, recent, today] = await Promise.all([
    api<SchoolUsage[]>("/api/ai/usage"),
    api<AiRequestRow[]>(`/api/ai/requests?limit=5`),
    api<AttendanceToday>("/api/attendance/today"),
  ]);
  const sum = (k: keyof SchoolUsage) => usage.reduce((a, s) => a + Number(s[k] || 0), 0);
  const cost: Stat = { label: "AI cost this month", value: fmtUsd(sum("total_cost_usd")), hint: `limit ${fmtUsd(usage[0]?.monthly_cost_limit_usd)}` };

  const body = (
    <>
      <AttendanceList today={today} />
      <h4 className="sub">AI usage</h4>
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
                <strong>{humanize(r.tool_key) || "unknown tool"}</strong>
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
    stats: [...attendanceStats(today), cost],
    panel: { title: "Today's attendance", body, link: { to: "/app/attendance", label: "Open attendance →" } },
  };
}

async function loadTeacher(): Promise<View> {
  const [classes, today] = await Promise.all([
    api<ClassRow[]>("/api/report-cards/classes"),
    api<AttendanceToday>("/api/attendance/today"),
  ]);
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
    ...attendanceStats(today),
    { label: "Comments to review", value: fmtInt(toReview), hint: `${fmtInt(count(all, "approved", "printed"))} approved`, tone: toReview ? "warn" : undefined },
  ];

  const body = perClass.length ? (
    <>
      <AttendanceList today={today} />
      <h4 className="sub">Report-card comments</h4>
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
        <span><i className="seg not-started" />Not started</span>
      </div>
    </>
  ) : (
    <p className="muted">You are not assigned to any class yet.</p>
  );
  return { stats, panel: { title: "Your classes today", body, link: { to: "/app/attendance", label: "Open attendance →" } } };
}

async function loadFamily(me: Me): Promise<View> {
  const [children, unread] = await Promise.all([api<ChildSummary[]>("/api/dashboard/family"), unreadStat()]);
  const one = children.length === 1 ? children[0] : null;
  const rates = children.flatMap((c) => (c.attendance_percent == null ? [] : [c.attendance_percent]));
  const homework = children.reduce((a, c) => a + c.homework_due, 0);
  const lowest = rates.length ? Math.min(...rates) : null;
  const owing = children.filter((c) => c.fees_outstanding && c.fees_outstanding !== "NPR 0.00");
  const stats: Stat[] = [
    { label: one ? "Attendance this month" : "Lowest attendance", value: lowest == null ? "–" : `${lowest}%`,
      hint: lowest == null ? "not marked yet this month" : one ? `${one.days_absent} absent in ${one.days_marked} ${one.days_marked === 1 ? "day" : "days"}` : "this month",
      tone: lowest == null ? undefined : lowest < 80 ? "warn" : "ok" },
    { label: "Homework to do", value: fmtInt(homework), hint: "not handed in yet" },
    one
      ? { label: "Fees to pay", value: one.fees_outstanding?.replace(".00", "") ?? "–", hint: one.fees_next_due ? `next due ${one.fees_next_due}` : owing.length ? "past the due date" : "all paid", tone: owing.length ? "warn" : "ok" }
      : { label: "Children with fees due", value: fmtInt(owing.length), hint: `of ${fmtInt(children.length)} children`, tone: owing.length ? "warn" : "ok" },
    unread,
  ];
  const body = children.length ? children.map((c) => (
    <div className="child" key={c.student_id}>
      <div className="row-between">
        <strong>{c.full_name}</strong>
        <span className="muted small">{c.class_label ?? "No class yet"}</span>
      </div>
      <dl className="child-facts">
        <div><dt>Attendance</dt><dd>{c.attendance_percent == null ? "Not marked" : `${c.attendance_percent}%`}</dd></div>
        <div><dt>Fees to pay</dt><dd>{c.fees_outstanding?.replace(".00", "") ?? "None"}</dd></div>
        <div><dt>Next exam</dt><dd>{c.next_exam ? `${c.next_exam}, ${c.next_exam_date}` : "None planned"}</dd></div>
      </dl>
      {c.homework.length > 0 && (
        <ul className="activity">
          {c.homework.map((h) => (
            <li key={h.title + h.due}><Icon name="doc" /><span className="activity-main">{h.title}</span><span className="muted small">due {h.due}</span></li>
          ))}
        </ul>
      )}
    </div>
  )) : <p className="muted">No student is linked to your account yet. Ask your school admin to link one.</p>;
  return { stats, panel: { title: me.role === "student" ? "Your school life" : "Your children", body, link: { to: "/app/assistant", label: "Ask the assistant →" } } };
}

interface InboxRow { id: string; title: string; body: string; created_at: string; read_at: string | null }
const loadInbox = () => api<InboxRow[]>("/api/notifications");

async function unreadStat(): Promise<Stat> {
  const unread = (await loadInbox()).filter((n) => !n.read_at).length;
  return { label: "Unread notifications", value: fmtInt(unread), hint: "in your inbox", tone: unread ? "warn" : undefined };
}

function InboxList({ rows }: { rows: InboxRow[] }) {
  if (!rows.length) return <p className="muted">No notifications yet. School updates will show up here.</p>;
  return (
    <ul className="activity">
      {rows.slice(0, 6).map((n) => (
        <li key={n.id}>
          <span className={`dot ${n.read_at ? "" : "status-blocked_limit"}`} />
          <span className="activity-main"><strong>{n.title}</strong><span className="muted small">{n.body}</span></span>
          <span className="muted small">{timeAgo(n.created_at)}</span>
        </li>
      ))}
    </ul>
  );
}

interface Defaulters { count: number; total_due: string; rows: { invoice_id: string; student_name: string; class_name: string | null; amount_due: string; days_overdue: number }[] }
const npr = (v: number | string) => `NPR ${Number(v).toLocaleString(undefined, { maximumFractionDigits: 0 })}`;

async function loadAccountant(): Promise<View> {
  const [buckets, drafts, unread] = await Promise.all([
    Promise.all(["under_1m", "1_to_3m", "over_3m"].map((b) => api<Defaulters>(`/api/finance-hr/defaulters?bucket=${b}`))),
    api<{ id: string; status: string }[]>("/api/finance-hr/drafts"),
    unreadStat(),
  ]);
  const rows = buckets.flatMap((b) => b.rows).sort((a, b) => b.days_overdue - a.days_overdue);
  const waiting = drafts.filter((d) => d.status === "draft").length;
  return {
    stats: [
      { label: "Overdue fees", value: npr(buckets.reduce((a, b) => a + Number(b.total_due), 0)), hint: `${fmtInt(rows.length)} ${rows.length === 1 ? "invoice" : "invoices"}`, tone: rows.length ? "warn" : "ok" },
      { label: "Over 3 months", value: fmtInt(buckets[2].count), hint: npr(buckets[2].total_due), tone: buckets[2].count ? "warn" : undefined },
      { label: "Drafts waiting", value: fmtInt(waiting), hint: "for approval", tone: waiting ? "warn" : undefined },
      unread,
    ],
    panel: {
      title: "Longest overdue fees",
      link: { to: "/app/finance-hr", label: "Open Finance & HR →" },
      body: rows.length ? (
        <ul className="activity">
          {rows.slice(0, 6).map((r) => (
            <li key={r.invoice_id}>
              <span className="activity-main"><strong>{r.student_name}</strong><span className="muted small">{r.class_name ?? "No class"} · {r.days_overdue} days overdue</span></span>
              <strong>{npr(r.amount_due)}</strong>
            </li>
          ))}
        </ul>
      ) : <p className="muted">No overdue fees.</p>,
    },
  };
}

async function loadStaff(me: Me): Promise<View> {
  const rows = await loadInbox();
  const week = rows.filter((n) => Date.now() - new Date(n.created_at).getTime() < 7 * 86400_000).length;
  return {
    stats: [
      { label: "Unread notifications", value: fmtInt(rows.filter((n) => !n.read_at).length), hint: "in your inbox" },
      { label: "New this week", value: fmtInt(week), hint: me.school_name ?? "" },
    ],
    panel: { title: "Latest notifications", body: <InboxList rows={rows} />, link: { to: "/app/notifications", label: "Open inbox →" } },
  };
}

const LOADERS: Record<Role, (me: Me) => Promise<View>> = {
  super_admin: loadPlatform, school_admin: loadSchoolAdmin, teacher: loadTeacher,
  parent: loadFamily, student: loadFamily, accountant: loadAccountant, staff: loadStaff,
};

// Keeps the last result per user so coming back to the dashboard is instant.
const lastView = new Map<string, View>();

export default function Dashboard() {
  usePageTitle("Dashboard");
  const me = useMe();
  const [view, setView] = useState(() => lastView.get(me.id));
  const [error, setError] = useState<unknown>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let alive = true;
    setError(null);
    LOADERS[me.role](me).then((v) => { if (alive) { lastView.set(me.id, v); setView(v); } })
      .catch((err) => alive && setError(err));
    return () => { alive = false; };
    // Reload only when the user or role changes, not when the cached user object is refreshed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me.id, me.role, nonce]);

  const subtitle: Partial<Record<Role, string>> = {
    super_admin: "Here is how the platform is doing across all schools.",
    school_admin: "Here is how your school is doing today.",
    teacher: "Here is where your classes stand today.",
    parent: "Here is how your family is doing at school.",
    student: "Here is what is coming up for you.",
    accountant: "Here is what needs your attention in fees and drafts.",
  };

  const actions: [string, string, IconName, string][] = [];
  if (["teacher", "school_admin"].includes(me.role)) {
    actions.push(["/app/attendance", "Take attendance", "check", "attendance"]);
    actions.push(["/app/attendance?tab=ask", "Ask about attendance", "chat", "attendance"]);
  }
  if (["parent", "student"].includes(me.role)) actions.push(["/app/assistant", "Ask the assistant", "chat", "assistant"]);
  if (["teacher", "school_admin"].includes(me.role))
    actions.push(["/app/report-cards", "Write report-card comments", "doc", "report-cards"]);
  if (me.role === "accountant")
    actions.push(["/app/finance-hr", "Open Finance & HR", "wallet", "finance-hr"]);
  if (me.role === "super_admin") actions.push(["/app/cost-meter", "Check AI usage", "gauge", "cost-meter"]);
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

      <section className="stat-grid dash-stats">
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
