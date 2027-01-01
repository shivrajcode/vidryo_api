import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router";
import { usePageTitle } from "../components/AppShell";
import { Icon } from "../components/Icon";
import { EmptyState, ErrorBanner, Notice, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { errorMessage, initials } from "../lib/format";
import { invalidate, useApi } from "../lib/useApi";
import type { AttendanceStatus, AttendanceToday } from "../lib/types";
import "../styles/attendance.css";

interface Roster {
  date: string;
  is_holiday: boolean;
  last_marked_at: string | null;
  rows: { student_id: string; full_name: string; student_code: string; roll_no: number | null; status: AttendanceStatus | null }[];
}
interface Report {
  days_marked: number;
  percent: number | null;
  rows: { student_id: string; full_name: string; roll_no: number | null; present: number; late: number; absent: number; excused: number; percent: number | null }[];
}
interface Answer { answer: string; columns: string[]; rows: (string | number | null)[][]; route: string; language: string }

const STATUSES: [AttendanceStatus, string][] = [["present", "Present"], ["absent", "Absent"], ["late", "Late"], ["excused", "Excused"]];
const TABS = [["mark", "Take attendance"], ["report", "Report"], ["ask", "Ask the assistant"]] as const;
const LOW = 80;

// --------------------------------------------------------------- take attendance

function Mark({ classId, today }: { classId: string; today: string }) {
  const [day, setDay] = useState(today);
  const path = `/api/attendance/roster?class_id=${classId}&day=${day}`;
  const roster = useApi<Roster>(day ? path : null);
  const [marks, setMarks] = useState<Record<string, AttendanceStatus>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState("");

  const saved = useMemo(
    () => Object.fromEntries((roster.data?.rows ?? []).flatMap((r) => (r.status ? [[r.student_id, r.status]] : []))) as Record<string, AttendanceStatus>,
    [roster.data],
  );
  useEffect(() => setMarks(saved), [saved]);
  useEffect(() => { setMessage(""); setError(null); }, [path]);

  const rows = roster.data?.rows ?? [];
  const left = rows.filter((r) => !marks[r.student_id]).length;
  const changed = rows.some((r) => marks[r.student_id] !== saved[r.student_id]);
  const count = (s: AttendanceStatus) => rows.filter((r) => marks[r.student_id] === s).length;
  const set = (id: string, status: AttendanceStatus) => { setMessage(""); setMarks((m) => ({ ...m, [id]: status })); };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api("/api/attendance", {
        method: "PUT",
        body: { class_id: classId, date: day, entries: rows.map((r) => ({ student_id: r.student_id, status: marks[r.student_id] })) },
      });
      invalidate("/api/attendance");
      await roster.reload();
      setMessage(`Attendance saved for ${rows.length} students.`);
    } catch (err) {
      setError(err);
    }
    setBusy(false);
  };

  return (
    <section className="panel">
      <div className="att-bar">
        <label htmlFor="att-day">Date
          <input id="att-day" type="date" max={today} value={day} disabled={busy} onChange={(e) => setDay(e.target.value)} />
        </label>
        {/* Fills the gaps only, so marks already made are never lost. */}
        <button type="button" className="btn-ghost" disabled={!left || busy}
          onClick={() => setMarks((m) => ({ ...Object.fromEntries(rows.map((r) => [r.student_id, "present" as const])), ...m }))}>
          Mark the rest present
        </button>
      </div>
      {roster.data?.is_holiday && <p className="att-note">This is a Saturday. Only save attendance if school was open.</p>}
      {roster.error ? <div className="panel-body"><ErrorBanner error={roster.error} onRetry={roster.reload} /></div>
        : !day ? <EmptyState title="Choose a date" />
        : !roster.data ? <div className="panel-body"><Skeleton className="line" /><Skeleton className="line" /><Skeleton className="line" /></div>
        : !rows.length ? <EmptyState title="No students in this class">Ask your school admin to add them.</EmptyState>
        : (
          <>
            <ul className="att-list">
              {rows.map((r) => (
                <li key={r.student_id}>
                  <fieldset disabled={busy}>
                    <legend><span className="att-roll">{r.roll_no ?? "–"}</span>{r.full_name}</legend>
                    <div className="att-options">
                      {STATUSES.map(([value, label]) => (
                        <label key={value} className={`att-option is-${value}`}>
                          <input type="radio" name={r.student_id} checked={marks[r.student_id] === value} onChange={() => set(r.student_id, value)} />
                          <span>{label}</span>
                        </label>
                      ))}
                    </div>
                  </fieldset>
                </li>
              ))}
            </ul>
            <div className="att-save">
              {error != null && <ErrorBanner error={error} />}
              <Notice>{message}</Notice>
              <div className="att-save-row">
                <span className="att-counts">
                  {STATUSES.map(([s, label]) => <span key={s}><b>{count(s)}</b> {label.toLowerCase()}</span>)}
                </span>
                <button type="button" disabled={busy || left > 0 || !changed} onClick={() => void save()}>
                  {busy ? "Saving…" : left ? `${left} left to mark` : changed ? "Save attendance" : "Saved"}
                </button>
              </div>
            </div>
          </>
        )}
    </section>
  );
}

