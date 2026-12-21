import { useEffect, useState } from "react";
import { usePageTitle } from "../components/AppShell";
import { Icon } from "../components/Icon";
import { EmptyState, ErrorBanner, Notice, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useApi } from "../lib/useApi";
import type { ClassRow, CommentRow, ExamRow, Facts, GenerateOut } from "../lib/types";

function FactsLine({ f }: { f: Facts | null }) {
  if (!f) return null;
  const parts: React.ReactNode[] = [<>Average <b>{f.average_percent}%</b></>];
  if (f.previous)
    parts.push(`${f.previous.trend} ${f.previous.change_points >= 0 ? "+" : ""}${f.previous.change_points} pts vs ${f.previous.exam}`);
  if (f.attendance) parts.push(`attendance ${f.attendance.percent}%`);
  if (f.homework) parts.push(`homework ${f.homework.percent}%`);
  if (f.strongest_subjects?.length) parts.push(`strong: ${f.strongest_subjects.join(", ")}`);
  if (f.weakest_subjects?.length) parts.push(`needs work: ${f.weakest_subjects.join(", ")}`);
  return (
    <p className="small facts">
      {parts.map((p, i) => <span key={i}>{i > 0 && " · "}{p}</span>)}
    </p>
  );
}

type Act = "approve" | "save" | "reject" | "regenerate";

function CommentCard({
  row, language, onUpdated, onGenerate, onError, onNotice,
}: {
  row: CommentRow;
  language: string;
  onUpdated: (r: CommentRow) => void;
  onGenerate: (studentId: string) => Promise<void>;
  onError: (e: unknown) => void;
  onNotice: (msg: string) => void;
}) {
  const status = row.status ?? "none";
  const editable = row.status === "draft" || row.status === "rejected";
  const [text, setText] = useState(row.final_text ?? row.ai_draft ?? "");
  const [busy, setBusy] = useState<Act | "generate" | null>(null);

  useEffect(() => setText(row.final_text ?? row.ai_draft ?? ""), [row.final_text, row.ai_draft]);

  const act = async (a: Act) => {
    if (!row.comment_id) return;
    setBusy(a);
    onNotice("");
    try {
      const id = row.comment_id;
      const body = { final_text: text.trim() };
      const updated =
        a === "approve" ? await api<CommentRow>(`/api/report-cards/${id}/approve`, { method: "POST", body })
        : a === "save" ? await api<CommentRow>(`/api/report-cards/${id}`, { method: "PATCH", body })
        : a === "reject" ? await api<CommentRow>(`/api/report-cards/${id}/reject`, { method: "POST" })
        : await api<CommentRow>(`/api/report-cards/${id}/regenerate`, { method: "POST", body: { language } });
      onUpdated(updated);
      if (a === "save") onNotice("Saved.");
    } catch (err) {
      onError(err);
    } finally {
      setBusy(null);
    }
  };

  return (
    <article className={`card comment status-${status}`}>
      <div className="row-between">
        <div>
          <strong>{row.roll_no ?? ""}. {row.student_name}</strong>{" "}
          <span className="muted small">{row.student_code}</span>
        </div>
        <span className={`badge status-badge-${status}`}>{status === "none" ? "no draft" : status}</span>
      </div>
      <FactsLine f={row.facts} />
      {row.comment_id ? (
        <>
          <textarea rows={3} maxLength={1000} readOnly={!editable} value={text} onChange={(e) => setText(e.target.value)} />
          {row.final_text && row.ai_draft && row.final_text !== row.ai_draft && editable && (
            <p className="muted small">Edited by teacher. AI draft: “{row.ai_draft}”</p>
          )}
          <div className="actions">
            {editable ? (
              <>
                <button disabled={!!busy} onClick={() => act("approve")}>{busy === "approve" ? "Approving…" : "Approve"}</button>
                <button disabled={!!busy} className="secondary" onClick={() => act("save")}>Save edit</button>
                {row.status === "draft" && (
                  <button disabled={!!busy} className="secondary" onClick={() => act("reject")}>Reject</button>
                )}
                <button disabled={!!busy} className="secondary" onClick={() => act("regenerate")}>
                  {busy === "regenerate" ? "Regenerating…" : "Regenerate"}
                </button>
              </>
            ) : (
              <span className="muted small">
                {row.printed_at
                  ? `Printed ${new Date(row.printed_at).toLocaleString()}`
                  : `Approved ${row.approved_at ? new Date(row.approved_at).toLocaleString() : ""}`} · locked
              </span>
            )}
          </div>
        </>
      ) : (
        <div className="actions">
          <button className="secondary" disabled={!!busy}
            onClick={async () => { setBusy("generate"); await onGenerate(row.student_id); setBusy(null); }}>
            {busy === "generate" ? "Generating…" : "Generate draft"}
          </button>
        </div>
      )}
    </article>
  );
}

