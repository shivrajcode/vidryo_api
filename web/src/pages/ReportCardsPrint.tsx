import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useSearchParams } from "react-router";
import { PageLoader } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { errorMessage } from "../lib/format";
import type { Facts, PrintOut } from "../lib/types";
import "../styles/print.css";

function Marks({ f }: { f: Facts }) {
  return (
    <table className="marks">
      <thead><tr><th>Subject</th><th>Marks</th><th>Full marks</th><th>%</th></tr></thead>
      <tbody>
        {(f.subjects ?? []).map((s) => (
          <tr key={s.subject}><td>{s.subject}</td><td>{s.marks}</td><td>{s.full_marks}</td><td>{s.percent}</td></tr>
        ))}
      </tbody>
      <tfoot><tr><th colSpan={3}>Average</th><th>{f.average_percent}%</th></tr></tfoot>
    </table>
  );
}

// Printable report cards. Opening this page marks the approved comments as printed.
export default function ReportCardsPrint() {
  const { status } = useAuth();
  const location = useLocation();
  const [params] = useSearchParams();
  const [out, setOut] = useState<PrintOut | null>(null);
  const [error, setError] = useState("");
  const started = useRef(false); // StrictMode runs effects twice in dev: print only once

  useEffect(() => {
    document.title = "Print report-card comments · Vidyro";
  }, []);

  useEffect(() => {
    if (status !== "signed-in" || started.current) return;
    started.current = true;
    api<PrintOut>("/api/report-cards/print", {
      method: "POST",
      body: { class_id: params.get("class_id"), exam_id: params.get("exam_id") },
    })
      .then(setOut)
      .catch((err) => setError(errorMessage(err)));
  }, [status, params]);

  if (status === "signed-out") return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;

  return (
    <div className="print-page">
      <div className="no-print print-toolbar">
        <Link to="/app/report-cards">← Back</Link>
        <button onClick={() => window.print()} disabled={!out?.items.length}>Print</button>
        {out && (
          <span className="muted small">
            {out.items.length} report(s)
            {out.not_approved ? ` · ${out.not_approved} student(s) left out (not approved yet)` : ""}
          </span>
        )}
      </div>
      {error && <p className="banner banner-error no-print">{error}</p>}
      {!out && !error && <PageLoader />}
      {out && (out.items.length ? out.items.map((it) => (
        <section className="sheet" key={it.student_code}>
          <header>
            <h2>{out.school_name}</h2>
            <p>{out.exam_name} · {out.academic_year} · {out.class_label}</p>
          </header>
          <p><b>{it.student_name}</b> · Roll {it.roll_no ?? ""} · {it.student_code}</p>
          <Marks f={it.facts} />
          {it.facts.attendance && (
            <p>Attendance: {it.facts.attendance.percent}% ({it.facts.attendance.days_attended}/{it.facts.attendance.days_recorded} days)</p>
          )}
          <h3>Teacher's comment</h3>
          <p className="comment-text">{it.comment}</p>
          <footer><span>Class teacher: ____________________</span><span>Principal: ____________________</span></footer>
        </section>
      )) : <p className="muted print-empty">No approved comments to print yet.</p>)}
    </div>
  );
}
