import { useEffect, useRef, useState } from "react";
import { Icon } from "../components/Icon";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import NoticeEditor from "./NoticeEditor";
import "../styles/family.css";

type Student = {
  id: string;
  full_name: string;
  classes?: { name: string; section: string; academic_year: string };
};
type Card = {
  type: string;
  title: string;
  metrics: Record<string, string | number | null>;
  rows: Record<string, string | number | null>[];
};
type Reply = { answer: string; cards: Card[]; route: string };
type Turn = {
  question: string;
  time: Date;
  reply?: Reply;
  error?: string;
  finished?: Date;
  elapsed?: number;
};
const features = [
  ["pulse", "Attendance", "Show my attendance this month"],
  ["wallet", "Fees", "How much school fee is remaining?"],
  ["doc", "Homework", "What homework is due tomorrow?"],
  ["gauge", "Exams", "When is my next examination?"],
  ["bell", "Notices", "Show the latest school notices"],
] as const;

function RecordCard({ card }: { card: Card }) {
  const [search, setSearch] = useState("");
  const rows = card.rows.filter((r) =>
    Object.values(r).join(" ").toLowerCase().includes(search.toLowerCase()),
  );
  const columns = Object.keys(rows[0] ?? {});
  const percentage = card.metrics["Attendance (%)"];
  return (
    <section className="family-record">
      <h4>{card.title}</h4>
      {Object.keys(card.metrics).length > 0 && (
        <dl>
          {Object.entries(card.metrics).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v ?? "Unavailable"}</dd>
            </div>
          ))}
        </dl>
      )}
      {typeof percentage === "number" && (
        <progress
          aria-label="Attendance percentage"
          value={percentage}
          max={100}
        />
      )}
      {card.type === "notices" && card.rows.length > 0 && (
        <input
          aria-label="Search published notices"
          placeholder="Search published notices"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      )}
      {card.type === "results" ? null : !rows.length ? (
        <p>{search ? "No matching notices." : "No matching school records."}</p>
      ) : card.type === "notices" ? (
        rows.map((r, i) => (
          <details key={i}>
            <summary>{r.title}</summary>
            <small>
              {r.audience} · {String(r.published_at).slice(0, 10)}
            </small>
            <p>{r.body}</p>
          </details>
        ))
      ) : (
        <details open={card.type !== "attendance"}>
          <summary>Source records ({rows.length})</summary>
          <div className="family-table">
            <table>
              <thead>
                <tr>
                  {columns.map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i}>
                    {columns.map((c) => (
                      <td key={c}>{r[c] ?? "Unavailable"}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}

function Conversation({ student }: { student: Student }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [language, setLanguage] = useState("auto");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const active = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    if (turns.length) end.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);
  function reset() {
    active.current?.abort();
    active.current = null;
    setTurns([]);
    setBusy(false);
    setQuestion("");
    setFeedback("");
    input.current?.focus();
  }
  async function ask(text: string, retry = false) {
    const q = text.trim();
    if (!q || active.current) return;
    const history = retry ? turns.slice(0, -1) : turns;
    const previous = history.filter((t) => t.reply?.cards.length).at(-1);
    const started = performance.now();
    const pending = { question: q, time: new Date() };
    const controller = new AbortController();
    active.current = controller;
    const recent = history.slice(-11);
    setTurns([...recent, pending]);
    setQuestion("");
    setBusy(true);
    setFeedback("");
    const timer = window.setTimeout(() => controller.abort("timeout"), 45000);
    try {
      const reply = await api<Reply>("/api/assistant/ask", {
        method: "POST",
        signal: controller.signal,
        body: {
          student_id: student.id,
          question: q,
          language,
          previous_question: previous?.question,
          previous_topic: previous?.reply?.cards[0]?.type,
        },
      });
      if (!controller.signal.aborted)
        setTurns([
          ...recent,
          {
            ...pending,
            reply,
            finished: new Date(),
            elapsed: Math.round(performance.now() - started),
          },
        ]);
    } catch (err) {
      if (!controller.signal.aborted || controller.signal.reason === "timeout")
        setTurns([
          ...recent,
          {
            ...pending,
            error: controller.signal.aborted
              ? "The request timed out. Try again."
              : (err as Error).message,
          },
        ]);
    } finally {
      clearTimeout(timer);
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }
  async function copy(r: Reply) {
    try {
      await navigator.clipboard.writeText(
        [
          r.answer,
          ...r.cards.map((c) =>
            [
              c.title,
              ...Object.entries(c.metrics).map(
                ([k, v]) => k + ": " + (v ?? "Unavailable"),
              ),
              ...c.rows.map((row) => Object.values(row).join(" · ")),
            ].join("\n"),
          ),
        ].join("\n"),
      );
      setFeedback("Answer copied.");
    } catch {
      setFeedback("Clipboard unavailable. Select the answer to copy it.");
    }
  }
  return (
    <>
      <div className="family-features">
        {features.map(([icon, label, q]) => (
          <button disabled={busy} key={label} onClick={() => void ask(q)}>
            <Icon name={icon} />
            {label}
          </button>
        ))}
      </div>
      <section className="family-chat">
        <header>
          <div>
            <small>Conversation</small>
            <h3>{student.full_name}</h3>
          </div>
          <button
            className="chip"
            onClick={reset}
            disabled={!turns.length && !question}
          >
            New conversation
          </button>
        </header>
        <div className="family-history" aria-live="polite">
          {!turns.length && (
            <div className="family-welcome">
              <Icon name="chat" />
              <h3>What would you like to check?</h3>
              <p>
                Ask about school records in English, नेपाली or Roman Nepali.
              </p>
              <button
                className="chip"
                onClick={() => void ask("Mero hajiri kati cha?")}
              >
                Mero hajiri kati cha?
              </button>
            </div>
          )}
          {turns.map((t, i) => (
            <div key={i}>
              <div className="family-user">
                {t.question}
                <small>{t.time.toLocaleTimeString()}</small>
              </div>
              {t.reply && (
                <article className="family-answer">
                  <b>Vidyro Assistant</b>
                  <p>{t.reply.answer}</p>
                  {t.reply.cards.map((c) => (
                    <RecordCard key={c.type} card={c} />
                  ))}
                  <footer>
                    <small>
                      {t.finished?.toLocaleTimeString()} · {t.reply.route} ·{" "}
                      {t.elapsed} ms
                    </small>
                    <button
                      className="chip"
                      onClick={() => void copy(t.reply!)}
                    >
                      Copy answer
                    </button>
                  </footer>
                </article>
              )}
              {t.error && (
                <p role="alert">
                  {t.error}{" "}
                  {i === turns.length - 1 && (
                    <button
                      className="chip"
                      onClick={() => void ask(t.question, true)}
                    >
                      Retry
                    </button>
                  )}
                </p>
              )}
            </div>
          ))}
          {busy && <p role="status">Checking school records…</p>}
          <div ref={end} />
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void ask(question);
          }}
        >
          {turns.at(-1)?.reply && (
            <button
              type="button"
              className="chip"
              disabled={busy}
              onClick={() => void ask("Explain this in Nepali")}
            >
              Explain in Nepali
            </button>
          )}
          <textarea
            ref={input}
            aria-label="Question"
            maxLength={2000}
            rows={2}
            placeholder="Ask a school question…"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                void ask(question);
              }
            }}
          />
          <footer>
            <select
              aria-label="Answer language"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
            >
              {["auto", "en", "ne", "roman"].map((l, i) => (
                <option key={l} value={l}>
                  {["Auto language", "English", "नेपाली", "Roman Nepali"][i]}
                </option>
              ))}
            </select>
            <button className="btn" disabled={!question.trim() || busy}>
              Send <Icon name="send" size={16} />
            </button>
          </footer>
        </form>
        <span role="status">{feedback}</span>
      </section>
    </>
  );
}