// ------------------------------------------------------------------------ report

function ReportView({ classId, today }: { classId: string; today: string }) {
  const [start, setStart] = useState(`${today.slice(0, 8)}01`);
  const [end, setEnd] = useState(today);
  const valid = Boolean(start && end && start <= end);
  const report = useApi<Report>(valid ? `/api/attendance/report?class_id=${classId}&start=${start}&end=${end}` : null);
  return (
    <section className="panel">
      <div className="att-bar">
        <label htmlFor="att-start">From<input id="att-start" type="date" max={today} value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label htmlFor="att-end">To<input id="att-end" type="date" max={today} value={end} onChange={(e) => setEnd(e.target.value)} /></label>
        {report.data && (
          <p className="att-total"><strong>{report.data.percent == null ? "–" : `${report.data.percent}%`}</strong> over {report.data.days_marked} marked days</p>
        )}
      </div>
      {!valid ? <EmptyState title="Check the dates">The start must be before the end.</EmptyState>
        : report.error ? <div className="panel-body"><ErrorBanner error={report.error} onRetry={report.reload} /></div>
        : !report.data ? <div className="panel-body"><Skeleton className="line" /><Skeleton className="line" /><Skeleton className="line" /></div>
        : !report.data.days_marked ? <EmptyState title="No attendance marked in this period">Choose earlier dates, or take attendance first.</EmptyState>
        : (
          <div className="table-wrap">
            <table className="att-table">
              <thead><tr><th>Roll</th><th>Student</th><th>Attendance</th>{STATUSES.map(([s, l]) => <th key={s} className="num">{l}</th>)}</tr></thead>
              <tbody>
                {report.data.rows.map((r) => (
                  <tr key={r.student_id}>
                    <td>{r.roll_no ?? "–"}</td>
                    <td>{r.full_name}</td>
                    <td>
                      {r.percent == null ? <span className="muted">Not marked</span> : (
                        <span className={`att-rate ${r.percent < LOW ? "low" : ""}`}>
                          <span className="meter-track"><span className={`meter-fill ${r.percent < LOW ? "over" : "ok"}`} style={{ width: `${r.percent}%` }} /></span>
                          {r.percent}%
                        </span>
                      )}
                    </td>
                    {STATUSES.map(([s]) => <td key={s} className="num">{r[s]}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </section>
  );
}

// --------------------------------------------------------------------- assistant

const SUGGESTIONS = ["Who is absent today?", "Who is below 80% this month?", "Show last month's attendance", "आज को अनुपस्थित छ?"];
type Msg = { id: number; who: "user" | "bot"; text: string; reply?: Answer; error?: boolean };
let nextId = 1;

function Ask({ classId, messages, setMessages }: {
  classId: string;
  messages: Msg[];
  setMessages: (update: (m: Msg[]) => Msg[]) => void;
}) {
  const me = useMe();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const body = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    body.current?.scrollTo({ top: body.current.scrollHeight, behavior: "smooth" });
  }, [messages, sending]);

  const send = async (raw: string) => {
    const question = raw.trim();
    if (!question || sending) return;
    setMessages((m) => [...m, { id: nextId++, who: "user", text: question }]);
    setText("");
    setSending(true);
    try {
      const reply = await api<Answer>("/api/attendance/ask", { method: "POST", body: { question, class_id: classId || null } });
      setMessages((m) => [...m, { id: nextId++, who: "bot", text: reply.answer, reply }]);
    } catch (err) {
      setMessages((m) => [...m, { id: nextId++, who: "bot", text: errorMessage(err), error: true }]);
    }
    setSending(false);
    input.current?.focus();
  };
  const onSubmit = (e: FormEvent) => { e.preventDefault(); void send(text); };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(text); }
  };

  return (
    <section className="chat att-chat">
      <div className="chat-body" ref={body} aria-live="polite">
        {!messages.length && (
          <div className="chat-empty">
            <h3>Ask about attendance</h3>
            <p className="muted">Use English, नेपाली or Roman Nepali. Name a student, a class or a date.</p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => <button key={s} type="button" className="suggestion" disabled={sending} onClick={() => void send(s)}>{s}</button>)}
            </div>
          </div>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.who} ${m.error ? "error" : ""}`}>
            <span className={`chat-avatar ${m.who}`} aria-hidden="true">{m.who === "user" ? initials(me.full_name) : "AI"}</span>
            <div className="msg-col">
              <div className="bubble" lang={m.reply?.language === "ne" ? "ne" : undefined}>{m.text}</div>
              {Boolean(m.reply?.rows.length) && (
                <details className="att-answer" open={m.reply!.rows.length <= 8}>
                  <summary>Records ({m.reply!.rows.length})</summary>
                  <div className="table-wrap">
                    <table>
                      <thead><tr>{m.reply!.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                      <tbody>{m.reply!.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c ?? "–"}</td>)}</tr>)}</tbody>
                    </table>
                  </div>
                </details>
              )}
            </div>
          </div>
        ))}
        {sending && <div className="msg bot typing"><span className="chat-avatar bot" aria-hidden="true">AI</span><div className="msg-col"><div className="bubble" role="status" aria-label="Checking records"><span /><span /><span /></div></div></div>}
      </div>
      <form className="composer" onSubmit={onSubmit}>
        <textarea ref={input} rows={1} maxLength={1000} value={text} aria-label="Your question" placeholder="Ask about attendance"
          onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown} />
        <button type="submit" className="send-btn" aria-label="Send" disabled={sending || !text.trim()}><Icon name="send" /></button>
      </form>
    </section>
  );
}

// -------------------------------------------------------------------------- page

export default function Attendance() {
  usePageTitle("Attendance");
  const [params, setParams] = useSearchParams();
  const tab = TABS.find(([id]) => id === params.get("tab"))?.[0] ?? "mark";
  const info = useApi<AttendanceToday>("/api/attendance/today");
  const classes = info.data?.classes ?? [];
  const asked = params.get("class") ?? "";
  const picked = classes.some((c) => c.id === asked) ? asked : "";
  const classId = picked || (tab === "ask" ? "" : classes[0]?.id ?? "");
  const [messages, setMessages] = useState<Msg[]>([]); // kept while switching tabs

  const go = (change: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(change)) v ? next.set(k, v) : next.delete(k);
    setParams(next, { replace: true });
  };

  return (
    <div className="page">
      <section className="hero att-hero">
        <div className="att-tabs" role="group" aria-label="Attendance views">
          {TABS.map(([id, label]) => (
            <button key={id} type="button" aria-pressed={tab === id} onClick={() => go({ tab: id })}>{label}</button>
          ))}
        </div>
        {classes.length > 0 && (
          <label className="inline" htmlFor="att-class">Class
            <select id="att-class" value={classId} onChange={(e) => go({ class: e.target.value })}>
              {tab === "ask" && <option value="">All my classes</option>}
              {classes.map((c) => <option key={c.id} value={c.id}>{c.label} · {c.academic_year}</option>)}
            </select>
          </label>
        )}
      </section>
      <ErrorBanner error={info.error} onRetry={info.reload} />
      {!info.data ? !info.error && <Skeleton className="card-skeleton tall" />
        : !classes.length ? (
          <section className="panel"><EmptyState title="No class to show">
            You need to be the class teacher of a class. Ask your school admin to assign one.
          </EmptyState></section>
        )
        : tab === "mark" ? <Mark key={classId} classId={classId} today={info.data.date} />
        : tab === "report" ? <ReportView key={classId} classId={classId} today={info.data.date} />
        : <Ask classId={picked} messages={messages} setMessages={setMessages} />}
    </div>
  );
}
