import { useState } from "react";
import { usePageTitle } from "../components/AppShell";
import { EmptyState, ErrorBanner, Skeleton } from "../components/ui";
import { useMe } from "../lib/auth";
import { fmtInt, fmtUsd, humanize } from "../lib/format";
import { useApi } from "../lib/useApi";

// Page for Raj Krishna's monitoring API (app/modules/monitoring).
interface Summary {
  total_requests: number; successful_requests: number; failed_requests: number; blocked_requests: number;
  input_tokens: number; output_tokens: number; total_cost_usd: number; avg_latency_ms: number | null; truncated: boolean;
}
interface ByTool {
  items: { tool_key: string | null; module: string; requests: number; failed_requests: number; total_tokens: number; total_cost_usd: number; avg_latency_ms: number | null }[];
}
interface Monthly { items: { month: string; requests: number; failed_requests: number; total_tokens: number; total_cost_usd: number }[] }
interface Status { status: string; tables: { table: string; ready: boolean; row_count: number | null }[] }

const TABLE_LABELS: Record<string, string> = {
  ai_requests: "AI requests logged", test_cases: "Test cases", test_runs: "Test results recorded", perf_measurements: "Speed measurements",
};
const ms = (v: number | null) => (v == null ? "–" : `${fmtInt(Math.round(v))} ms`);

export default function Monitoring() {
  usePageTitle("Monitoring");
  const me = useMe();
  const [days, setDays] = useState(30);
  const summary = useApi<Summary>(`/api/monitoring/ai-usage/summary?days=${days}`);
  const tools = useApi<ByTool>(`/api/monitoring/ai-usage/by-tool?days=${days}`);
  const monthly = useApi<Monthly>("/api/monitoring/ai-usage/monthly?months=6");
  const status = useApi<Status>("/api/monitoring/status");
  const s = summary.data;
  const error = summary.error ?? tools.error ?? monthly.error ?? status.error;
  const retry = () => { void summary.reload(); void tools.reload(); void monthly.reload(); void status.reload(); };
  const busiest = Math.max(1, ...(monthly.data?.items ?? []).map((m) => m.requests));

  const stats = s && [
    { label: "AI requests", value: fmtInt(s.total_requests), hint: `${fmtInt(s.input_tokens + s.output_tokens)} tokens` },
    { label: "Average response", value: ms(s.avg_latency_ms), hint: "from question to answer" },
    { label: "Failed", value: fmtInt(s.failed_requests), hint: `${fmtInt(s.blocked_requests)} blocked by role or limit`, warn: s.failed_requests > 0 },
    { label: "Cost", value: fmtUsd(s.total_cost_usd), hint: `last ${days} days` },
  ];

  return (
    <div className="page">
      <section className="hero">
        <p className="muted">{me.role === "super_admin" ? "AI speed, errors and cost across all schools." : "AI speed, errors and cost for your school."}</p>
        <label className="inline" htmlFor="mon-days">Period
          <select id="mon-days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[7, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}
          </select>
        </label>
      </section>
      <ErrorBanner error={error} onRetry={retry} />
      {s?.truncated && <p className="banner banner-info">There are more requests than can be counted at once. These numbers are partial.</p>}
      <section className="stat-grid">
        {stats ? stats.map((c) => (
          <div key={c.label} className={`stat ${c.warn ? "tone-warn" : ""}`}>
            <span className="stat-label">{c.label}</span><span className="stat-value">{c.value}</span><span className="stat-hint">{c.hint}</span>
          </div>
        )) : [0, 1, 2, 3].map((i) => <Skeleton key={i} className="stat" />)}
      </section>
      <div className="dash-cols">
        <section className="panel">
          <div className="panel-head"><h3>By feature</h3></div>
          {!tools.data ? <div className="panel-body"><Skeleton className="line" /><Skeleton className="line" /></div>
            : !tools.data.items.length ? <EmptyState title="No AI requests in this period" />
            : (
              <div className="table-wrap panel-table">
                <table>
                  <thead><tr><th>Feature</th><th className="num">Requests</th><th className="num">Failed</th><th className="num">Response</th><th className="num">Cost</th></tr></thead>
                  <tbody>
                    {tools.data.items.map((t) => (
                      <tr key={`${t.module}-${t.tool_key}`}>
                        <td>{humanize(t.tool_key) || "Unknown feature"}</td><td className="num">{fmtInt(t.requests)}</td>
                        <td className="num">{fmtInt(t.failed_requests)}</td><td className="num">{ms(t.avg_latency_ms)}</td><td className="num">{fmtUsd(t.total_cost_usd)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
        </section>
        <div className="panel-stack">
          <section className="panel">
            <div className="panel-head"><h3>Requests by month</h3></div>
            <div className="panel-body">
              {!monthly.data ? <Skeleton className="line" /> : !monthly.data.items.length ? <p className="muted">No requests yet.</p>
                : monthly.data.items.map((m) => (
                  <div className="meter" key={m.month}>
                    <div className="meter-label"><span>{m.month}</span><span>{fmtInt(m.requests)} · {fmtUsd(m.total_cost_usd)}</span></div>
                    <div className="meter-track"><div className="meter-fill plain" style={{ width: `${(m.requests * 100) / busiest}%` }} /></div>
                  </div>
                ))}
            </div>
          </section>
          <section className="panel">
            <div className="panel-head"><h3>Testing and logs</h3>{status.data && <span className={`badge ${status.data.status === "ok" ? "" : "danger"}`}>{status.data.status === "ok" ? "All readable" : "Needs attention"}</span>}</div>
            <div className="panel-body">
              {!status.data ? <Skeleton className="line" /> : status.data.tables.map((t) => (
                <div className="row-between" key={t.table}><span>{TABLE_LABELS[t.table] ?? humanize(t.table)}</span>
                  <strong>{t.ready ? fmtInt(t.row_count) : "Not readable"}</strong></div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