function NoticeCenter({ student }: { student: Student }) {
  const [card, setCard] = useState<Card>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setError("");
    api<Card>("/api/assistant/students/" + student.id + "/notices", {
      signal: c.signal,
    })
      .then((data) => {
        if (!c.signal.aborted) setCard(data);
      })
      .catch((e) => {
        if (!c.signal.aborted) setError(e.message);
      });
    return () => c.abort();
  }, [student.id, attempt]);
  return (
    <section className="family-inbox">
      <h3>Published notices</h3>
      <p>School and class updates for {student.full_name}.</p>
      {error ? (
        <p role="alert">
          {error}{" "}
          <button className="chip" onClick={() => setAttempt((n) => n + 1)}>
            Retry
          </button>
        </p>
      ) : card ? (
        <RecordCard card={card} />
      ) : (
        <p role="status">Loading notices…</p>
      )}
    </section>
  );
}

function Workspace({ student }: { student: Student }) {
  const [tab, setTab] = useState("chat");
  return (
    <>
      <div className="family-tools" aria-label="Assistant views">
        {["chat", "notices"].map((t) => (
          <button
            key={t}
            className="chip"
            aria-pressed={t === tab}
            onClick={() => setTab(t)}
          >
            {t === "chat" ? "Assistant" : "Notice center"}
          </button>
        ))}
      </div>
      <div hidden={tab !== "chat"}>
        <Conversation student={student} />
      </div>
      {tab === "notices" && <NoticeCenter student={student} />}
    </>
  );
}

function Family() {
  const me = useMe();
  const [students, setStudents] = useState<Student[]>([]);
  const [selected, setSelected] = useState("");
  const [status, setStatus] = useState("Connecting…");
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setStatus("Connecting…");
    api<Student[]>("/api/assistant/students", { signal: c.signal })
      .then((rows) => {
        if (!c.signal.aborted) {
          setStudents(rows);
          setSelected(rows[0]?.id ?? "");
          setStatus(
            rows.length
              ? "School records connected"
              : "No linked student. Contact your school administrator.",
          );
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) setStatus(e.message);
      });
    return () => c.abort();
  }, [version]);
  const student = students.find((s) => s.id === selected);
  return (
    <div className="page family">
      <div className="family-heading">
        <small>{me.school_name}</small>
        <h2>Hello, {me.full_name.split(" ")[0]}</h2>
        <p>
          {me.role === "student"
            ? "Your school assistant"
            : "Your family’s school assistant"}
        </p>
      </div>
      <section className="family-context">
        <Icon name="shield" />
        <div>
          <b>{student?.full_name ?? "Student connection"}</b>
          <small>
            {status}
            {student?.classes &&
              " · " +
                [
                  student.classes.name,
                  student.classes.section,
                  student.classes.academic_year,
                ].join(" / ")}
          </small>
        </div>
        {me.role === "parent" && students.length > 1 && (
          <select
            aria-label="Selected child"
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
          >
            {students.map((s) => (
              <option key={s.id} value={s.id}>
                {s.full_name}
              </option>
            ))}
          </select>
        )}
        {!student && status !== "Connecting…" && (
          <button className="chip" onClick={() => setVersion((v) => v + 1)}>
            Refresh
          </button>
        )}
      </section>
      {student && <Workspace key={student.id} student={student} />}
    </div>
  );
}

export default function Assistant() {
  const me = useMe();
  return ["teacher", "school_admin"].includes(me.role) ? (
    <NoticeEditor />
  ) : (
    <Family key={[me.school_id, me.id, me.role].join("/")} />
  );
}
