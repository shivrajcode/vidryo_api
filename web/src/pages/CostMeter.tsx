import { useEffect, useState, type FormEvent } from "react";
import { usePageTitle } from "../components/AppShell";
import { Drawer } from "../components/Drawer";
import { EmptyState, ErrorBanner, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { fmtInt, humanize } from "../lib/format";
import { useApi } from "../lib/useApi";
import type { AiRequestRow, SchoolUsage, ToolUsage } from "../lib/types";

function Bar({ label, pct, used, limit, threshold }: { label: string; pct: number; used: string | number; limit: string | number; threshold: number }) {
  const cls = pct >= 100 ? "over" : pct >= threshold ? "warn" : "ok";
  return (
    <div className="meter">
      <div className="meter-label"><span>{label}</span><span>{used} / {limit}</span></div>
      <div className="meter-track"><div className={`meter-fill ${cls}`} style={{ width: `${Math.min(pct, 100)}%` }} /></div>
    </div>
  );
}

function Table({ headers, rows }: { headers: string[]; rows: (string | number)[][] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{headers.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>
          {rows.length ? rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)
            : <tr><td colSpan={headers.length} className="muted">No data</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function UsageSummary({ s }: { s: SchoolUsage }) {
  return (
    <>
      <Bar label="Cost this month" pct={s.pct_cost_limit} used={"$" + Number(s.total_cost_usd).toFixed(4)}
        limit={"$" + s.monthly_cost_limit_usd} threshold={s.alert_threshold_pct} />
      <Bar label="AI requests this month" pct={s.pct_request_limit} used={s.ai_calls} limit={s.monthly_request_limit} threshold={s.alert_threshold_pct} />
      <Bar label="AI requests today" pct={s.pct_daily_limit} used={s.today_ai_calls} limit={s.daily_request_limit} threshold={s.alert_threshold_pct} />
      <div className="stats">
        <span><b>{s.total_requests}</b> total</span>
        <span><b>{s.ai_calls}</b> AI</span>
        <span><b>{s.rule_based_calls}</b> rule</span>
        <span><b>{s.no_ai_calls}</b> no-AI</span>
        <span><b>{s.blocked_requests}</b> blocked</span>
        <span><b>{s.error_requests}</b> errors</span>
        <span><b>{(s.input_tokens + s.output_tokens).toLocaleString()}</b> tokens</span>
        <span><b>{s.avg_latency_ms ?? "–"}</b> ms avg</span>
      </div>
    </>
  );
}

const blockText = (s: SchoolUsage) => `${s.school_code} · ${s.hard_block ? "hard block on" : "soft limit"}`;

function SchoolCard({ s, onOpen, active }: { s: SchoolUsage; onOpen: () => void; active: boolean }) {
  return (
    <article className={`card school state-${s.state} ${active ? "is-active" : ""}`}>
      <div className="row-between">
        <strong>{s.school_name}</strong>
        <span className={`badge ${s.state === "ok" ? "" : s.state === "warning" ? "warn" : "danger"}`}>{humanize(s.state)}</span>
      </div>
      <p className="muted small">{blockText(s)}</p>
      <UsageSummary s={s} />
      <button className="secondary" onClick={onOpen}>{active ? "Showing details" : "Details"}</button>
    </article>
  );
}

const PER_PAGE = 25;
const worst = (s: SchoolUsage) => Math.max(s.pct_cost_limit, s.pct_request_limit, s.pct_daily_limit);
const SORTS: Record<string, [string, (a: SchoolUsage, b: SchoolUsage) => number]> = {
  limit: ["Closest to limit", (a, b) => worst(b) - worst(a)],
  cost: ["Highest cost", (a, b) => Number(b.total_cost_usd) - Number(a.total_cost_usd)],
  calls: ["Most AI requests", (a, b) => b.ai_calls - a.ai_calls],
  name: ["Name", () => 0],
};

// Platform admin: one row per school, because there can be hundreds.
function SchoolsTable({ schools, onOpen }: { schools: SchoolUsage[]; onOpen: (id: string) => void }) {
  const [find, setFind] = useState("");
  const [state, setState] = useState("");
  const [sort, setSort] = useState("limit");
  const [page, setPage] = useState(0);
  const q = find.trim().toLowerCase();
  const rows = schools
    .filter((s) => (!state || s.state === state) && `${s.school_name} ${s.school_code}`.toLowerCase().includes(q))
    .sort((a, b) => SORTS[sort][1](a, b) || a.school_name.localeCompare(b.school_name, undefined, { numeric: true }));
  const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
  const at = Math.min(page, pages - 1);
  const change = (set: (v: string) => void) => (e: { target: { value: string } }) => { set(e.target.value); setPage(0); };

  return (
    <section className="panel">
      <div className="usage-tools">
        <input type="search" aria-label="Find a school" placeholder="Find a school by name or code" value={find} onChange={change(setFind)} />
        <select aria-label="Status" value={state} onChange={change(setState)}>
          <option value="">All statuses</option>
          <option value="ok">Ok</option>
          <option value="warning">Warning</option>
          <option value="over_limit">Over limit</option>
        </select>
        <select aria-label="Sort by" value={sort} onChange={change(setSort)}>
          {Object.entries(SORTS).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
        </select>
      </div>
      {rows.length ? (
        <div className="table-wrap">
          <table className="usage-table">
            <thead>
              <tr><th>School</th><th>Status</th><th>Limit used</th><th className="num">Cost (USD)</th><th className="num">AI this month</th>
                <th className="num">AI today</th><th className="num">Blocked</th><th className="num">Errors</th><th><span className="sr-only">Action</span></th></tr>
            </thead>
            <tbody>
              {rows.slice(at * PER_PAGE, (at + 1) * PER_PAGE).map((s) => (
                <tr key={s.school_id}>
                  <td><strong>{s.school_name}</strong><br /><span className="muted small">{s.school_code}</span></td>
                  <td><span className={`badge ${s.state === "ok" ? "" : s.state === "warning" ? "warn" : "danger"}`}>{humanize(s.state)}</span></td>
                  <td>
                    <div className="usage-bar">
                      <div className="meter-track"><div className={`meter-fill ${s.state === "over_limit" ? "over" : s.state === "warning" ? "warn" : "ok"}`} style={{ width: `${Math.min(worst(s), 100)}%` }} /></div>
                      <span className="small">{worst(s).toFixed(0)}%</span>
                    </div>
                  </td>
                  <td className="num">{Number(s.total_cost_usd).toFixed(2)} <span className="muted">/ {Number(s.monthly_cost_limit_usd)}</span></td>
                  <td className="num">{fmtInt(s.ai_calls)} <span className="muted">/ {fmtInt(s.monthly_request_limit)}</span></td>
                  <td className="num">{fmtInt(s.today_ai_calls)} <span className="muted">/ {fmtInt(s.daily_request_limit)}</span></td>
                  <td className="num">{fmtInt(s.blocked_requests)}</td>
                  <td className="num">{fmtInt(s.error_requests)}</td>
                  <td className="num"><button className="secondary small-btn" aria-label={`Details for ${s.school_name}`} onClick={() => onOpen(s.school_id)}>Details</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <EmptyState title="No school found">Change the search or the status.</EmptyState>}
      <div className="usage-foot">
        <span className="muted small">{rows.length ? `${at * PER_PAGE + 1}–${Math.min((at + 1) * PER_PAGE, rows.length)} of ${fmtInt(rows.length)} schools` : "0 schools"}</span>
        {pages > 1 && (
          <div className="row-gap">
            <button className="secondary small-btn" disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</button>
            <button className="secondary small-btn" disabled={at === pages - 1} onClick={() => setPage(at + 1)}>Next</button>
          </div>
        )}
      </div>
    </section>
  );
}

function LimitsForm({ s, onSaved }: { s: SchoolUsage; onSaved: () => void }) {
  const [v, setV] = useState({
    monthly_cost_limit_usd: String(s.monthly_cost_limit_usd),
    monthly_request_limit: String(s.monthly_request_limit),
    daily_request_limit: String(s.daily_request_limit),
    alert_threshold_pct: String(s.alert_threshold_pct),
    hard_block: s.hard_block,
  });
  const [msg, setMsg] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMsg("");
    try {
      await api(`/api/ai/limits/${encodeURIComponent(s.school_id)}`, {
        method: "PUT",
        body: {
          monthly_cost_limit_usd: v.monthly_cost_limit_usd,
          monthly_request_limit: Number(v.monthly_request_limit),
          daily_request_limit: Number(v.daily_request_limit),
          alert_threshold_pct: Number(v.alert_threshold_pct),
          hard_block: v.hard_block,
        },
      });
      setMsg("Saved.");
      onSaved();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const field = (key: keyof typeof v, label: string, props: React.InputHTMLAttributes<HTMLInputElement>) => (
    <label>
      {label}
      <input {...props} required value={String(v[key])} onChange={(e) => setV({ ...v, [key]: e.target.value })} />
    </label>
  );

  return (
    <form className="form-grid" onSubmit={submit}>
      <h4 className="span-2">Limits</h4>
      {field("monthly_cost_limit_usd", "Monthly cost limit (USD)", { type: "number", min: 0, step: 0.01 })}
      {field("monthly_request_limit", "Monthly AI requests", { type: "number", min: 0, step: 1 })}
      {field("daily_request_limit", "Daily AI requests", { type: "number", min: 0, step: 1 })}
      {field("alert_threshold_pct", "Alert at (% of limit)", { type: "number", min: 1, max: 100 })}
      <label className="inline">
        <input type="checkbox" checked={v.hard_block} onChange={(e) => setV({ ...v, hard_block: e.target.checked })} />
        Block AI when a limit is reached
      </label>
      <div className="row-gap">
        <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save limits"}</button>
        <span className="muted small">{msg}</span>
      </div>
      <div className="span-2"><ErrorBanner error={error} /></div>
    </form>
  );
}

function Detail({ s, month, isSuper, onSaved }: { s: SchoolUsage; month: string; isSuper: boolean; onSaved: () => void }) {
  const q = new URLSearchParams({ school_id: s.school_id });
  if (month) q.set("month", month);
  const tools = useApi<ToolUsage[]>(`/api/ai/usage/tools?${q}`);
  const reqs = useApi<AiRequestRow[]>(`/api/ai/requests?school_id=${encodeURIComponent(s.school_id)}&limit=25`);

  return (
    <div className="detail">
      {isSuper && <LimitsForm s={s} onSaved={onSaved} />}
      <ErrorBanner error={tools.error || reqs.error} />
      <h4>By tool</h4>
      {tools.data ? (
        <Table headers={["Tool", "Module", "Requests", "AI calls", "Blocked", "Errors", "Tokens", "Cost (USD)", "Avg ms"]}
          rows={tools.data.map((t) => [t.tool_key, t.module, t.total_requests, t.ai_calls, t.blocked_requests, t.error_requests,
            t.input_tokens + t.output_tokens, Number(t.total_cost_usd).toFixed(6), t.avg_latency_ms ?? "–"])} />
      ) : <Skeleton className="line" />}
      <h4>Latest requests {!isSuper && <span className="muted small">(masked text only)</span>}</h4>
      {reqs.data ? (
        <Table headers={["Time", "Role", "Tool", "Route", "Status", "Tokens", "Cost", "ms", isSuper ? "Error" : "Request (masked)"]}
          rows={reqs.data.map((r) => [new Date(r.created_at).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" }), r.role ?? "", r.tool_key ?? "", r.route, r.status,
            r.input_tokens + r.output_tokens, Number(r.cost_usd).toFixed(6), r.latency_ms ?? "",
            (r.request_summary || r.error_message || "").slice(0, 80)])} />
      ) : <Skeleton className="line" />}
    </div>
  );
}

export default function CostMeter() {
  usePageTitle("AI cost meter");
  const me = useMe();
  const isSuper = me.role === "super_admin";
  const now = new Date();
  const [month, setMonth] = useState(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`);
  const [selected, setSelected] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const usage = useApi<SchoolUsage[]>(`/api/ai/usage${month ? `?month=${encodeURIComponent(month)}` : ""}`);
  const schools = usage.data ?? [];

  // A school admin has one school: open it straight away.
  useEffect(() => {
    if (me.role === "school_admin" && schools.length === 1 && !selected) setSelected(schools[0].school_id);
  }, [me.role, schools, selected]);

  const current = schools.find((s) => s.school_id === selected);

  return (
    <div className="page">
      <div className="row-between">
        <h2>AI usage and limits</h2>
        <label className="inline">Month <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} /></label>
      </div>
      <p className="muted lead">Months follow Nepal time. Bars show usage against each school's limit; amber at the alert threshold, red when over.</p>
      <ErrorBanner error={usage.error} onRetry={usage.reload} />

      {usage.data ? (
        isSuper && schools.length ? (
          <SchoolsTable schools={schools} onOpen={(id) => { setSelected(id); setDrawer(true); }} />
        ) : schools.length ? (
          <div className="grid">
            {schools.map((s) => (
              <SchoolCard key={s.school_id} s={s} active={s.school_id === selected} onOpen={() => setSelected(s.school_id)} />
            ))}
          </div>
        ) : <EmptyState title="No schools yet" />
      ) : (
        <div className="grid">{[0, 1].map((i) => <Skeleton key={i} className="card-skeleton tall" />)}</div>
      )}

      {/* The last school stays in the drawer while it slides out. */}
      {isSuper && (
        <Drawer open={drawer && Boolean(current)} title={current?.school_name ?? ""} subtitle={current && blockText(current)}
          onClose={() => setDrawer(false)}>
          {current && (
            <>
              <UsageSummary s={current} />
              <Detail key={current.school_id} s={current} month={month} isSuper onSaved={usage.reload} />
            </>
          )}
        </Drawer>
      )}
      {!isSuper && current && (
        <section className="card">
          <div className="row-between">
            <h3>{current.school_name}</h3>
            <button className="btn-ghost" onClick={() => setSelected(null)}>Close</button>
          </div>
          <Detail s={current} month={month} isSuper={false} onSaved={usage.reload} />
        </section>
      )}
    </div>
  );
}