export default function ReportCards() {
  usePageTitle("Report-card comments");
  const [classId, setClassId] = useState("");
  const [examId, setExamId] = useState("");
  const [language, setLanguage] = useState("en");
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [generating, setGenerating] = useState(false);

  const classes = useApi<ClassRow[]>("/api/report-cards/classes");
  const exams = useApi<ExamRow[]>(classId ? `/api/report-cards/exams?class_id=${encodeURIComponent(classId)}` : null);
  const comments = useApi<CommentRow[]>(
    classId && examId
      ? `/api/report-cards?class_id=${encodeURIComponent(classId)}&exam_id=${encodeURIComponent(examId)}`
      : null,
  );

  // Pick the first class / exam once they load.
  useEffect(() => {
    if (!classId && classes.data?.length) setClassId(classes.data[0].id);
  }, [classes.data, classId]);
  useEffect(() => {
    if (exams.data && !exams.data.some((e) => e.id === examId)) setExamId(exams.data[0]?.id ?? "");
  }, [exams.data, examId]);

  const rows = comments.data ?? [];
  const count = (s: string) => rows.filter((r) => r.status === s).length;

  const generate = async (studentIds: string[] | null) => {
    setError(null);
    setNotice("");
    setGenerating(true);
    try {
      const out = await api<GenerateOut>("/api/report-cards/generate", {
        method: "POST",
        body: { class_id: classId, exam_id: examId, language, ...(studentIds ? { student_ids: studentIds } : {}) },
      });
      await comments.reload();
      const reasons = out.items.filter((i) => i.outcome !== "generated").map((i) => `${i.student_name}: ${i.reason}`);
      setNotice(`Generated ${out.generated}, skipped ${out.skipped}, failed ${out.failed}.` + (reasons.length ? " " + reasons.join("; ") : ""));
    } catch (err) {
      setError(err);
    } finally {
      setGenerating(false);
    }
  };

  const updateRow = (u: CommentRow) =>
    comments.setData((prev) => prev?.map((r) => (r.student_id === u.student_id ? u : r)));

  const openPrint = () => {
    const q = new URLSearchParams({ class_id: classId, exam_id: examId });
    window.open(`/app/report-cards/print?${q}`, "_blank", "noopener");
  };

  const loadError = classes.error || exams.error || comments.error;

  return (
    <div className="page">
      <p className="muted lead">
        Numbers are calculated by the system. The AI only writes the wording, and nothing is printed until a teacher approves it.
      </p>

      <section className="card toolbar">
        <label>
          Class
          <select value={classId} onChange={(e) => { setClassId(e.target.value); setExamId(""); }} disabled={!classes.data?.length}>
            {(classes.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.label} ({c.academic_year})</option>)}
          </select>
        </label>
        <label>
          Exam
          <select value={examId} onChange={(e) => setExamId(e.target.value)} disabled={!exams.data?.length}>
            {(exams.data ?? []).map((e) => <option key={e.id} value={e.id}>{e.name} ({e.academic_year})</option>)}
          </select>
        </label>
        <label>
          Language
          <select value={language} onChange={(e) => setLanguage(e.target.value)}>
            <option value="en">English</option>
            <option value="ne">Nepali</option>
          </select>
        </label>
        <button onClick={() => generate(null)} disabled={generating || !examId}>
          <Icon name="spark" /> {generating ? "Generating…" : "Generate drafts for class"}
        </button>
        <button className="secondary" onClick={openPrint} disabled={!examId}>
          <Icon name="printer" /> Print approved
        </button>
        {rows.length > 0 && (
          <span className="muted small toolbar-summary">
            {rows.length} students · {count("draft")} draft · {count("rejected")} rejected · {count("approved")} approved · {count("printed")} printed
          </span>
        )}
      </section>

      <ErrorBanner error={error || loadError} />
      <Notice>{notice}</Notice>

      {classes.data && !classes.data.length ? (
        <EmptyState title="No classes yet">You are not assigned to any class.</EmptyState>
      ) : !comments.data && (comments.loading || classes.loading || exams.loading) ? (
        <div className="comment-list">{[0, 1, 2].map((i) => <Skeleton key={i} className="card-skeleton" />)}</div>
      ) : (
        <div className="comment-list">
          {rows.length ? rows.map((r) => (
            <CommentCard key={r.student_id} row={r} language={language} onUpdated={updateRow}
              onGenerate={(id) => generate([id])} onError={setError} onNotice={setNotice} />
          )) : <EmptyState title="No students in this class" />}
        </div>
      )}
    </div>
  );
}
